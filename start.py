from pathlib import Path
import argparse,threading,webbrowser,os
import uvicorn
import sensors
from server import create

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8765)
    for option in ('ssh','firewall','suricata','nids','watch'):
        parser.add_argument('--'+option,type=Path)
    parser.add_argument('--windows',action='store_true')
    parser.add_argument('--no-tcp',action='store_true')
    parser.add_argument('--no-browser',action='store_true')
    parser.add_argument('--ollama',default='')
    args=parser.parse_args()
    if os.name!='nt':
        os.umask(0o077)
    folder=Path.home()/'.aegistwin'
    folder.mkdir(exist_ok=True)
    path=folder/'workspace.sqlite'
    app=create(path,args.ollama)
    feeds=[] if os.environ.get('AEGIS_CONTAINER')=='1' else [('Host',sensors.heartbeat,60)]
    if not args.no_tcp:
        feeds.append(('TCP',sensors.network,3))
    if args.windows and sensors.WINDOWS:
        feeds.append(('Windows',sensors.windows,8))
    if args.watch:
        feeds.append(('Files',lambda:sensors.files(args.watch),5))
    for name,f in [('SSH',args.ssh),('Firewall',args.firewall),('Suricata',args.suricata),('NIDS',args.nids)]:
        if f:
            feeds.append((name,lambda name=name,f=f:sensors.follow(name,f),1))
    stop=threading.Event()
    for name,factory,delay in feeds:
        threading.Thread(target=sensors.watch,args=(path,name,factory,delay,stop),daemon=True).start()
    url=f'http://127.0.0.1:{args.port}'
    print('AegisTwin |',url,'| Ctrl+C to stop',flush=True)
    if app.state.first:
        print('Private first-run code:',app.state.auth.setup,flush=True)
    if not args.no_browser:
        threading.Timer(1.5,lambda:webbrowser.open(url)).start()
    try:
        uvicorn.run(app,host='0.0.0.0' if os.environ.get('AEGIS_CONTAINER')=='1' else '127.0.0.1',port=args.port,access_log=False,proxy_headers=False)
    finally:
        stop.set()
