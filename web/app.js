const $=id=>document.getElementById(id);
const el=(tag,cls='',text='')=>{let n=document.createElement(tag);if(cls)n.className=cls;n.textContent=text;return n};
let state=null,online=true,worker=null,noticeTimer,markDay='';
function notice(t){let n=$('notice');n.textContent=t;n.hidden=!t;clearTimeout(noticeTimer);noticeTimer=setTimeout(()=>n.hidden=true,5000)}
async function req(path,data,raw=false){
  let opts=data===undefined?{}:{method:'POST',headers:{'Content-Type':raw?'application/pdf':'application/json'},body:raw?data:JSON.stringify(data)};
  let r=await fetch(path,opts);
  if(!r.ok){let err;try{err=(await r.json()).error}catch{}throw Error(err||'Hub unavailable')}
  if(path==='/api/status')online=!r.headers.has('X-Study-Cached');
  return r.json();
}
function item(parent,title,detail='',href=''){
 let n=el('div','item'),t=el(href?'a':'b','',title);if(href)t.href=href;
 n.append(t);if(detail)n.append(el('small','',detail));parent.append(n);return n;
}
function plainNote(s){return (s||'').replace(/\*\*|__|^#{1,6}\s*|^[*]\s+/gm,'').replace(/\s+/g,' ').trim()}
function empty(parent,text){parent.append(el('p','muted',text))}
function dateAdd(s,n){let d=new Date(s+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+n);return d.toISOString().slice(0,10)}
function openTool(tab='planning'){
 $('tools').showModal();selectTab(tab);
}
function selectTab(tab){
 for(let b of document.querySelectorAll('[data-tab]'))b.setAttribute('aria-selected',String(b.dataset.tab===tab));
 for(let p of document.querySelectorAll('[data-pane]'))p.hidden=p.dataset.pane!==tab;
 if(tab==='notes')loadNotes();
 if(tab==='typeset')loadDrafts();
}
async function loadNotes(){
 const box=$('notesDetail');box.replaceChildren();
 try{
  const rows=await req('/api/notes');
  if(!rows.length)empty(box,'No pages summarized yet.');
  for(const n of rows){
   let row=item(box,n.title+' · page '+n.start,plainNote(n.summary),'/note/'+n.doc+'#page='+n.start);
  }
 }catch(e){empty(box,'Full note history requires the Mac connection.')}
}
let draftRows=[];
function selectedDraft(){return draftRows.find(r=>r.revision===$('draftSelect').value)}
function showDraft(){
 const d=selectedDraft();$('reviewed').checked=false;
 $('draftPreview').hidden=!d;$('draftSpec').value=d?JSON.stringify(JSON.parse(d.spec),null,2):'';
 $('draftInfo').textContent=d?`Question ${d.number} · source page ${d.page} · ${d.state}`:'No drafts yet.';
 if(d)$('draftPreview').href='/typeset-preview/'+d.revision;
 for(let id of ['saveDraft','approveDraft','rejectDraft'])$(id).disabled=!d||!online;
}
async function loadDrafts(){
 if(!online){$('draftInfo').textContent='Connect to the Mac to review drafts.';return}
 try{
  const status=await req('/api/typeset/status');
  $('typesetStatus').textContent=Object.entries(status.counts).map(([k,v])=>k+': '+v).join(' · ')||'Queue empty';
  if(Object.keys(status.math||{}).length)$('typesetStatus').textContent+=' · Math reader: '+Object.entries(status.math).map(([k,v])=>k+' '+v).join(', ');
  if(Object.keys(status.vision||{}).length)$('typesetStatus').textContent+=' · Vision: '+Object.entries(status.vision).map(([k,v])=>k+' '+v).join(', ');
  if(Object.keys(status.traces||{}).length)$('typesetStatus').textContent+=' · Source figures: '+Object.entries(status.traces).map(([k,v])=>k+' '+v).join(', ');
  $('visionPreview').href='/vision-preview/'+dateAdd(state.now.slice(0,10),1);
  if(status.failures.length)$('typesetStatus').textContent+=' · '+status.failures[0].error;
  $('retryTypeset').disabled=!status.counts.failed;
  draftRows=await req('/api/typeset/list');$('draftSelect').replaceChildren();
  for(let d of draftRows){let o=el('option','',`Q${d.number} · p.${d.page} · ${d.state}`);o.value=d.revision;$('draftSelect').append(o)}
  $('applyDay').replaceChildren();
  for(let p of state?.packets||[])if(!p.submission){let o=el('option','',p.day);o.value=p.day;$('applyDay').append(o)}
  showDraft();
 }catch(e){notice(e.message)}
}
$('draftSelect').onchange=showDraft;
$('reloadTypeset').onclick=loadDrafts;
$('retryTypeset').onclick=async()=>{try{await req('/api/typeset/retry',{});await loadDrafts();notice('Failed reads queued.')}catch(e){notice(e.message)}};
$('saveDraft').onclick=async()=>{let d=selectedDraft();if(!d)return;try{
 let r=await req('/api/typeset/edit',{revision:d.revision,spec:JSON.parse($('draftSpec').value)});
 await loadDrafts();$('draftSelect').value=r.revision;showDraft();notice('New draft saved. Open its comparison PDF.');
 }catch(e){notice(e.message)}};
async function decide(decision){
 let d=selectedDraft();if(!d||!$('reviewed').checked)return notice('Compare the PDF and confirm first.');
 try{await req('/api/typeset/review',{revision:d.revision,decision,reviewed:true});await loadDrafts();notice('Review saved.')}catch(e){notice(e.message)}
}
$('approveDraft').onclick=()=>decide('approved');$('rejectDraft').onclick=()=>decide('rejected');
$('applyDrafts').onclick=async()=>{
 let day=$('applyDay').value;if(!day||!confirm('Rebuild this packet with approved drafts? Previous versions are retained.'))return;
 try{await req('/api/typeset/apply',{day});notice('Rebuilding packet. Check System for progress.');setTimeout(refresh,3000)}catch(e){notice(e.message)}
};
$('openTools').onclick=()=>openTool();
$('closeTools').onclick=()=>$('tools').close();
document.querySelectorAll('[data-tool]').forEach(b=>b.onclick=()=>openTool(b.dataset.tool));
document.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>selectTab(b.dataset.tab));
$('prevDays').onclick=()=>$('week').scrollBy({left:-450,behavior:'smooth'});
$('nextDays').onclick=()=>$('week').scrollBy({left:450,behavior:'smooth'});
function calendar(s){
 const today=s.now.slice(0,10),w=$('week'),pos=w.scrollLeft;
 w.replaceChildren();
 for(let i=0;i<21;i++){
  let day=dateAdd(today,i),d=new Date(day+'T12:00:00Z'),n=el('div','day'+(!i?' today':''));
  n.append(el('small','',!i?'TODAY':d.toLocaleDateString('en-GB',{weekday:'short',timeZone:'UTC'}).toUpperCase()),
    el('b','',d.toLocaleDateString('en-GB',{day:'numeric',month:'short',timeZone:'UTC'})));
  let events=s.events.filter(e=>e.day===day).sort((a,b)=>(a.start||'99').localeCompare(b.start||'99'));
  if(!events.length)n.append(el('small','','No entries'));
  for(let e of events){
    let b=el('button','event',[(e.start||''),e.subject||e.kind,e.topic||''].filter(Boolean).join(' · '));
    b.onclick=()=>editEvent(e);n.append(b);
  }
  w.append(n);
 }
 w.scrollLeft=pos;
}
function show(s){
 state=s;const today=s.now.slice(0,10);
 $('live').textContent=online?'Mac online':'Offline copy';$('live').className='status'+(online?'':' bad');
 $('date').textContent=new Date(today+'T12:00:00Z').toLocaleDateString('en-GB',{weekday:'long',day:'numeric',month:'long',timeZone:'UTC'})+' · IST';
 let p=s.packets.find(p=>p.day===today)||s.packets.find(p=>p.day>today);
 $('packetTitle').textContent=p?(p.day===today?'Today’s packet':'Next packet'):'No packet yet';
 $('packetBadge').textContent=p?p.day:'';
 $('packetMeta').textContent=p?`${p.count} questions · ${p.schedule?.total_minutes||p.schedule?.blocks?.reduce((a,b)=>a+b.minutes,0)||0} min estimated`:'Run the planner to check what is missing.';
 $('breakdown').replaceChildren();if(p)for(let [k,v] of Object.entries(p.subjects||{}))if(v)$('breakdown').append(el('span','',k+' '+v));
 for(let [id,route] of [['openPacket','packet'],['openAnswers','answers'],['openSources','sources']]){
   $(id).hidden=!p;if(p)$(id).href='/'+route+'/'+p.day;
 }
 $('openQuality').hidden=!p?.quality;if(p?.quality)$('openQuality').href='/quality/'+p.day;
 $('schedule').replaceChildren();
 if(p?.schedule){
   for(let b of p.schedule.blocks)$('schedule').append(el('div','',`${b.start}–${b.end} · ${b.subject} · ${b.count} Q · ${b.minutes}m`));
   if(!p.schedule.fits)$('schedule').append(el('div','attention',`Outside morning plan · ${p.schedule.overflow_minutes} min remaining`));
 }
 calendar(s);
 $('homework').replaceChildren();$('homeworkDetail').replaceChildren();
 for(let h of s.homework_summary||[]){
   item($('homework'),h.subject+' · '+h.chapter,h.items.slice(0,3).join(' · '));
   item($('homeworkDetail'),h.subject+' · '+h.chapter,h.items.join(' | ')+' · '+h.sent);
 }
 if(!$('homework').children.length)empty($('homework'),'No confirmed homework references.');
 $('backlog').textContent='Unfinished packets · '+s.backlog.length;
 $('tests').replaceChildren();for(let e of s.tests.slice(0,12))item($('tests'),e.day+' · '+(e.subject||'Test'),e.topic||'General test notice');
 $('noticeDetails').replaceChildren();for(let n of s.schedule_notices||[])item($('noticeDetails'),n.state,n.detail+' · '+n.sent.slice(0,10));
 $('noteSummaries').replaceChildren();
 for(let n of s.note_summaries||[]){
   item($('noteSummaries'),(n.subject||'Notes')+' · '+(n.chapter||n.title),plainNote(n.summary).slice(0,170)+'…');

 }
 if(!s.note_summaries?.length)empty($('noteSummaries'),'Waiting for the local notes worker.');
 $('jobs').replaceChildren();$('jobDetail').replaceChildren();
 if(s.cloud_ai)item($('jobDetail'),'Cloud work checking',s.cloud_ai.enabled
   ? 'Enabled · '+s.cloud_ai.usage+' / '+s.cloud_ai.limit+' calls today'+(s.cloud_ai.blocked?' · blocked until UTC midnight':'')
   : 'Local Ollama only. Enable Cloudflare from the Mac with cloud-setup.');
 for(let j of s.jobs){
   let n=el('div','job');n.append(el('b','',j.name),el('small','',j.state),el('span','dot '+j.state));$('jobs').append(n);
   item($('jobDetail'),j.name+' · '+j.state,j.detail+' · '+j.updated.slice(0,16));
 }
 $('index').textContent=(s.index||[]).map(x=>x.count+' '+x.kind+' '+x.state).join(' · ');
 $('focus').value=s.focus;
 $('reports').replaceChildren();for(let r of s.reports||[])item($('reports'),r.period,r.updated.slice(0,16),'/report/'+r.period);
 for(let id of ['uploadDay','confirmDay','markDay']){
   let old=$(id).value;$(id).replaceChildren();
   for(let packet of s.packets){let o=el('option','',packet.day);o.value=packet.day;$(id).append(o)}
   if([...$(id).options].some(o=>o.value===old))$(id).value=old;
 }
 document.querySelectorAll('[data-action],#focusForm button,#uploadForm button,#confirmForm button,#markForm button,#askForm button').forEach(b=>b.disabled=!online);
}
async function refresh(){
 try{let s=await req('/api/status');show(s);if(online)savePackets(s,false)}
 catch(e){online=false;$('live').textContent='Hub unavailable';$('live').className='status bad';notice(e.message)}
}
async function action(name){
 if(!online)return notice('Reconnect to the Mac for this action.');
 if(name==='rebuild'&&!confirm('Rebuild tomorrow’s packet? The previous version is kept.'))return;
 try{let r=await req('/api/action',{action:name});notice('Started '+r.started);setTimeout(refresh,2500)}catch(e){notice(e.message)}
}
document.querySelectorAll('[data-action]').forEach(b=>b.onclick=()=>action(b.dataset.action));
$('focusForm').onsubmit=async e=>{e.preventDefault();try{await req('/api/focus',{subject:$('focus').value});notice('Focus saved.')}catch(e){notice(e.message)}};
let agentPoll=null,agentActive=null;
function agentCard(r){
 const box=$('agentThread');box.replaceChildren();
 const card=el('article','agent-run');
 card.append(el('h3','',r.question));
 card.append(el('div','agent-answer',r.answer||({queued:'Waiting for the local assistant…',running:'Ollama is working…'}[r.state]||r.state)));
 if(r.trace&&r.trace.length){
   const d=el('details'),summary=el('summary','','Activity · '+r.trace.length+' steps');d.append(summary);
   for(const t of r.trace)d.append(el('div','',t.detail));card.append(d);
 }
 if(r.state==='approval'&&r.proposal){
   const p=r.proposal,area=el('div','agent-proposal');
   const description=p.kind==='focus'?'Tomorrow’s focus: '+p.subject:
     p.kind==='rebuild'?'Replace packet for '+p.day+' (previous version retained)':
     'Timetable: '+[p.event.day,p.event.kind,p.event.subject,p.event.topic,p.event.start,p.event.end].filter(Boolean).join(' · ');
   area.append(el('b','',description),el('div','',p.reason||'Review this change.'));
   const actions=el('div','agent-actions');
   for(const accept of [true,false]){
     const b=el('button',accept?'primary':'',accept?'Approve':'Decline');b.type='button';
     b.onclick=async()=>{b.disabled=true;try{await req('/api/agent/approve',{id:r.id,accept});pollAgent(r.id)}catch(e){notice(e.message);b.disabled=false}};
     actions.append(b);
   }
   area.append(actions);card.append(area);
 }
 box.append(card);
}
async function pollAgent(id){
 clearTimeout(agentPoll);agentActive=id;
 try{
   const r=await req('/api/agent/run/'+id);if(agentActive!==id)return;
   agentCard(r);
   if(['queued','running'].includes(r.state))agentPoll=setTimeout(()=>pollAgent(id),1800);
   else loadAgentRecent();
 }catch(e){notice(e.message);if(agentActive===id)agentPoll=setTimeout(()=>pollAgent(id),5000)}
}
async function loadAgentRecent(){
 try{
   const rows=await req('/api/agent/recent'),box=$('agentRecent');box.replaceChildren();
   if(!rows.length)empty(box,'No requests yet.');
   for(const r of rows){const b=el('button','',r.question+' · '+r.state);b.type='button';b.onclick=()=>pollAgent(r.id);box.append(b)}
 }catch{}
}
$('askForm').onsubmit=async e=>{
 e.preventDefault();const q=$('question').value.trim();if(!q)return;
 try{const r=await req('/api/agent/start',{question:q});$('question').value='';pollAgent(r.id)}catch(e){notice(e.message)}
};
document.querySelectorAll('#agentExamples button').forEach(b=>b.onclick=()=>{$('question').value=b.textContent;$('question').focus()});
loadAgentRecent();
$('uploadForm').onsubmit=async e=>{e.preventDefault();try{let r=await req('/api/upload?day='+$('uploadDay').value,$('file').files[0],true);notice('Saved to '+r.state+' · '+r.marked+'/'+r.total);refresh()}catch(e){notice(e.message)}};
$('confirmForm').onsubmit=async e=>{e.preventDefault();if(!confirm('Mark this packet complete?'))return;try{await req('/api/confirm',{day:$('confirmDay').value});notice('Marked complete.');refresh()}catch(e){notice(e.message)}};
$('loadMarks').onclick=async()=>{try{markDay=$('markDay').value;let qs=await req('/api/questions?day='+markDay);$('marks').replaceChildren();qs.forEach((q,i)=>{
 let n=el('div','markitem'),s=el('select');s.dataset.id=q.id;n.append(el('b','',q.subject+' Q'+(i+1)));
 for(let v of ['','right','wrong','skip']){let o=el('option','',v||'Unmarked');o.value=v;s.append(o)}s.value=q.result||'';n.append(s);$('marks').append(n);
 })}catch(e){notice(e.message)}};
$('markForm').onsubmit=async e=>{e.preventDefault();if(markDay!==$('markDay').value)return notice('Load the selected packet first.');let results={};$('marks').querySelectorAll('select').forEach(s=>{if(s.value)results[s.dataset.id]=s.value});try{await req('/api/results',{day:markDay,results});notice('Results saved.');refresh()}catch(e){notice(e.message)}};
function editEvent(e={}){
 $('eventId').value=e.id||'';$('eventDate').value=e.day||state?.now.slice(0,10)||'';
 $('eventKind').value=e.kind||'class';$('eventSubject').value=e.subject||'';$('eventTopic').value=e.topic||'';
 $('eventStart').value=e.start||'';$('eventEnd').value=e.end||'';$('eventDialog').showModal();
}
$('addEvent').onclick=()=>{$('tools').close();editEvent()};
$('cancelEvent').onclick=()=>$('eventDialog').close();
$('eventForm').onsubmit=async e=>{e.preventDefault();try{await req('/api/event',{id:$('eventId').value||null,day:$('eventDate').value,kind:$('eventKind').value,subject:$('eventSubject').value,topic:$('eventTopic').value,start:$('eventStart').value,end:$('eventEnd').value});$('eventDialog').close();notice('Timetable saved.');refresh()}catch(e){notice(e.message)}};
$('runDoctor').onclick=async()=>{
 const box=$('doctorResults');box.replaceChildren();empty(box,'Checking this Mac…');
 try{let r=await req('/api/doctor');box.replaceChildren();
 for(let c of r.checks)item(box,c.name+' · '+c.state,c.detail);
 }catch(e){box.replaceChildren();empty(box,e.message)}
};
$('materialSearch').onsubmit=async e=>{e.preventDefault();try{
 let rows=await req('/api/materials?q='+encodeURIComponent($('materialQuery').value));$('materials').replaceChildren();
 for(let r of rows)item($('materials'),r.title,[r.subject,r.kind,r.chapter,r.state].filter(Boolean).join(' · '));
 if(!rows.length)empty($('materials'),'No matching materials.');
 }catch(e){notice(e.message)}};
function savePackets(s,manual){
 if(!worker){if(manual)notice('Offline storage needs the HTTPS dashboard.');return}
 let today=s.now.slice(0,10),packets=s.packets.filter(p=>p.day>=today&&p.day<=dateAdd(today,1)).map(p=>({day:p.day,version:p.version}));
 worker.postMessage({type:'SAVE_PACKETS',packets,manual});if(manual)notice('Saving available packets on this device…');
}
$('saveOffline').onclick=async()=>{if(!state||!online)return notice('Connect to the Mac first.');
 try{if(navigator.storage?.persist)await navigator.storage.persist();savePackets(state,true)}catch(e){notice(e.message)}};
if('serviceWorker' in navigator&&location.protocol==='https:'){
 navigator.serviceWorker.register('/sw.js').then(()=>navigator.serviceWorker.ready).then(reg=>{worker=reg.active;if(state&&online)savePackets(state,false)}).catch(()=>{});
 navigator.serviceWorker.addEventListener('message',e=>{if(e.data?.type==='OFFLINE_SAVED'&&e.data.manual)notice(e.data.failed?.length?'Some files could not be saved.':'Available packets saved offline.')});
}
refresh();setInterval(refresh,60000);

$('loadChecks').onclick=async()=>{
 const day=$('uploadDay').value, box=$('checkItems');
 box.replaceChildren();
 if(!day)return notice('Select a packet first.');
 try{
  const data=await req('/api/work-checks?day='+encodeURIComponent(day));
  if(!data.items.length){box.append(el('p','muted',data.message||'No marked regions found.'));return}
  for(const item of data.items){
   const d=item.detail||{}, card=el('div','review-item');
   card.append(el('strong','',item.subject+' · Q'+item.number+' · '+item.state.replaceAll('_',' ')));
   if(d.evidence)card.append(el('p','muted',d.evidence));
   if(d.reason)card.append(el('p','',d.reason));
   if(d.selected)card.append(el('p','', 'Read: '+d.selected+' · Suggested answer: '+(d.predicted||'uncertain')+(d.predicted&&!d.uncertain?' · Suggested '+(d.selected===d.predicted?'right':'wrong'):' · Needs review')));
   if(d.error)card.append(el('p','muted',d.error));
   if(item.result)card.append(el('p','muted','Recorded: '+item.result));
   const controls=el('div','panelactions');
   for(const result of ['right','wrong','skip']){
    const b=el('button','quiet','Confirm '+result);
    b.onclick=async()=>{try{await req('/api/results',{day,results:{[item.id]:result}});notice('Result saved.');$('loadChecks').click();refresh()}catch(e){notice(e.message)}};
    controls.append(b);
   }
   card.append(controls);
   const labels=el('div','panelactions'), selects=[];
   for(const [label,value] of [['Your option',d.selected],['Verified answer',d.uncertain?'':d.predicted]]){
    const wrap=el('label','',label), sel=el('select','');
    for(const v of ['', 'A','B','C','D']){const o=el('option','',v||'Choose');o.value=v;sel.append(o)}
    sel.value=value||'';wrap.append(sel);labels.append(wrap);selects.push(sel);
   }
   const save=el('button','quiet','Save verified options');
   save.onclick=async()=>{try{await req('/api/work-label',{day,question:item.id,selected:selects[0].value,answer:selects[1].value});notice('Verified options saved for future reviews.');$('loadChecks').click()}catch(e){notice(e.message)}};
   labels.append(save);card.append(labels);box.append(card);
  }
 }catch(e){notice(e.message)}
};
