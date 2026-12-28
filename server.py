import threading, time, json, sqlite3, os, base64, secrets
from contextlib import closing
from pathlib import Path
from fastapi import FastAPI,Request,HTTPException,Response
from fastapi.responses import JSONResponse,FileResponse
from starlette.concurrency import run_in_threadpool
import engine,twin,sensors,identity,intelligence
from engine import records
from twin import log

ROOT=Path(__file__).resolve().parent

def seed(db):
    if db.execute("SELECT 1 FROM events WHERE zone='practice'").fetchone():
        return
    with db:
        for name,kind,rate,minutes,deps in twin.DEMO:
            twin.insert(db,'practice',dict(name=name,kind=kind,rate=rate,minutes=minutes,deps=deps))
        twin.capture(db,'practice','system')
    engine.ingest(db,'practice',engine.practice(json.loads((ROOT/'sample.json').read_text())))

def require(s,*roles):
    if s['role'] not in roles:
        raise HTTPException(403,'Insufficient role for this action.')

def create(path,model=''):
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    engine.initialize(path)
    auth=app.state.auth=identity.Sessions()
    lock=threading.RLock()
    with closing(engine.connect(path)) as db:
        seed(db)
        app.state.first=not db.execute('SELECT 1 FROM accounts').fetchone()

    @app.middleware('http')
    async def guard(request:Request,call_next):
        host=request.headers.get('host','')
        if host.split(':')[0] not in ('localhost','127.0.0.1') or request.headers.get('origin','http://'+host)!='http://'+host:
            return JSONResponse({'detail':'Local only'},status_code=403)
        if request.method=='POST' and request.headers.get('x-workspace')!='twin':
            return JSONResponse({'detail':'Missing workspace header'},status_code=403)
        resp=await call_next(request)
        resp.headers['Content-Security-Policy']="default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"
        resp.headers['Cache-Control']='no-store'
        resp.headers['X-Content-Type-Options']='nosniff'
        return resp

    @app.get('/')
    def home():
        return FileResponse(ROOT/'web/index.html',media_type='text/html')

    @app.get('/web/{file}')
    def static(file:str):
        if file not in ('ui.js','style.css'):
            raise HTTPException(404)
        return FileResponse(ROOT/'web'/file, media_type='text/javascript' if file=='ui.js' else 'text/css')

    def dispatch(op,d,key):
        with lock, closing(engine.connect(path)) as db, db:
            if op=='status':
                return dict(first=not db.execute('SELECT 1 FROM accounts').fetchone())
            if op=='login':
                return dict(key=auth.login(db,d))
            s=auth.get(key)
            user=s['name']
            z=d.get('zone','practice')
            if z not in ('live','practice','imports'):
                raise ValueError('Unknown workspace')
            if op=='logout':
                auth.store.pop(key,None)
                return {}
            if op=='who':
                return dict(user=user,role=s['role'],mfa=bool(db.execute('SELECT mfa FROM accounts WHERE name=?',(user,)).fetchone()[0]),model=model)
            if op=='mfaStart':
                if db.execute('SELECT mfa FROM accounts WHERE name=?',(user,)).fetchone()[0]:
                    raise ValueError('Authenticator already active.')
                s['pending']=base64.b32encode(secrets.token_bytes(20)).decode()
                return dict(secret=s['pending'])
            if op=='mfaConfirm':
                step=identity.check(s['pending'],d['code'],0)
                if not db.execute("UPDATE accounts SET mfa=?,last=? WHERE name=? AND mfa=''",(s.pop('pending'),step,user)).rowcount:
                    raise ValueError('Already active')
                for token in list(auth.store):
                    if token!=key and auth.store[token]['name']==user:
                        del auth.store[token]
                log(db,user,'Authenticator enabled',user)
                return {}
            if op=='users':
                require(s,'Admin')
                return records(db,"SELECT name,role,enabled,mfa!='' AS mfa FROM accounts")
            if op=='account':
                require(s,'Admin')
                identity.add(db,d,user)
                return {}
            if op=='toggle':
                require(s,'Admin')
                if d['name']==user:
                    raise ValueError('Cannot disable your own session.')
                db.execute('UPDATE accounts SET enabled=1-enabled WHERE name=?',(d['name'],))
                for token in list(auth.store):
                    if auth.store[token]['name']==d['name']:
                        del auth.store[token]
                log(db,user,'Account access toggled',d['name'])
                return {}
            if op=='overview':
                a=engine.summary(db,z,d.get('q',''),d.get('state',''),max(0,int(d.get('offset',0))),d.get('tab','cases'))
                return dict(a,assets=twin.overview(db,z),health=sensors.status.copy() if z=='live' else {},
                    runs=records(db,'SELECT * FROM runs WHERE zone=? ORDER BY id DESC LIMIT 8',(z,)))
            if op=='activity':
                return intelligence.activity(db,z)
            if op in ('case','pdf','assistant'):
                return engine.case(db,int(d['id']))
            if op=='audit':
                require(s,'Admin','Auditor','L2')
                return dict(check=twin.verify(db),rows=records(db,'SELECT * FROM audit ORDER BY id DESC LIMIT 200'))
            if op=='recovery':
                return dict(snapshots=records(db,'SELECT id,ts,actor,digest FROM snapshots WHERE zone=? ORDER BY id DESC',(z,)),
                        jobs=records(db,'SELECT j.* FROM jobs j JOIN snapshots s ON s.id=j.sid WHERE s.zone=? ORDER BY j.id DESC',(z,)))
            require(s,'Admin','L2','L1')
            if op=='decision':
                if d['state']=='Closed':
                    require(s,'Admin','L2')
                engine.change(db,d,user)
                return {}
            if op in ('prediction','mail'):
                row=engine.prediction(d['payload']) if op=='prediction' else engine.email_event(d['payload'])
                engine.ingest(db,'imports',[row])
                log(db,user,'Imported evidence',row['kind'])
                return row
            if op=='simulate':
                r=twin.simulate(twin.assets(db,z),d['root'],int(d['delay']),int(d['standby']))
                db.execute('INSERT INTO runs VALUES(NULL,?,?,?,?)',(z,user,int(time.time()),twin.encode(r)))
                log(db,user,'Scenario run',z+' / '+r['root'])
                return r
            require(s,'Admin','L2')
            if op=='asset':
                twin.insert(db,z,d)
                twin.validate(twin.assets(db,z))
                log(db,user,'Asset updated',z+' / '+twin.encode({k:d[k] for k in ('name','kind','minutes','rate','deps')}))
                return {}
            if op=='snapshot':
                twin.capture(db,z,user)
                return {}
            if op=='request':
                reason=d['reason'].strip()
                if not 3<=len(reason)<=500 or not db.execute('SELECT 1 FROM snapshots WHERE id=? AND zone=?',(d['sid'],z)).fetchone():
                    raise ValueError('Choose a snapshot and enter a reason.')
                db.execute("INSERT INTO jobs VALUES(NULL,?,?,?,'Pending','')",(d['sid'],user,reason))
                log(db,user,'Restore requested',f"{z} #{d['sid']} {reason}")
                return {}
            if op in ('approve','reject'):
                require(s,'Admin')
                if op=='approve':
                    twin.restore(db,int(d['id']),user)
                else:
                    db.execute("UPDATE jobs SET status='Rejected',approver=? WHERE id=? AND status='Pending'",(user,d['id']))
                    log(db,user,'Rejected request',d['id'])
                return {}
            raise HTTPException(404)

    @app.post('/api/{op}')
    async def route(op:str,request:Request):
        raw=bytearray()
        async for chunk in request.stream():
            if len(raw)+len(chunk)>1000000:
                raise HTTPException(413,'Limit 1 MB')
            raw.extend(chunk)
        try:
            d={'payload':bytes(raw)} if op=='mail' else json.loads(raw or b'{}')
            key=request.headers.get('authorization','').removeprefix('Bearer ')
            result=await run_in_threadpool(dispatch,op,d,key)
            if op=='pdf':
                return Response(await run_in_threadpool(intelligence.pdf,result),media_type='application/pdf')
            if op=='assistant':
                return dict(text=await run_in_threadpool(intelligence.assist,result,model))
            return result
        except sqlite3.IntegrityError:
            raise HTTPException(409,'Name already in use.')
        except (ValueError,KeyError,IndexError,TypeError,AttributeError,OverflowError,RecursionError) as ex:
            raise HTTPException(400,str(ex)[:180] if type(ex)==ValueError else 'Check the submitted fields.')
    return app
