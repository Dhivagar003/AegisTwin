"""Read-only local collectors. No packet capture or remote agents."""
import os, re, json, socket, subprocess, time, ipaddress
from datetime import datetime
from pathlib import Path
from engine import connect, ingest, stamp, prediction

HOST=socket.gethostname()
WINDOWS=os.name=='nt'
status={}

def command(args):
    return subprocess.check_output(args,timeout=18,stderr=subprocess.PIPE).decode('utf8','replace')

def connections():
    if WINDOWS:
        output=command([str(Path(os.environ['SystemRoot'])/'System32/netstat.exe'),'-ano','-p','tcp'])
        for line in output.splitlines():
            p=line.split()
            if len(p)>=5 and p[0]=='TCP' and p[3]=='ESTABLISHED':
                yield p[1],p[2]
    else:
        def endpoint(value):
            addr,port=value.split(':')
            return socket.inet_ntoa(bytes.fromhex(addr)[::-1])+':'+str(int(port,16))
        for line in Path('/proc/net/tcp').read_text().splitlines()[1:]:
            p=line.split()
            if p[3]=='01':
                yield endpoint(p[1]),endpoint(p[2])

def network():
    previous=set()
    while True:
        current=set(connections())
        rows=[]
        for local,remote in sorted(current-previous):
            ip,port=remote.rsplit(':',1)
            if ipaddress.ip_address(ip).is_loopback:
                continue
            rows.append(dict(source='TCP',host=HOST,ip=ip,kind='Observed',detail=f'{local} ↔ {remote}'))
        yield rows
        previous=current

def parse_line(mode,line):
    if mode=='NIDS':
        return prediction(json.loads(line))
    if mode=='SSH':
        m=re.search(r'sshd(?:-session)?(?:\[\d+\])?: (Failed|Accepted) (\S+) for (?:invalid user )?(\S+) from (\S+)',line)
        if m:
            outcome,method,user,ip=m.groups()
            return dict(source='Linux',host=HOST,kind='Failure' if outcome=='Failed' else 'Success',
                        ip=str(ipaddress.ip_address(ip)),user=user,detail='SSH '+method)
    elif mode=='Suricata':
        d=json.loads(line)
        if d.get('event_type')=='alert':
            a=d['alert']
            return dict(source='Suricata',host=d['dest_ip'],ip=d['src_ip'],kind='IDS alert',
                        level={1:'High',2:'Medium',3:'Low'}.get(a.get('severity'),'Medium'),
                        detail=str(a['signature'])+' | '+str(d.get('timestamp','')))
    elif mode=='Firewall':
        m=re.search(r'\bSRC=(\S+).*?\bDST=(\S+).*?\bDPT=(\d+)',line)
        if m and '[UFW BLOCK]' in line:
            return dict(source='Firewall',ip=m[1],host=m[2],kind='Denied',detail=m[3])

def follow(mode,path):
    # Start at EOF, then follow appends. Reopen rotated files from the beginning.
    with open(path,'rb') as f:
        f.seek(0,2)
        identity=os.fstat(f.fileno()).st_ino
        pos=f.tell()
    while True:
        rows=[]
        with open(path,'rb') as f:
            st=os.fstat(f.fileno())
            if identity!=st.st_ino or st.st_size<pos:
                pos=0
                identity=st.st_ino
            f.seek(pos)
            for _ in range(500):
                line=f.readline(1048577)
                if len(line)>1048576:
                    raise ValueError('Line exceeds 1 MB')
                if not line.endswith(b'\n'):
                    break
                pos=f.tell()
                try:
                    row=parse_line(mode,line.decode('utf8','replace'))
                    if row:
                        rows.append(row)
                except (KeyError,ValueError,TypeError,AttributeError):
                    continue
        yield rows

def windows():
    ps=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    script=Path(__file__).with_name('security.ps1')
    while True:
        raw=command([str(ps),'-NoProfile','-NonInteractive','-File',str(script)])
        rows=[]
        for line in raw.splitlines():
            if not line.strip():
                continue
            d=json.loads(line)
            rows.append(dict(source='Windows',host=HOST,ip=d['ip'] or '-',user=d['user'] or '-',
                kind='Failure' if d['code']==4625 else 'Success',ts=int(d['ts']),
                detail=f"Event {d['code']} · Logon type {d['type']}",ref=str(d['ref'])+'-'+str(d['ts'])))
        yield rows

def watch(dbpath,label,factory,interval,stop):
    db=connect(dbpath)
    while not stop.is_set():
        try:
            for rows in factory():
                ingest(db,'live',rows)
                status[label]=dict(ok=True,text='Listening',checked=stamp())
                if stop.wait(interval):
                    db.close()
                    return
        except Exception as e:
            status[label]=dict(ok=False,text=type(e).__name__+' · check access, file or command',checked=stamp())
            stop.wait(12)
    db.close()

def files(folder):
    """Non-recursive, metadata only. Never modify the watched directory."""
    previous=None
    while True:
        current={}
        for p in Path(folder).iterdir():
            if p.is_symlink() or not p.is_file():
                continue
            st=p.stat()
            current[p.name]=(st.st_mtime_ns,st.st_size)
            if len(current)>5000:
                raise ValueError('Folder exceeds 5000 files')
        rows=[]
        if previous is not None:
            changes=sum(current.get(k)!=previous.get(k) for k in current.keys()|previous.keys())
            if changes:
                rows.append(dict(source='Files',host=HOST,kind='File burst' if changes>=10 else 'Changed',
                                detail=f'{changes} changed entries since last scan'))
        yield rows
        previous=current

def heartbeat():
    """Local collection signal. No network probing."""
    import platform,shutil
    while True:
        usage=shutil.disk_usage(Path.home())
        free=round(100*usage.free/usage.total,1)
        yield [dict(source='Host',host=HOST,kind='Heartbeat',
                    detail=f'{platform.system()} {platform.release()} · home volume {free}% free')]
