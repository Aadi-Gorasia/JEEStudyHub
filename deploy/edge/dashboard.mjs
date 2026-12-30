export const dashboard=`<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Study Hub</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f3f4f1;color:#202823;font:15px system-ui,sans-serif}
main{max-width:1100px;margin:auto;padding:28px}header{display:flex;align-items:center;justify-content:space-between;gap:12px}
h1{font-size:30px;letter-spacing:-1.5px;margin:0}h2{font-size:18px;margin:0 0 14px}p{line-height:1.5}
section{background:white;border:1px solid #d6dbd5;border-radius:14px;padding:18px;margin:14px 0}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}.grid section{margin:0}
button,input,select{font:inherit;border:1px solid #bdc7bf;border-radius:8px;padding:10px;background:white;color:inherit}
button{background:#234b38;color:white;border-color:#234b38;cursor:pointer}button:disabled{opacity:.5;cursor:wait}
.row{display:flex;flex-wrap:wrap;gap:8px;align-items:center}input{min-width:0;flex:1}
small,.muted{color:#52635a}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;line-height:1.5}
.item{padding:10px 0;border-bottom:1px solid #e2e7e2}.item:last-child{border:0}
@media(max-width:700px){main{padding:16px}.grid{grid-template-columns:1fr}}
</style>
<main><header><div><small>PRIVATE STUDY DESK</small><h1>Study Hub</h1></div><small id="state">Locked</small></header>
<section id="login"><h2>Open your desk</h2><form id="auth" class="row"><input id="token" type="password" placeholder="Private access token" autocomplete="current-password" required><button>Unlock</button></form></section>
<div id="desk" hidden>
<div class="grid">
<section><h2>Daily packet</h2><div id="packets" class="muted"></div><div class="row"><input id="date" type="date"><button id="plan">Request packet</button></div>
<p class="row"><select id="focus"><option>All subjects</option><option>Physics</option><option>Chemistry</option><option>Mathematics</option></select><button id="save">Set focus</button></p></section>
<section><h2>Ask about your work</h2><form id="ask" class="row"><input id="question" placeholder="What tests are coming up?" required><button>Ask</button></form><pre id="answer"></pre></section>
<section><h2>Next seven days</h2><div id="events"></div></section>
<section><h2>System activity</h2><div id="jobs"></div><p id="counts" class="muted"></p></section>
</div></div><pre id="error" role="status"></pre></main>
<script>
let token='';
const el=id=>document.getElementById(id);
const day=()=>new Date(Date.now()+330*60000).toISOString().slice(0,10);
const add=(d,n)=>new Date(Date.parse(d)+n*86400000).toISOString().slice(0,10);
el('date').value=day();
async function api(path,method='GET',data){
 const r=await fetch(path,{method,headers:{Authorization:'Bearer '+token,...(data?{'Content-Type':'application/json'}:{})},...(data?{body:JSON.stringify(data)}:{})});
 if(!r.ok){let x=await r.json().catch(()=>({}));throw Error(x.error||'Request failed');}return r;
}
function show(target,items,render){
 const root=el(target);root.replaceChildren();
 if(!items.length){root.textContent='Nothing recorded yet.';return;}
 for(const x of items){const row=document.createElement('div');row.className='item';render(row,x);root.append(row);}
}
function safe(fn){return async e=>{e?.preventDefault();el('error').textContent='';try{await fn();}catch(err){el('error').textContent=err.message;}};}
async function download(day,type){
 const r=await api('/v1/pdf/'+day+'?type='+type);const url=URL.createObjectURL(await r.blob());
 const a=document.createElement('a');a.href=url;a.download=day+'-'+type+'.pdf';a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
}
async function refresh(){
 const s=await (await api('/v1/status')).json();
 el('state').textContent='Connected';el('login').hidden=true;el('desk').hidden=false;
 show('packets',s.packets,(r,p)=>{r.append(p.day+' ');for(const type of ['packet','answers']){
  const b=document.createElement('button');b.textContent=type;b.onclick=safe(()=>download(p.day,type));r.append(b);
 }});
 show('jobs',s.jobs.slice(0,8),(r,j)=>r.textContent=j.kind+' · '+j.day+' · '+j.state+(j.detail?' · '+j.detail:''));
 el('counts').textContent=(s.counts.ready||0)+' ready / '+(s.counts.questions||0)+' indexed questions'
  +' · Extraction '+(s.extraction||[]).map(x=>x.state+': '+x.n).join(', ')
  +' · Collector '+(s.collector||[]).map(x=>x.state+': '+x.n).join(', ');
 const events=await (await api('/v1/events?from='+day()+'&to='+add(day(),7))).json();
 show('events',events,(r,e)=>r.textContent=e.day+' · '+(e.start||'')+' · '+(e.subject||'Subject unconfirmed')+' · '+e.kind+' · '+(e.topic||'Topic unconfirmed'));
}
el('auth').onsubmit=safe(async()=>{token=el('token').value;await refresh();el('token').value='';});
el('plan').onclick=safe(async()=>{await api('/v1/plan/'+el('date').value,'POST');el('error').textContent='Queued for the next scheduled run.';await refresh();});
el('save').onclick=safe(async()=>{await api('/v1/focus/'+el('date').value,'POST',{subject:el('focus').value});el('error').textContent='Focus saved.';});
el('ask').onsubmit=safe(async()=>{el('answer').textContent='Working…';const r=await (await api('/v1/ask','POST',{question:el('question').value})).json();el('answer').textContent=typeof r==='string'?r:JSON.stringify(r,null,2);});
setInterval(()=>{if(token&&!el('desk').hidden)refresh().catch(e=>{el('state').textContent='Disconnected';el('error').textContent=e.message;});},60000);
</script></html>`;
