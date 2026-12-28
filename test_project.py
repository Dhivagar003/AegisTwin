import unittest,tempfile,threading,time,os,json
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import server,identity,intelligence,engine,sensors,twin

class Lab(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.path=Path(cls.temp.name)/'db'
        cls.app=server.create(cls.path)
        cls.client=TestClient(cls.app,base_url='http://127.0.0.1',headers={'X-Workspace':'twin'})
        cls.pwd='not-a-real-password'
        cls.key=cls.client.post('/api/login',json=dict(name='admin',password=cls.pwd,setup=cls.app.state.auth.setup)).json()['key']
        for name,role in [('junior','L1'),('lead','L2'),('reviewer','Auditor')]:
            cls.client.post('/api/account',headers={'authorization':'Bearer '+cls.key},json=dict(name=name,password=cls.pwd,role=role)).raise_for_status()
            setattr(cls,name,cls.client.post('/api/login',json=dict(name=name,password=cls.pwd)).json()['key'])

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        cls.temp.cleanup()

    def api(self,op,key=None,status=200,**d):
        r=self.client.post('/api/'+op,headers={'authorization':'Bearer '+(key or self.key)},json=d)
        self.assertEqual(r.status_code,status,r.content[:300])
        return r.json() if op!='pdf' else r.content

    def test_ui_files(self):
        for url in ['/','/web/ui.js','/web/style.css']:
            self.assertEqual(self.client.get(url).status_code,200)
        self.assertEqual(self.client.get('/web/start.py').status_code,404)

    def test_startup(self):
        with patch('mimetypes.guess_type',return_value=('text/plain',None)):
            js=self.client.get('/web/ui.js?v=2')
            self.assertEqual(js.headers['content-type'].split(';')[0],'text/javascript')
            self.assertEqual(js.headers['x-content-type-options'],'nosniff')
        self.assertIn('first',self.api('status'))

    def test_auth(self):
        self.api('overview','invalid',401)
        self.api('login',status=401,name='admin',password='wrong')
        self.assertEqual(self.client.post('/api/status',headers={'Origin':'https://other.invalid'}).status_code,403)

    def test_access(self):
        self.api('account',self.lead,403)
        self.api('snapshot',self.junior,403)
        self.api('asset',self.reviewer,403)
        self.api('decision',self.junior,403,state='Closed')
        self.api('approve',self.lead,403)
        self.api('audit',self.junior,403)

    def test_local_heartbeat(self):
        ev=next(sensors.heartbeat())[0]
        self.assertEqual(ev['host'],sensors.HOST)
        self.assertEqual(ev['kind'],'Heartbeat')
        self.assertIn('% free',ev['detail'])

    def test_otp(self):
        self.assertEqual(identity.totp('GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ',1),'287082')
        self.api('account',name='otp',role='L1',password=self.pwd)
        k=self.api('login',name='otp',password=self.pwd)['key']
        secret=self.api('mfaStart',k)['secret']
        code=identity.totp(secret,int(time.time()//30))
        self.api('mfaConfirm',k,code=code)
        self.api('login',status=401,name='otp',password=self.pwd,code=code)

    def test_decision(self):
        r=self.api('overview',q='High')['rows'][0]
        d=dict(id=r['id'],version=r['version'],owner='lead',state='Escalated',note='Verify MFA')
        self.api('decision',self.junior,**d)
        self.api('decision',self.junior,400,**d)
        self.assertIn(b'%PDF',self.api('pdf',id=r['id'])[:8])
        with closing(engine.connect(self.path)) as db:
            self.assertEqual(engine.case(db,r['id'])['history'][0]['note'],'Verify MFA')
        self.assertTrue(self.api('audit',self.reviewer)['check']['valid'])

    def test_scenario(self):
        r=self.api('simulate',root='Identity',delay=60,standby=10)
        self.assertEqual(r['base']['loss'],40000)
        self.assertAlmostEqual(r['savings'],26666.67,places=2)
        self.assertEqual(r['base']['total'],80)
        self.assertEqual(self.api('simulate',root='Identity',delay=60,standby=0)['alternate']['loss'],0)

    def test_cycle(self):
        self.api('asset',name='Identity',kind='Service',rate=0,minutes=0,deps=['Storefront'],status=400)
        self.assertEqual(next(a for a in self.api('overview')['assets'] if a['name']=='Identity')['deps'],[])

    def test_restore(self):
        self.api('snapshot',self.lead)
        sid=self.api('recovery')['snapshots'][0]['id']
        self.api('asset',name='Extra',kind='Service',rate=123,minutes=1,deps=[])
        self.api('request',reason='Test separation',sid=sid)
        jid=self.api('recovery')['jobs'][0]['id']
        self.api('approve',id=jid,status=400)
        self.api('reject',id=jid)
        self.api('request',self.lead,reason='Approved lab restore',sid=sid)
        jid=self.api('recovery')['jobs'][0]['id']
        self.api('approve',id=jid)
        self.api('approve',id=jid,status=400)
        self.assertEqual(len(self.api('overview')['assets']),8)

    def test_tamper(self):
        with tempfile.TemporaryDirectory() as t,closing(engine.connect(t+'/tmp')) as db:
            db.executescript(engine.SCHEMA+twin.SCHEMA)
            server.seed(db)
            db.execute("UPDATE snapshots SET body='[]'")
            db.execute("INSERT INTO jobs VALUES(1,1,'lead','test','Pending','')")
            with self.assertRaises(ValueError):
                twin.restore(db,1,'admin')
            db.execute("UPDATE audit SET actor='modified'")
            self.assertFalse(twin.verify(db)['valid'])

    def test_import(self):
        self.api('prediction',payload=json.loads(Path('examples/prediction.json').read_text()))
        r=self.client.post('/api/mail',headers={'authorization':'Bearer '+self.key},content=Path('examples/review.eml').read_bytes())
        self.assertEqual(r.json()['kind'],'Mail mismatch')
        self.assertEqual(self.api('overview',zone='imports')['stats'][0],2)
        self.assertEqual(self.api('overview')['stats'][0],26)

    def test_file_changes(self):
        with tempfile.TemporaryDirectory() as t:
            feed=sensors.files(t)
            self.assertEqual(next(feed),[])
            for i in range(11):
                Path(t,str(i)).touch()
            self.assertEqual(next(feed)[0]['kind'],'File burst')

    def test_activity_model(self):
        with closing(engine.connect(':memory:')) as db:
            db.executescript(engine.SCHEMA+twin.SCHEMA)
            engine.ingest(db,'live',[dict(ts=int(time.time())-60*i,kind='Observed',source='TCP') for i in range(1,45)])
            a=intelligence.activity(db,'live')
            self.assertGreaterEqual(a['trained'],30)
            self.assertIn('label',a)

    def test_live_file_to_case(self):
        log=Path(self.temp.name)/'auth.log'
        log.write_text('old\n')
        stop=threading.Event()
        thread=threading.Thread(target=sensors.watch,args=(self.path,'test',lambda:sensors.follow('SSH',log),.05,stop))
        thread.start()
        try:
            for _ in range(100):
                if sensors.status.get('test',{}).get('ok'):
                    break
                time.sleep(.02)
            with log.open('a') as f:
                for kind in ['Failed']*5+['Accepted']:
                    f.write(f'host sshd[123]: {kind} password for lab from 192.0.2.4 port 22 ssh2\n')
            for _ in range(100):
                result=self.api('overview',zone='live')
                if result['stats'][0]==6:
                    break
                time.sleep(.02)
            self.assertEqual(result['stats'],[6,2,1,0])
            self.assertEqual(result['assets'][0]['risk'],58)
        finally:
            stop.set()
            thread.join()
    def test_window(self):
        r=dict(source='Linux',host='pc',ip='192.0.2.4',user='a',kind='Failure')
        with closing(engine.connect(self.path)) as db:
            for gap in [300,301]:
                engine.ingest(db,str(gap),[dict(r,ts=i) for i in range(5)]+[dict(r,ts=gap,kind='Success')])
                self.assertEqual(engine.summary(db,str(gap))['stats'][2],int(gap==300))

    def test_firewall(self):
        with closing(engine.connect(self.path)) as db:
            engine.ingest(db,'ufw',[sensors.parse_line('Firewall',f'[UFW BLOCK] SRC=192.0.2.1 DST=192.0.2.2 DPT={p}') for p in [1,2,3,3,4]])
            self.assertEqual(engine.summary(db,'ufw')['stats'],[5,1,0,0])

    def test_suricata(self):
        d={'event_type':'alert','src_ip':'192.0.2.4','dest_ip':'192.0.2.5','alert':{'signature':'lab','severity':1}}
        self.assertEqual(sensors.parse_line('Suricata',json.dumps(d))['level'],'High')

    def test_windows_fixture(self):
        d={'code':4625,'ip':'192.0.2.3','user':'lab','ref':8,'ts':100,'type':3}
        with patch.dict('os.environ',{'SystemRoot':'C:/Windows'}),patch.object(sensors,'command',return_value=json.dumps(d)):
            rows=next(sensors.windows())
            self.assertEqual(rows[0]['kind'],'Failure')
            with closing(engine.connect(self.path)) as db:
                self.assertEqual(engine.ingest(db,'windows',rows*2),1)

    def test_tcp_fixture(self):
        with patch.object(sensors,'connections',return_value=[('192.0.2.1:80','192.0.2.2:100'),('127.0.0.1:80','127.0.0.1:100')]):
            feed=sensors.network()
            self.assertEqual(len(next(feed)),1)
            self.assertEqual(next(feed),[])

    def test_prediction_stream(self):
        f=Path(self.temp.name)/'predictions.jsonl'
        f.touch()
        stream=sensors.follow('NIDS',f)
        self.assertEqual(next(stream),[])
        data=(server.ROOT/'examples/prediction.json').read_text().strip()
        f.write_text('invalid\n'+data)
        self.assertEqual(next(stream),[])
        with f.open('a') as out:
            out.write('\n')
        self.assertEqual(next(stream)[0]['kind'],'Anomaly')
        self.assertEqual(next(stream),[])

if __name__=='__main__':
    unittest.main()
