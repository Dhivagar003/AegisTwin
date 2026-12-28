(()=>{
'use strict';
const $=id=>document.getElementById(id), esc=x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;');
const time=t=>t?new Date(t*1000).toISOString().slice(0,19).replace('T',' '):'No events';
const money=n=>'₹'+Number(n).toLocaleString('en-IN',{maximumFractionDigits:2});
const pill=(s,c='muted')=>'<span class="pill '+c+'">'+esc(s)+'</span>';
const button=(label,op,id='',cls='')=>'<button type="button" class="'+cls+'" data-op="'+op+'" data-id="'+esc(id)+'">'+esc(label)+'</button>';
const options=(items,chosen)=>items.map(n=>'<option '+(n===chosen?'selected':'')+'>'+esc(n)+'</option>').join('');
const field=(label,name,value='',type='text',extra='required')=>'<label>'+esc(label)+'<input name="'+name+'" value="'+esc(value)+'" type="'+type+'" '+extra+'></label>';
const form=(id,body,submit)=>'<form id="'+id+'">'+body+'<button class="primary">'+esc(submit)+'</button></form>';
const table=(headers,rows)=>'<section class="table"><table><thead><tr>'+headers.map(h=>'<th>'+esc(h)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(cells=>'<tr>'+cells.map(x=>'<td>'+x+'</td>').join('')+'</tr>').join('')+'</tbody></table>'+(!rows.length?'<p class="hint">No matching records in this workspace.</p>':'')+'</section>';
let key=null,me,data,view='Twin',offset=0,request=0,toastTimer,zone='practice',selected='',scenario=null,activity=null,first=false;
// Privacy settings can block the sessionStorage getter, reads or writes.
function readSession(){
 try{return window.sessionStorage.getItem('at')}catch{return null}
}
function saveSession(token){
 key=token;
 try{
   if(token)window.sessionStorage.setItem('at',token);
   else window.sessionStorage.removeItem('at');
   return true;
 }catch{return false}
}
const admin=()=>me.role==='Admin',senior=()=>admin()||me.role==='L2',write=()=>me.role!=='Auditor';
function notify(s){
 if($('modal').open){$('warning').textContent=s;return}
 $('toast').textContent=s;$('toast').hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').hidden=true,5000);
}
function modal(title,html){
 $('dialogTitle').textContent=title;$('dialogBody').innerHTML=html+'<p class="error" id="warning"></p>';
 if(!$('modal').open)$('modal').showModal();
 $('modal').scrollTop=0;
}
async function api(op,d={},binary=false){
 const resp=await fetch('/api/'+op,{signal:AbortSignal.timeout(op==='assistant'?95000:30000),method:'POST',headers:{'X-Workspace':'twin',Authorization:'Bearer '+(key||'')},body:binary?d:JSON.stringify({zone,...d})});
 if(!resp.ok){
   if(resp.status===401&&op!=='login'&&op!=='mfaConfirm'){saveSession(null);location.reload()}
   throw Error((await resp.json()).detail||'Request failed');
 }
 return op==='pdf'?resp.blob():resp.json();
}
async function init(){
 if(!key){
  first=(await api('status')).first;
  $('entry').innerHTML='<h2>'+(first?'Create your administrator':'Sign in')+'</h2><p>'+(first?'Copy the private first-run code from your terminal.':'Use your local AegisTwin account.')+'</p>'+
   form('login',field('Username','name')+field('Password · 12 or more characters','password','','password','minlength="12" maxlength="128" required')+(first?field('First-run code','setup','','password'):field('Authenticator code, if enabled','code','','text','inputmode="numeric"')),first?'Create workspace':'Sign in');
  return;
 }
 me=await api('who');
 $('gate').hidden=true;$('shell').hidden=false;
 $('identity').textContent=me.user+' · '+me.role;
 const pages=[['Twin','◈'],['Scenarios','⇄'],['Incidents','◎'],['Events','≋'],['Recovery','↺'],['Sources','⌁'],...(me.role!=='L1'?[['Audit','▤']]:[]),['Settings','⚙']];
 $('menu').innerHTML=pages.map(([name,ico])=>'<button data-op="page" data-id="'+name+'"><b>'+ico+'</b>'+name+'</button>').join('');
 await navigate(view);
}
const heads={Twin:'Infrastructure twin',Scenarios:'Outage simulator',Incidents:'Incident queue',Events:'Event explorer',Recovery:'Recovery approvals',Sources:'Data sources',Audit:'Audit trail',Settings:'Access & security'};
async function navigate(v){
 view=v;offset=0;scenario=null;activity=null;request++;
 $('page').innerHTML='';$('title').textContent=heads[v];
 $('eyebrow').textContent='AEGISTWIN   /   '+zone.toUpperCase();
 $('description').textContent=['Settings','Audit'].includes(v)?'Account and audit information spans all workspaces.':{practice:'Practice lab · Synthetic company data. Changes here stay separate from live sensors.',live:'Live sensors · Local telemetry and manually defined dependencies. Times in UTC.',imports:'Imported evidence · File results are separate from live events.'}[zone];
 document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('active',b.dataset.id===v));
 if(['Events','Incidents'].includes(v)){
  $('page').innerHTML='<div class="row"><input id="search" type="search" placeholder="Search records…" aria-label="Search records">'+(v==='Incidents'?'<select id="filter" aria-label="Case state"><option value="">All states</option>'+options(['New','Investigating','Escalated','Closed'])+'</select>':'')+'</div><div id="results"></div>';
  $('search').oninput=()=>{offset=0;refresh().catch(err)};
  if($('filter'))$('filter').onchange=$('search').oninput;
 }
 await refresh();
}
async function refresh(){
 const n=++request;
 const op=({Audit:'audit',Recovery:'recovery',Settings:admin()?'users':'who'})[view]||'overview';
 const d=await api(op,{q:$('search')?.value||'',state:$('filter')?.value||'',offset,tab:view==='Events'?'events':'cases'});
 if(n!==request)return;
 $('clock').textContent='Updated '+time(Date.now()/1000).slice(-8)+' UTC';
 if(op==='overview')data=d;
 if(view==='Twin'){
  drawTwin();
  if(!activity||Date.now()-activity.at>60000){
   let a=await api('activity');
   if(n===request){activity={...a,at:Date.now()};drawTwin()}
  }
 }else if(view==='Events'||view==='Incidents')drawRows();
 else if(view==='Scenarios')simulatePage();
 else if(view==='Sources')sources();
 else if(view==='Recovery')recovery(d);
 else if(view==='Settings')settings(d);
 else if(view==='Audit')audit(d);
}
let spatial=false,angle=0;
function map(items){
 if(!items.length)return '<p>No assets yet. Add a host or wait for sensor data.</p>';
 const depth=new Map(),groups=[];
 for(let i=0;i<items.length;i++)for(const a of items){
  if(!depth.has(a.name)&&a.deps.every(x=>depth.has(x))){
   const level=Math.max(-1,...a.deps.map(x=>depth.get(x)))+1;
   depth.set(a.name,level);(groups[level]??=[]).push(a);
  }
 }
 const w=Math.max(610,groups.length*150),h=Math.max(310,Math.max(...groups.map(g=>g.length))*105);
 const pos=new Map();
 groups.forEach((g,i)=>g.forEach((a,j)=>pos.set(a.name,[w*(i+.5)/groups.length,h*(j+.5)/g.length-8])));
 if(spatial){
  // Orthographic projection of dependency depth, row and asset type.
  for(const a of items){
   const [x,y]=pos.get(a.name),u=x-w/2,v=y-h/2;
   const z={Host:0,Service:39,Database:75,Network:110}[a.kind]-45;
   pos.set(a.name,[w/2+.85*(u*Math.cos(angle)+z*Math.sin(angle)),h/2+.73*v+.24*(z*Math.cos(angle)-u*Math.sin(angle))*Math.min(1,h/w)]);
  }
 }
 let lines='',nodes='';
 for(const a of items){
  const [x,y]=pos.get(a.name),color=a.risk>=40?'#ff937e':a.risk?'#ffcd72':'#65e6c9';
  for(const dep of a.deps){
   const [u,v]=pos.get(dep),m=(u+x)/2;
   if(spatial){
    const dist=Math.max(1,Math.hypot(x-u,y-v));
    lines+='<line x1="'+u+'" y1="'+v+'" x2="'+(x-24*(x-u)/dist)+'" y2="'+(y-24*(y-v)/dist)+'" stroke="#6595b1" marker-end="url(#tip)"/>';
    continue;
   }
   lines+='<path d="M'+u+' '+v+' C'+m+' '+v+' '+m+' '+y+' '+(x-24)+' '+y+'" stroke="'+(a.name===selected?'#8af6db':'#52728a')+'" fill="none" stroke-width="2" marker-end="url(#tip)"/>';
  }
  const icon={Service:'◇',Host:'▣',Database:'▤',Network:'◉'}[a.kind];
  nodes+='<g class="node" role="button" tabindex="0" aria-label="'+esc(a.name)+'" data-op="node" data-id="'+esc(a.name)+'" transform="translate('+x+' '+y+')"><title>'+esc(a.name)+' · '+a.risk+'/100</title>'+
   (a.name===selected?'<circle r="31" fill="none" stroke="'+color+'" stroke-dasharray="3 4"/>':'')+
   '<circle r="21" fill="#152f43" stroke="'+color+'" stroke-width="2"/><text text-anchor="middle" y="7" style="fill:'+color+';font-size:21px">'+icon+'</text><text text-anchor="middle" y="43">'+esc(a.name.length>16?a.name.slice(0,14)+'…':a.name)+'</text></g>';
 }
 return '<div class="canvas"><svg class="network" style="min-width:'+w+'px" viewBox="0 0 '+w+' '+h+'"><defs><marker id="tip" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto"><path d="M0 0L6 3L0 6" fill="#8caebf"/></marker></defs>'+lines+nodes+'</svg></div>';
}
function drawTwin(){
 let a=data.assets.find(x=>x.name===selected)||data.assets.find(x=>x.name==='Identity')||data.assets[0];
 selected=a?.name||'';
 const metrics=[['Tracked assets',data.assets.length],['Open incidents',data.stats[1]],['High priority',data.stats[2]],['Events stored',data.stats[0]]];
 const side=a?'<small>SELECTED ASSET</small><h2>'+esc(a.name)+'</h2>'+pill(a.kind)+' '+pill('Risk '+a.risk+'/100',a.risk>=40?'High':a.risk?'Medium':'good')+
 '<div class="tile"><p>Depends on</p>'+esc(a.deps.join(', ')||'No upstream assets')+'</div><div class="tile"><p>Direct consumers</p>'+esc(data.assets.filter(x=>x.deps.includes(a.name)).map(x=>x.name).join(', ')||'None')+'</div><div class="tile"><p>Impact rate · restart time</p>'+money(a.rate)+'/h · '+a.minutes+' min</div><div class="tile"><p>Last observation · UTC</p>'+time(a.last)+'</div><div class="row">'+button('Simulate outage','page','Scenarios','primary')+(senior()?button('Edit','edit',a.name):'')+'</div>':'No asset selected.';
 $('page').innerHTML='<div class="metrics">'+metrics.map(([label,n])=>'<article><small>'+label.toUpperCase()+'</small><b>'+n+'</b></article>').join('')+'</div>'+
 '<div class="split"><section class="map"><div class="row"><h2>Service dependencies</h2><div class="right">'+button(spatial?'Flat map':'3D view','spatial')+(spatial?button('↶','turn','-1')+button('↷','turn','1'):'')+(senior()?button('+ Asset','edit'):'')+'</div></div><p>Provider → consumer · Select any node to inspect it.</p>'+map(data.assets)+'<p style="margin-top:14px"><span style="color:#65e6c9">●</span> No score &nbsp; <span style="color:#ffcd72">●</span> 1–39 &nbsp; <span style="color:#ff937e">●</span> 40+ &nbsp; · &nbsp; Rule-based risk</p></section><section>'+side+'</section></div>'+
 '<div class="pair"><section><div class="row"><h2>Latest incidents</h2><div class="right">'+button('All cases','page','Incidents','link')+'</div></div>'+data.rows.slice(0,4).map(r=>'<div class="tile">'+pill(r.severity,r.severity)+' '+button(r.title,'case',r.id,'link')+'<p>'+esc(r.subject)+' · '+esc(r.state)+'</p></div>').join('')+(!data.rows.length?'<p>No incidents recorded.</p>':'')+'</section><section><h2>Events per minute</h2><p>Last 30 complete minutes</p>'+(!activity?'Loading…':'<div class="chart">'+activity.series.map((v,i)=>'<div title="'+(30-i)+' min ago · '+v+' events" style="height:'+Math.max(2,100*v/Math.max(1,...activity.series))+'%"></div>').join('')+'</div><p>'+esc(activity.label||('Activity model needs 30 active minutes · '+activity.trained+' collected'))+'</p>')+'<div class="tags">'+data.sources.map(s=>pill(s.source+' · '+s.total)).join('')+'</div></section></div>';
}
function edit(id){
 const a=data.assets.find(x=>x.name===id)||{name:'',rate:0,minutes:5,deps:[]};
 modal(id?'Edit asset':'Register asset',form('asset',field('Name','name',a.name,'text',id?'readonly':'required maxlength="64"')+
 '<label>Type<select name="kind">'+options(['Host','Service','Network','Database'],a.kind)+'</select></label><div class="pair">'+field('INR per hour lost','rate',a.rate,'number','min="0" required')+field('Restart minutes','minutes',a.minutes,'number','min="0" max="1440" required')+'</div><p>Depends on · choose upstream providers</p>'+
 data.assets.filter(x=>x.name!==id).map(x=>'<label><input type="checkbox" name="deps" value="'+esc(x.name)+'" '+(a.deps.includes(x.name)?'checked':'')+'> '+esc(x.name)+'</label>').join(''),'Save asset'));
}
function simulatePage(){
 if(!data.assets.length){$('page').innerHTML='<section>Add an asset on the Twin page first.</section>';return}
 const r=scenario;
 $('page').innerHTML='<div class="pair"><section><h2>Compare two recovery plans</h2><p>Simulate one unavailable asset. No machine will be disconnected.</p>'+form('simulate','<label>Starting asset<select name="root">'+options(data.assets.map(a=>a.name),r?.root||selected)+'</select></label>'+field('Baseline outage in minutes','delay',r?.delay||60,'number','min="1" max="1440" required')+field('Failover delay in minutes','standby',r?.standby??10,'number','min="0" required'),write()?'Run comparison':'Read only')+'</section><section><h2>Estimated impact</h2>'+
 (r?'<p>'+esc(r.root)+' · '+r.delay+' vs '+r.standby+' min</p><div class="tile">Baseline · '+r.base.total+' min<div class="metric">'+money(r.base.loss)+'</div></div><div class="tile">With failover · '+r.alternate.total+' min<div class="metric">'+money(r.alternate.loss)+'</div></div><p class="hint">Estimated avoided loss · '+money(r.savings)+'</p>':'<p>Each affected service restarts after its last unavailable provider returns. Assign costs only to distinct business services to avoid double counting.</p>')+'</section></div>'+
 (r?table(['Affected asset','Baseline','With failover','Baseline cost'],r.base.affected.map(x=>[esc(x.name),x.minutes+' min',(r.alternate.affected.find(a=>a.name===x.name)?.minutes||0)+' min',money(x.loss)])):'')+
 '<section><h2>Recent comparisons</h2>'+data.runs.map(x=>{let a=JSON.parse(x.result);return '<div class="tile">'+button(a.root,'run',x.id,'link')+' · '+time(x.ts)+' · '+money(a.savings)+' estimated savings</div>'}).join('')+'</section>';
 if(!write())$('simulate').querySelector('button').disabled=true;
}
function drawRows(){
 const incident=view==='Incidents';
 $('results').innerHTML=table(incident?['Case','Priority','Incident','Subject','Status','Owner','UTC']:['Event','UTC','Source','Kind','Host','Account','IP','Details'],
 data.rows.map(r=>incident?['AT-'+r.id,pill(r.severity,r.severity),button(r.title,'case',r.id,'link'),esc(r.subject),pill(r.state),esc(r.owner),time(r.ts)]:
 [button('#'+r.id,'event',r.id,'link'),time(r.ts),pill(r.source),esc(r.kind),esc(r.host),esc(r.user),esc(r.ip),esc(r.detail)]))+
 '<div class="row">Page '+(1+offset/40)+'<div class="right">'+(offset?button('Previous','prev'):'')+(data.more?button('Next','next'):'')+'</div></div>';
}
async function openCase(id){
 const c=await api('case',{id});
 const guide=c.tag==='T1110'?'Verify login with the owner. Review MFA history and saved credentials.':c.tag==='T1566.002'?'Verify the sender independently. Review click records without opening links.':'Compare this event with approved changes and baseline activity.';
 modal('AT-'+id+' · '+c.title,'<div class="tags">'+pill(c.zone)+pill(c.severity,c.severity)+pill(c.state)+(c.tag?pill('ATT&CK hypothesis · '+c.tag):'')+'</div><p class="hint">'+guide+'</p><h3>Evidence · UTC</h3>'+
 c.events.map(e=>'<details><summary>'+time(e.ts)+' · '+esc(e.source)+' · '+esc(e.kind)+'</summary><pre>'+esc(JSON.stringify(e,null,2))+'</pre></details>').join('')+
 '<h3>Case history</h3>'+c.history.map(h=>'<div class="tile">'+time(h.ts)+' · '+esc(h.owner)+' · '+esc(h.state)+'<p>'+esc(h.note)+'</p></div>').join('')+
 (write()?form('decision','<input type="hidden" name="id" value="'+id+'"><input type="hidden" name="version" value="'+c.version+'">'+field('Assigned to','owner',c.owner==='Unassigned'?me.user:c.owner)+'<label>Status<select name="state">'+options(['New','Investigating','Escalated',...(senior()?['Closed']:[])],c.state)+'</select></label><label>Reason and next steps<textarea required maxlength="3000" name="note"></textarea></label>','Save decision'):'')+
 '<div class="row tile">'+button('Export saved PDF','pdf',id)+button('Evidence JSON','json',id)+(me.model?button('Ask local model','assistant',id):'')+'</div><pre id="answer"></pre>');
}
function recovery(d){
 $('page').innerHTML='<section><div class="row"><h2>Twin configuration snapshots</h2>'+(senior()?button('Capture snapshot','snapshot','','primary'):'')+'</div><p>Restores replace the asset list, rates and dependencies only. A different administrator must approve the request. Existing telemetry and incidents remain unchanged.</p>'+
 d.snapshots.map(s=>'<div class="tile row">#'+s.id+' · '+time(s.ts)+' · '+esc(s.actor)+'<code>'+esc(s.digest.slice(0,14))+'…</code>'+(senior()?button('Request restore','request',s.id):'')+'</div>').join('')+'</section><section><h2>Approval queue</h2>'+
 d.jobs.map(j=>'<div class="tile">Snapshot #'+j.sid+' · '+esc(j.requester)+' '+pill(j.status)+' '+esc(j.approver)+'<p>'+esc(j.reason)+'</p>'+(admin()&&j.status==='Pending'?(me.user===j.requester?'Waiting for another admin.':button('Approve restore','approve',j.id))+' '+button('Reject','reject',j.id):'')+'</div>').join('')+'</section>';
}
function sources(){
 $('page').innerHTML='<div class="pair"><section><h2>Collectors</h2>'+
 (zone!=='live'?'<p>Switch to Live sensors for collector health.</p>':Object.entries(data.health).map(([k,v])=>'<div class="tile">'+esc(k)+' '+pill(v.text,v.ok?'good':'bad')+'<p>'+esc(v.checked)+'</p></div>').join('')||'<p>Waiting for collectors.</p>')+
 '<p class="hint">Optional feeds include SSH logs, Windows Security events, Suricata alerts, NIDS predictions and file change counts. See README for startup flags.</p></section>'+
 '<section><h2>Import evidence</h2><p>Analyze a local EML message or a NIDS prediction JSON, up to 1 MB. The result appears in Imported evidence.</p>'+(write()?'<input type="file" id="upload" accept=".eml,.json">':'Read only')+'</section></div>'+
 table(['Source','Events','Latest UTC'],data.sources.map(s=>[esc(s.source),s.total,time(s.last)]));
}
function audit(d){
 $('page').innerHTML='<section><h2>Decision ledger</h2>'+(d.check.valid?pill('Chain verified · '+d.check.count+' entries','good')+'<pre>'+esc(d.check.head)+'</pre>':pill('Broken at '+d.check.broken,'bad'))+'<p>Latest 200 actions. Save a trusted copy of the head separately to check for truncation.</p>'+d.rows.map(a=>'<details><summary>'+time(a.ts)+' · '+esc(a.actor)+' · '+esc(a.action)+'</summary><pre>'+esc(a.detail)+'\n'+esc(a.digest)+'</pre></details>').join('')+'</section>';
}
function settings(d){
 $('page').innerHTML='<section><h2>My account</h2><p>'+esc(me.user)+' · '+esc(me.role)+'</p>'+(me.mfa?pill('Authenticator enabled','good'):button('Set up authenticator','mfaStart'))+'<p class="hint">Local assistant · '+esc(me.model||'Off. Start with --ollama qwen3.5:4b to enable it.')+'</p></section>'+
 (admin()?'<section><h2>Accounts</h2>'+d.map(x=>'<div class="tile row">'+esc(x.name)+' '+pill(x.role)+' '+pill(x.enabled?'Active':'Disabled')+' '+(x.mfa?'MFA':'')+(x.name!==me.user?button(x.enabled?'Disable':'Enable','toggle',x.name):'')+'</div>').join('')+'</section><section><h2>Create account</h2>'+form('account',field('Username','name')+field('Password · at least 12 characters','password','','password','minlength="12" required')+'<label>Role<select name="role">'+options(['L1','L2','Auditor','Admin'])+'</select></label>','Create account')+'</section>':'');
}
function download(blob,name){
 const link=document.createElement('a');link.href=URL.createObjectURL(blob);link.download=name;link.click();setTimeout(()=>URL.revokeObjectURL(link.href),3000);
}
async function action(op,id){
 if(op==='page')return navigate(id);
 if(op==='spatial'){spatial=!spatial;angle=.4;return drawTwin()}
 if(op==='turn'){angle+=Number(id)*.35;return drawTwin()}
 if(op==='node'){selected=id;return drawTwin()}
 if(op==='edit')return edit(id);
 if(op==='case')return openCase(id);
 if(op==='event')return modal('Event #'+id,'<pre>'+esc(JSON.stringify(data.rows.find(r=>r.id==id),null,2))+'</pre>');
 if(op==='prev'||op==='next'){offset+=op==='next'?40:-40;return refresh()}
 if(op==='run'){scenario=JSON.parse(data.runs.find(r=>r.id==id).result);return simulatePage()}
 if(op==='pdf')return download(await api('pdf',{id}),'AT-'+id+'.pdf');
 if(op==='json')return download(new Blob([JSON.stringify(await api('case',{id}),null,2)],{type:'application/json'}),'AT-'+id+'.json');
 if(op==='assistant'){
  const target=$('answer');target.textContent='Waiting for local model…';
  target.textContent='Review this suggestion before acting.\n'+(await api('assistant',{id})).text;return;
 }
 if(op==='request')return modal('Restore snapshot #'+id,form('request','<input type="hidden" name="sid" value="'+id+'">'+field('Reason for restore','reason'),'Submit for approval'));
 if(op==='mfaStart'){
  const r=await api(op);
  return modal('Enable authenticator','<p>Enter this private setup key in a time-based authenticator. Keep a secure backup. There is no automatic recovery if you lose access.</p><pre>'+esc(r.secret)+'</pre>'+form('mfaConfirm',field('Six-digit code','code'),'Enable MFA'));
 }
 if(op==='approve'&&!confirm('Replace this twin configuration with the requested snapshot? A backup will be created.'))return;
 if(['snapshot','approve','reject','toggle'].includes(op)){
  await api(op,{id,name:id});await refresh();notify('Saved.');
 }
}
async function submit(f){
 const fd=new FormData(f),d=Object.fromEntries(fd);
 if(f.id==='asset'){
  d.deps=fd.getAll('deps');
  if(!f.querySelector('[readonly]')&&data.assets.some(x=>x.name===d.name.trim()))throw Error('Choose another name or edit the existing asset.');
 }
 const r=await api(f.id,d);
 if(f.id==='login'){
  const saved=saveSession(r.key);
  $('entry').innerHTML='';
  await init();
  if(!saved)notify('Signed in for this page. Refreshing will require another sign-in.');
  return;
 }
 if(f.id==='simulate')scenario=r;
 if(f.id==='decision'){await openCase(d.id);await refresh();return}
 if(f.id==='mfaConfirm')me=await api('who');
 $('modal').close();await refresh();notify('Saved.');
}
const err=e=>notify(e.message);
document.addEventListener('submit',e=>{
 e.preventDefault();const b=e.target.querySelector('button');b.disabled=true;
 submit(e.target).catch(err).finally(()=>b.disabled=false);
});
document.addEventListener('click',e=>{
 const el=e.target.closest('[data-op]');if(el)action(el.dataset.op,el.dataset.id).catch(err);
});
document.addEventListener('keydown',e=>{if(e.target.matches('.node')&&e.key==='Enter')action('node',e.target.dataset.id)});
document.addEventListener('change',async e=>{
 if(e.target.id!=='upload'||!e.target.files.length)return;
 try{
  const f=e.target.files[0];if(f.size>1000000)throw Error('File exceeds 1 MB.');
  const r=f.name.toLowerCase().endsWith('.eml')?await api('mail',f,true):await api('prediction',{payload:JSON.parse(await f.text())});
  $('zone').value=zone='imports';await navigate('Events');notify(r.kind);
 }catch(error){err(error)}
});
$('close').onclick=()=>$('modal').close();
$('logout').onclick=async()=>{try{await api('logout')}finally{saveSession(null);location.reload()}};
$('zone').onchange=()=>{zone=$('zone').value;selected='';navigate(view).catch(err)};
async function boot(){
 $('entry').textContent='Checking workspace…';
 try {
   key=readSession();
   await init();
 } catch(error){
   if(me){notify(error.message);return}
   $('entry').innerHTML='<h2>Could not load workspace</h2><p class="error">'+esc(error.message)+'</p><p>Keep the server terminal open, then retry.</p><a href="/">Retry</a>';
 }
}
boot();
setInterval(()=>{if(me&&!document.hidden&&!$('modal').open&&['Twin','Events','Incidents','Sources'].includes(view))refresh().catch(err)},5000);

})();
