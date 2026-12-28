"""Local analyst workspace. One transaction per ingestion batch or analyst decision."""
import sqlite3, json, re, time, ipaddress
from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr
from urllib.parse import urlsplit
from html.parser import HTMLParser

def stamp(t=None):
    return datetime.fromtimestamp(time.time() if t is None else t, timezone.utc).isoformat(timespec='seconds')

class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hosts = set()

    def collect(self, url):
        try:
            u = urlsplit(url)
            if u.scheme in ('https','http') and u.hostname:
                self.hosts.add(u.hostname[:200])
        except ValueError:
            pass

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.collect(dict(attrs).get('href') or '')

def email_event(raw):
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    sender = parseaddr(str(msg['From'] or ''))[1]
    reply = parseaddr(str(msg['Reply-To'] or ''))[1] or sender
    if '@' not in sender:
        raise ValueError('Missing From address')
    links = Links()
    for part in msg.walk():
        if part.get_content_type() not in ('text/plain','text/html') or part.get_content_disposition() == 'attachment':
            continue
        try:
            body = part.get_content()
        except LookupError:
            continue
        if part.get_content_type() == 'text/html':
            links.feed(body)
        else:
            for url in re.findall(r'https?://[^\s<>"]+',body):
                links.collect(url)
    domain = sender.split('@')[-1].lower()
    external = sorted(h for h in links.hosts if h != domain and not h.endswith('.'+domain))
    mismatch = reply.split('@')[-1].lower() != domain
    return dict(source='Mail',host=domain,user=sender,kind='Mail mismatch' if mismatch and external else 'Mail review',
                detail=f"Subject: {str(msg['Subject'] or '')[:160]} | Reply: {reply} | External hosts: {', '.join(external[:6]) or 'none'}")

SCHEMA = """
CREATE TABLE IF NOT EXISTS events(
 id INTEGER PRIMARY KEY, zone TEXT, ts INTEGER, source TEXT, host TEXT,
 user TEXT, ip TEXT, kind TEXT, detail TEXT, ref TEXT, UNIQUE(zone,source,ref));
CREATE INDEX IF NOT EXISTS grouping ON events(zone,source,host,user,ip,ts);
CREATE TABLE IF NOT EXISTS cases(
 id INTEGER PRIMARY KEY, zone TEXT, ts INTEGER, title TEXT, severity TEXT, tag TEXT,
 subject TEXT, evidence TEXT, state TEXT DEFAULT 'New', owner TEXT DEFAULT 'Unassigned', version INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS history(
 id INTEGER PRIMARY KEY, cid INTEGER, ts INTEGER, state TEXT, owner TEXT, note TEXT);
"""
def connect(path):
    db = sqlite3.connect(path,timeout=8)
    db.row_factory = sqlite3.Row
    return db

def initialize(path):
    with connect(path) as db:
        db.execute('PRAGMA journal_mode=WAL')
        import twin
        db.executescript(SCHEMA+twin.SCHEMA)

def ingest(db, zone, rows):
    count = 0
    with db:
        for r in rows:
            source,kind = r['source'],r['kind']
            ts = int(r.get('ts',time.time()))
            host,user,ip,detail = [str(r.get(k,'')).strip()[:1600] for k in ('host','user','ip','detail')]
            cur = db.execute('INSERT OR IGNORE INTO events VALUES(NULL,?,?,?,?,?,?,?,?,?)',
                             (zone,ts,source,host,user,ip,kind,detail,r.get('ref')))
            if not cur.rowcount:
                continue
            count += 1
            eid = cur.lastrowid
            if host and source!='Mail' and re.fullmatch(r'[\w .:@-]{1,64}',host):
                db.execute("INSERT OR IGNORE INTO assets SELECT ?,?,'Host',0,5,'[]' WHERE (SELECT count(*) FROM assets WHERE zone=?)<60",(zone,host,zone))
            def alert(title,level,tag='',ids=None):
                db.execute('INSERT INTO cases(zone,ts,title,severity,tag,subject,evidence) VALUES(?,?,?,?,?,?,?)',
                           (zone,ts,title,level,tag,' · '.join(x for x in (user,host,ip) if x),json.dumps(ids or [eid])))
            if kind in ('Failure','Success') and user and ip not in ('','-','::','0.0.0.0'):
                recent = db.execute("""SELECT id,kind FROM events WHERE zone=? AND source=? AND host=? AND user=? AND ip=?
                    AND ts BETWEEN ? AND ? ORDER BY ts DESC,id DESC LIMIT 51""",
                    (zone,source,host,user,ip,ts-300,ts)).fetchall()
                failed = []
                for ev in recent[1:]:
                    if ev['kind']=='Success':
                        break
                    if ev['kind']=='Failure':
                        failed.append(ev['id'])
                if kind=='Failure' and len(failed)==4:
                    alert('Repeated failed logins','Medium','T1110',failed[::-1]+[eid])
                if kind=='Success' and len(failed)>=5:
                    alert('Login after repeated failures','High','T1110',failed[::-1]+[eid])
            elif kind=='File burst':
                alert('Rapid file changes','High')
            elif kind=='Mail mismatch':
                alert('Reply domain and link mismatch','Medium','T1566.002')
            elif kind=='IDS alert':
                alert('Suricata signature match',r.get('level','Medium'))
            elif kind=='Anomaly':
                alert('NIDS anomaly prediction','Medium')
            elif kind=='Denied':
                ports = {}
                for row in db.execute("""SELECT id,detail FROM events WHERE zone=? AND host=? AND source=? AND ip=?
                    AND kind='Denied' AND ts BETWEEN ? AND ? ORDER BY id LIMIT 1000""",(zone,host,source,ip,ts-300,ts)):
                    ports.setdefault(row['detail'],row['id'])
                if len(ports)==4 and eid in ports.values():
                    alert('Four denied destination ports','Low','',list(ports.values()))
    return count

