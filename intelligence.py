"""Optional local assistance, activity model and PDF exports."""
import time, json, http.client, io, textwrap
from engine import stamp,records

def activity(db,z):
    # Compare the most recent complete minute against preceding whole minutes.
    end=int(time.time())//60
    data=records(db,"""SELECT ts/60 bucket,count(*) total,sum(kind='Failure') failures,
        count(distinct ip) peers,sum(kind='File burst') bursts FROM events
        WHERE zone=? AND ts>=? AND ts<? GROUP BY bucket ORDER BY bucket""",(z,(end-181)*60,end*60))
    observed={r['bucket']:[r[k] for k in ('total','failures','peers','bursts')] for r in data}
    bins=[observed.get(i,[0]*4) for i in range(end-30,end)]
    result=dict(series=[b[0] for b in bins],trained=len([i for i in observed if i<end-1]))
    if result['trained']>=30:
        try:
            from sklearn.ensemble import IsolationForest
            train=[v for i,v in observed.items() if i<end-1]
            if not bins[-1][0]:
                return dict(result,label='No activity last minute')
            model=IsolationForest(n_estimators=60,random_state=17).fit(train)
            result['label']='Unusual activity' if model.predict([bins[-1]])[0]<0 else 'Within baseline'
        except ImportError:
            result['label']='Install optional ML packages'
    return result

def assist(c,model):
    if not model:
        raise ValueError('Launch with --ollama qwen3.5:4b to use your local model.')
    # Omit raw messages, addresses, notes, identities and host names.
    payload={'title':c['title'],'priority':c['severity'],'tag':c['tag'],
             'events':[(e['source'],e['kind'],e['ts']-c['events'][0]['ts']) for e in c['events']]}
    connection=http.client.HTTPConnection('127.0.0.1',11434,timeout=80)
    try:
        body=json.dumps(dict(model=model,stream=False,think=False,options={'num_predict':350},
          prompt='As a defensive SOC reviewer give three brief verification steps and one benign explanation. No commands. Do not claim compromise. Times are offsets in seconds. Evidence: '+json.dumps(payload)))
        connection.request('POST','/api/generate',body,{'Content-Type':'application/json'})
        response=connection.getresponse()
        if response.status!=200:
            raise ValueError('Check the local Ollama model name.')
        return json.loads(response.read(500000))['response']
    except OSError:
        raise ValueError('Local Ollama did not respond.')
    finally:
        connection.close()

def pdf(c):
    from reportlab.pdfgen.canvas import Canvas
    out=io.BytesIO()
    page=Canvas(out,pagesize=(595,842))
    page.setTitle('AegisTwin incident '+str(c['id']))
    def header():
        page.setFillColorRGB(.04,.11,.18)
        page.rect(0,768,595,74,fill=1,stroke=0)
        page.setFillColorRGB(.5,1,.86)
        page.setFont('Helvetica-Bold',15)
        page.drawString(35,798,'AEGISTWIN    /    INCIDENT '+str(c['id']))
        page.setFillColorRGB(.08,.16,.25)
        page.setFont('Courier',10)
    header()
    lines=[c['zone'].upper()+'   |   '+stamp(),c['title'],c['severity']+' / '+c['state']+' / '+c['owner'],
           'ATT&CK hypothesis: '+(c['tag'] or 'Unmapped'),'','EVIDENCE IN UTC']
    for e in c['events']:
        lines.extend([f"#{e['id']} {stamp(e['ts'])} {e['source']} {e['kind']}",
                      ' '.join(e[k] for k in ['host','user','ip','detail']),''])
    lines.append('DECISION HISTORY')
    for h in c['history']:
        lines.extend([stamp(h['ts'])+' / '+h['owner']+' / '+h['state'],h['note'],''])
    y=738
    for line in lines:
        for part in textwrap.wrap(line,85) or ['']:
            if y<46:
                page.showPage()
                header()
                y=738
            page.drawString(34,y,part.encode('latin1','replace').decode('latin1'))
            y-=15
    page.save()
    return out.getvalue()
