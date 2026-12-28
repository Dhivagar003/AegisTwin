import secrets,hashlib,hmac,base64,time,re,struct
from twin import log
from fastapi import HTTPException

def hashpass(password,salt):
    return hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=2**15,r=8,p=3,maxmem=64*1024**2).hex()

def totp(secret,step):
    raw=hmac.digest(base64.b32decode(secret),struct.pack('>Q',step),'sha1')
    idx=raw[-1]&15
    return f'{(int.from_bytes(raw[idx:idx+4],"big")&0x7fffffff)%1000000:06}'

def check(secret,code,last):
    now=int(time.time()//30)
    for step in [now,now-1,now+1]:
        if step>last and hmac.compare_digest(totp(secret,step),str(code).encode().decode('ascii','ignore')):
            return step
    raise HTTPException(401,'Invalid or already used code. Wait for a fresh code.')

def add(db,d,actor):
    name=d['name'].lower().strip()
    if not re.fullmatch('[a-z0-9._-]{2,32}',name) or d['role'] not in ('Admin','L1','L2','Auditor') or not 12<=len(d['password'])<=128:
        raise ValueError('Use a simple username and a 12–128 character password.')
    salt=secrets.token_hex(16)
    db.execute('INSERT INTO accounts(name,role,salt,pwh) VALUES(?,?,?,?)',(name,d['role'],salt,hashpass(d['password'],salt)))
    log(db,actor,'Account created',name+' / '+d['role'])

class Sessions:
    def __init__(self):
        self.store={}
        self.failures=[]
        self.setup=secrets.token_urlsafe(16)

    def login(self,db,d):
        now=time.time()
        self.failures=[t for t in self.failures if t>now-60]
        if len(self.failures)>=8:
            raise HTTPException(429,'Try again after one minute.')
        self.failures.append(now)
        name=d['name'].lower().strip()
        if not db.execute('SELECT 1 FROM accounts').fetchone():
            if not secrets.compare_digest(self.setup.encode(),d.get('setup','').encode()):
                raise HTTPException(401,'Enter the first-run code from the terminal.')
            add(db,dict(d,role='Admin'),'bootstrap')
        row=db.execute('SELECT * FROM accounts WHERE name=? AND enabled=1',(name,)).fetchone()
        if not row or not secrets.compare_digest(hashpass(d['password'],row['salt']),row['pwh']):
            raise HTTPException(401,'Check your sign-in details.')
        if row['mfa']:
            step=check(row['mfa'],d.get('code',''),row['last'])
            db.execute('UPDATE accounts SET last=? WHERE name=?',(step,name))
        self.failures.pop()
        self.store={k:s for k,s in self.store.items() if s['until']>now}
        key=secrets.token_urlsafe(32)
        self.store[key]=dict(name=name,role=row['role'],until=now+8*3600)
        log(db,name,'Sign in',row['role'])
        return key

    def get(self,key):
        s=self.store.get(key)
        if not s or s['until']<time.time():
            raise HTTPException(401,'Sign in again.')
        return s