def change(db,d,actor):
    state,owner,note = (str(d[k]).strip() for k in ('state','owner','note'))
    if state not in ('New','Investigating','Escalated','Closed') or not 1<=len(owner)<=60 or not 1<=len(note)<=3000:
        raise ValueError('Add an owner and a decision note.')
    with db:
        result = db.execute('UPDATE cases SET state=?, owner=?,version=version+1 WHERE id=? AND version=?',
                            (state,owner,int(d['id']),int(d['version'])))
        if not result.rowcount:
            raise ValueError('Case changed. Reload it before saving.')
        db.execute('INSERT INTO history(cid,ts,state,owner,note) VALUES(?,?,?,?,?)',
                   (d['id'],int(time.time()),state,owner,note))

        import twin
        twin.log(db,actor,'Case decision',f"#{d['id']} {state} → {owner} | {twin.digest(note)}")

def records(db,sql,args=()):
    return [dict(row) for row in db.execute(sql,args)]

def case(db,cid):
    c = dict(db.execute('SELECT * FROM cases WHERE id=?',(cid,)).fetchone() or {})
    if not c:
        raise ValueError('Unknown incident')
    ids = json.loads(c['evidence'])
    c['events'] = records(db,'SELECT * FROM events WHERE id IN ('+','.join('?'*len(ids))+') ORDER BY ts,id',ids)
    c['history'] = records(db,'SELECT * FROM history WHERE cid=? ORDER BY id',(cid,))
    return c

def summary(db,zone,q='',state='',offset=0,tab='cases'):
    where = ' WHERE zone=?'
    args = [zone]
    table = 'events' if tab=='events' else 'cases'
    if q:
        fields = 'host,user,ip,kind,detail,source' if table=='events' else 'title,subject,tag,owner,severity'
        where += " AND instr(lower("+"||' '||".join(fields.split(','))+"),lower(?))>0"
        args.append(q[:120])
    if table=='cases' and state:
        where += ' AND state=?'
        args.append(state)
    result = records(db,'SELECT * FROM '+table+where+' ORDER BY id DESC LIMIT 41 OFFSET ?',args+[offset])
    stats = [db.execute('SELECT count(*) FROM '+part+' WHERE zone=?'+extra,(zone,)).fetchone()[0]
             for part,extra in [('events',''),('cases'," AND state!='Closed'"),('cases'," AND severity='High' AND state!='Closed'"),('cases'," AND state='Escalated'")]]
    return dict(rows=result[:40],more=len(result)>40,stats=stats,
                sources=records(db,'SELECT source,count(*) AS total,max(ts) AS last FROM events WHERE zone=? GROUP BY source',(zone,)))

def prediction(d):
    verdict = d['prediction'].lower()
    if verdict not in ('normal','anomaly'):
        raise ValueError('Expected normal or anomaly')
    score = float(d['confidence'])
    if not 0<=score<=1:
        raise ValueError('Confidence must be 0–1')
    return dict(source='NIDS',kind=verdict.title(),ip=str(ipaddress.ip_address(d['ip'])),
                host=d['host'],detail=f'Model confidence {score:.1%} • supplied prediction')

def practice(rows):
    start=int(time.time())-600
    def seconds(s):
        return int(datetime.fromisoformat(s.replace('Z','+00:00')).timestamp())
    base=min(seconds(r['time']) for r in rows)
    for r in sorted(rows,key=lambda x:x['time']):
        s=r['source']
        if s=='Mail':
            kind,detail='Mail mismatch',r['subject']+' | '+r['from']+' | '+r['reply']+' | '+r['link']
        elif s=='Firewall':
            kind,detail='Denied',str(r['port'])
        else:
            kind='Failure' if r.get('code')==4625 or r.get('result')=='failed' else 'Success'
            detail=str(r.get('code',r.get('result')))
        yield dict(r,ts=start+seconds(r['time'])-base,kind=kind,detail=detail)
