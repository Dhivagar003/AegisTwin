"""Dependency model, counterfactual analysis and recovery journal."""
import json,hashlib,time,re
from pathlib import Path
from engine import records

SCHEMA="""
CREATE TABLE IF NOT EXISTS assets(zone TEXT,name TEXT,kind TEXT,rate INTEGER,minutes INTEGER,deps TEXT,PRIMARY KEY(zone,name));
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,ts INTEGER,actor TEXT,action TEXT,detail TEXT,prev TEXT,digest TEXT);
CREATE TABLE IF NOT EXISTS snapshots(id INTEGER PRIMARY KEY,zone TEXT,body TEXT,digest TEXT,ts INTEGER,actor TEXT);
CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY,sid INTEGER,requester TEXT,reason TEXT,status TEXT,approver TEXT);
CREATE TABLE IF NOT EXISTS accounts(name TEXT PRIMARY KEY,role TEXT,salt TEXT,pwh TEXT,mfa TEXT DEFAULT '',last INTEGER DEFAULT 0,enabled INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY,zone TEXT,actor TEXT,ts INTEGER,result TEXT);
CREATE INDEX IF NOT EXISTS event_zone ON events(zone,id);
CREATE INDEX IF NOT EXISTS case_zone ON cases(zone,id);
"""
DEMO=[
 ('Identity','Service',0,15,[]),('orders-db','Database',0,25,[]),
 ('ops-02','Host',0,10,[]),('Order API','Service',0,10,['Identity','orders-db']),
 ('Payroll','Service',8000,15,['Identity','ops-02']),('Storefront','Service',24000,5,['Order API']),
 ('FIN-07','Host',0,5,['Payroll']),('ops-01','Host',0,10,['Identity'])]
def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()

def encode(obj):
    return json.dumps(obj,sort_keys=True,separators=(',',':'))

def log(db,actor,action,detail):
    # Call inside the transaction that changes state.
    db.execute('BEGIN IMMEDIATE') if not db.in_transaction else None
    row=db.execute('SELECT digest FROM audit ORDER BY id DESC LIMIT 1').fetchone()
    args=[int(time.time()),actor,action,str(detail),row[0] if row else '0'*64]
    db.execute('INSERT INTO audit VALUES(NULL,?,?,?,?,?,?)',args+[digest(encode(args))])

def verify(db):
    prev='0'*64
    count=0
    for row in db.execute('SELECT * FROM audit ORDER BY id'):
        if row['prev']!=prev or digest(encode(list(row)[1:6]))!=row['digest']:
            return dict(valid=False,broken=row['id'])
        prev=row['digest']
        count+=1
    return dict(valid=True,count=count,head=prev)

def assets(db,z):
    items=records(db,'SELECT name,kind,rate,minutes,deps FROM assets WHERE zone=? ORDER BY name',(z,))
    for a in items:
        a['deps']=json.loads(a['deps'])
    return items

def validate(items):
    names={a['name'] for a in items}
    if len(names)!=len(items) or len(names)>60:
        raise ValueError('Use up to 60 unique assets.')
    done=set()
    while len(done)<len(items):
        ready={a['name'] for a in items if set(a['deps'])<=done}-done
        if not ready:
            raise ValueError('Missing dependency or circular relationship.')
        done.update(ready)

def insert(db,z,a):
    name=a['name'].strip()
    rate,minutes=int(a['rate']),int(a['minutes'])
    deps=a['deps']
    if not re.fullmatch(r'[\w .:@-]{1,64}',name) or a['kind'] not in ('Service','Host','Database','Network') or not 0<=rate<=100000000 or not 0<=minutes<=1440 or not isinstance(deps,list) or len(deps)>60:
        raise ValueError('Check name, kind, hourly rate and recovery minutes.')
    db.execute('INSERT OR REPLACE INTO assets VALUES(?,?,?,?,?,?)',(z,name,a['kind'],rate,minutes,encode(sorted(set(deps)))))

def simulate(items,root,delay,standby):
    validate(items)
    by={a['name']:a for a in items}
    if root not in by or not 1<=delay<=1440 or not 0<=standby<=delay:
        raise ValueError('Choose a valid asset and a failover time within the outage.')
    def run(duration):
        elapsed={root:duration}
        while len(elapsed)<len(by):
            for name,a in by.items():
                if name in elapsed or not set(a['deps'])<=elapsed.keys():
                    continue
                wait=max((elapsed[n] for n in a['deps']),default=0)
                elapsed[name]=wait+a['minutes'] if wait else 0
        affected=[dict(name=n,minutes=m,loss=round(by[n]['rate']*m/60,2)) for n,m in elapsed.items() if m]
        return dict(affected=affected,loss=round(sum(r['loss'] for r in affected),2),total=max(elapsed.values()))
    base,alternate=run(delay),run(standby)
    return dict(root=root,delay=delay,standby=standby,base=base,alternate=alternate,savings=round(base['loss']-alternate['loss'],2))

def overview(db,z):
    items=assets(db,z)
    severity={}
    for row in db.execute("""SELECT e.host,c.severity,count(*) AS n FROM cases c JOIN events e
        ON e.id=json_extract(c.evidence,'$[0]') WHERE c.zone=? AND c.state!='Closed' GROUP BY e.host,c.severity""",(z,)):
        severity[row[0]]=severity.get(row[0],0)+row[2]*{'High':40,'Medium':18,'Low':7}[row[1]]
    last=dict(db.execute('SELECT host,max(ts) FROM events WHERE zone=? GROUP BY host',(z,)))
    for a in items:
        n=a['name']
        a.update(last=last.get(n),risk=min(100,severity.get(n,0)))
    for _ in range(len(items)):
        risk={a['name']:a['risk'] for a in items}
        for a in items:
            a['risk']=max(a['risk'],max((risk[d]//2 for d in a['deps']),default=0))
    return items

def capture(db,z,user):
    body=encode(assets(db,z))
    if body=='[]':
        raise ValueError('Add an asset first.')
    sid=db.execute('INSERT INTO snapshots VALUES(NULL,?,?,?,?,?)',(z,body,digest(body),int(time.time()),user)).lastrowid
    log(db,user,'Snapshot created',f'{z} #{sid} {digest(body)}')

def restore(db,jid,user):
    row=db.execute("""SELECT j.*,s.zone,s.digest,s.body FROM jobs j JOIN snapshots s ON s.id=j.sid
        WHERE j.id=? AND j.status='Pending'""",(jid,)).fetchone()
    if not row or row['requester']==user:
        raise ValueError('Pending request and a different administrator required.')
    expected=f"{row['zone']} #{row['sid']} {row['digest']}"
    logged=db.execute("SELECT 1 FROM audit WHERE action='Snapshot created' AND detail=?",(expected,)).fetchone()
    if not logged or not verify(db)['valid'] or digest(row['body'])!=row['digest']:
        raise ValueError('Snapshot integrity check failed.')
    items=json.loads(row['body'])
    validate(items)
    z=row['zone']
    if assets(db,z):
        capture(db,z,user)
    db.execute('DELETE FROM assets WHERE zone=?',(z,))
    for item in items:
        insert(db,z,item)
    if encode(assets(db,z))!=row['body']:
        raise ValueError('Restore verification failed.')
    db.execute("UPDATE jobs SET status='Verified',approver=? WHERE id=?",(user,jid))
    log(db,user,'Twin configuration restored',f'{z} request #{jid} snapshot #{row["sid"]}')
