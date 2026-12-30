const $=id=>document.getElementById(id);
let key=null,data=null,baseData=null,auth=null,objectUrl=null,editId=null,cloud=null;
const enc=new TextEncoder(), dec=new TextDecoder();
const b64=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
async function get(url){const r=await fetch(url,{cache:'no-cache'});if(!r.ok)throw Error('Could not load the latest snapshot.');return r}
async function decrypt(path,k){const bytes=new Uint8Array(await (await get(path)).arrayBuffer());
 return crypto.subtle.decrypt({name:'AES-GCM',iv:bytes.slice(0,12)},k,bytes.slice(12))}
async function derive(pass){
 const cfg=await (await get('/vault/config.json')).json();
 const base=await crypto.subtle.importKey('raw',enc.encode(pass),'PBKDF2',false,['deriveKey']);
 return crypto.subtle.deriveKey({name:'PBKDF2',salt:b64(cfg.salt),iterations:310000,hash:'SHA-256'},
   base,{name:'AES-GCM',length:256},false,['encrypt','decrypt']);
}
function db(){return new Promise((resolve,reject)=>{const r=indexedDB.open('study-hub-vault',1);
 r.onupgradeneeded=()=>r.result.createObjectStore('keys');r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error)})}
async function keyStore(value){const d=await db();return new Promise((resolve,reject)=>{
 const tx=d.transaction('keys',value===undefined?'readonly':'readwrite'),s=tx.objectStore('keys');
 const r=value===undefined?s.get('key'):value===null?s.delete('key'):s.put(value,'key');
 tx.oncomplete=()=>{d.close();resolve(r.result)};tx.onerror=()=>reject(tx.error);
})}
function node(tag,cls,text){const n=document.createElement(tag);if(cls)n.className=cls;if(text)n.textContent=text;return n}
function entry(box,title,sub){const n=node('div','entry',title);if(sub)n.append(node('small','',sub));box.append(n)}
function today(){return new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date())}
function dateISO(d){return new Date(d+'T12:00:00Z')}
function add(d,n){const t=dateISO(d);t.setUTCDate(t.getUTCDate()+n);return t.toISOString().slice(0,10)}
function label(d){return dateISO(d).toLocaleDateString('en-GB',{weekday:'short',day:'numeric',month:'short',timeZone:'UTC'})}
function currentDay(){const parts=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date());
 const p=Object.fromEntries(parts.map(x=>[x.type,x.value]));return p.year+'-'+p.month+'-'+p.day}
function packet(){
 const p=data.packets.find(p=>p.day===$('packetSelect').value);
 $('openPacket').disabled=!p;$('packetTitle').textContent=p?label(p.day)+' packet':'No packet in snapshot';
 $('packetInfo').textContent=p?p.count+' questions · '+p.day:'Check the latest publication time below.';
 $('counts').replaceChildren();if(p)for(const [s,n] of Object.entries(p.subjects))$('counts').append(node('span','',s+' '+n));
 $('warning').textContent=p?(p.warnings||[]).join(' · '):'';
}
function render(){
 const day=currentDay();$('heading').textContent=label(day);
 $('updated').textContent='Published '+new Date(data.generated).toLocaleString('en-IN',{timeZone:'Asia/Kolkata',dateStyle:'medium',timeStyle:'short'})+' IST';
 $('packetSelect').replaceChildren();
 for(const p of data.packets){const o=node('option','',p.day);o.value=p.day;$('packetSelect').append(o)}
 if(data.packets.some(p=>p.day===day))$('packetSelect').value=day;else $('packetSelect').selectedIndex=-1;
 packet();
 const selected=$('workDay').value;$('workDay').replaceChildren();
 for(const p of data.packets){const o=node('option','',p.day);o.value=p.day;$('workDay').append(o)}
 if(data.packets.some(p=>p.day===selected))$('workDay').value=selected;
 $('tests').replaceChildren();
 const tests=data.tests.filter(t=>t.day>=day).slice(0,12);
 if(!tests.length)entry($('tests'),'No upcoming test recorded.');
 for(const t of tests)entry($('tests'),(t.subject||'Test')+' · '+label(t.day),t.topic);
 const dt=dateISO(day),monday=add(day,-((dt.getUTCDay()+6)%7));$('week').replaceChildren();
 for(let i=0;i<7;i++){const d=add(monday,i),box=node('div','day'+(d===day?' today':''));
 box.append(node('strong','',label(d)));
 for(const e of data.events.filter(e=>e.day===d)){
 const b=node('button','event',[e.start,e.subject||e.kind,e.topic].filter(Boolean).join(' · '));
 b.type='button';b.onclick=()=>editEvent(e);box.append(b)}
 $('week').append(box)}
 $('homework').replaceChildren();for(const h of data.homework)entry($('homework'),h.subject+' · '+h.chapter,(h.items||[]).join(' / '));
 if(!data.homework.length)entry($('homework'),'No homework references recorded.');
}
async function unlock(k,token){
 const bytes=await decrypt('/vault/status.bin',k);data=JSON.parse(dec.decode(bytes));baseData=structuredClone(data);key=k;auth=token;
 render();$('unlock').hidden=true;$('desk').hidden=false;$('lock').hidden=false;$('key').value='';
 try{
  cloud=JSON.parse(dec.decode(await decrypt('/vault/cloud.bin',k)));
  await refreshDesk();
 }catch{cloud=null;await syncCloud()}
}
$('unlockForm').onsubmit=async e=>{e.preventDefault();$('error').textContent='Unlocking…';
 try{const pass=$('key').value,k=await derive(pass);
 const hash=await crypto.subtle.digest('SHA-256',enc.encode(pass+'|study-hub-api-v1'));
 const token=Array.from(new Uint8Array(hash),b=>b.toString(16).padStart(2,'0')).join('');
 await unlock(k,token);if($('remember').checked)try{await keyStore({key:k,token})}catch{};$('error').textContent=''}
 catch{$('error').textContent='That key did not unlock the snapshot. Check it and try again.'}};
$('lock').onclick=async()=>{try{await keyStore(null)}catch{};key=null;data=null;baseData=null;auth=null;cloud=null;closeViewer();
 $('desk').hidden=true;$('lock').hidden=true;$('unlock').hidden=false;$('result').textContent=''};
$('packetSelect').onchange=packet;
function closeViewer(){$('viewer').hidden=true;$('pdf').removeAttribute('src');$('download').removeAttribute('href');
 if(objectUrl)URL.revokeObjectURL(objectUrl);objectUrl=null}
$('closeViewer').onclick=closeViewer;
$('openPacket').onclick=async()=>{const day=$('packetSelect').value;if(!key||!/^\d{4}-\d\d-\d\d$/.test(day))return;
 $('openPacket').disabled=true;
 try{const pdf=cloud?await (await cloudApi('/v1/pdf/'+day)).arrayBuffer():await decrypt('/vault/'+day+'.bin',key);closeViewer();objectUrl=URL.createObjectURL(new Blob([pdf],{type:'application/pdf'}));
 $('pdf').src=objectUrl;$('download').href=objectUrl;$('download').download='JEE-'+day+'.pdf';
 $('viewerTitle').textContent=label(day)+' packet';$('viewer').hidden=false}
 catch{$('warning').textContent='Packet could not be opened. Refresh the page and try again.'}
 finally{$('openPacket').disabled=false}};
$('lookup').onsubmit=e=>{e.preventDefault();if(!data)return;const q=$('query').value.toLowerCase(),day=currentDay();let out=[];
 if(/test|exam/.test(q))out=data.tests.filter(t=>t.day>=day).slice(0,8).map(t=>t.day+' · '+t.subject+' · '+(t.topic||''));
 else if(/homework|\bhw\b|assignment|backlog/.test(q))out=data.homework.map(h=>h.subject+' · '+h.chapter+'\n'+h.items.join(', '));
 else if(/packet|pdf/.test(q))out=data.packets.map(p=>p.day+' · '+p.count+' questions');
 else if(/class|timetable|schedule/.test(q))out=data.events.filter(t=>t.day>=day&&t.day<=add(day,7)).map(t=>t.day+' · '+(t.subject||t.kind)+' '+(t.start||'')+' '+(t.topic||''));
 else out=['Search for homework, tests, packets or the timetable.'];
 $('result').textContent=out.join('\n\n')||'No matching records in this snapshot.'};
(async()=>{try{const saved=await keyStore();if(saved?.key&&saved?.token)await unlock(saved.key,saved.token)}catch{}})();

const cache=new Map();
let busy=false,edit=null;
async function api(path='',body){
 const r=await fetch('/api/desk'+path,{method:body?'POST':'GET',cache:'no-store',
  headers:{Authorization:'Bearer '+auth,...(body?{'Content-Type':'application/json'}:{})},
  ...(body?{body:JSON.stringify(body)}:{})});
 if(!r.ok)throw Error('Private storage unavailable ('+r.status+').');return r.json();
}
function to64(bytes){let s='';for(const b of bytes)s+=String.fromCharCode(b);return btoa(s)}
async function saveRecord(kind,payload,id=crypto.randomUUID().replaceAll('-','')){
 const iv=crypto.getRandomValues(new Uint8Array(12));
 const cipher=new Uint8Array(await crypto.subtle.encrypt({name:'AES-GCM',iv},key,enc.encode(JSON.stringify({...payload,created:new Date().toISOString()}))));
 const bytes=new Uint8Array(iv.length+cipher.length);bytes.set(iv);bytes.set(cipher,iv.length);
 await api('',{kind,id,body:to64(bytes)});await syncCloud();return id;
}
async function readRecord(kind,id){
 const r=await api('?kind='+kind+'&id='+id),bytes=b64(r.body);
 const plain=await crypto.subtle.decrypt({name:'AES-GCM',iv:bytes.slice(0,12)},key,bytes.slice(12));
 return JSON.parse(dec.decode(plain));
}
async function syncCloud(){
 if(cloud)return refreshDesk();
 if(!key||!auth||busy)return;busy=true;
 try{
  let cursor='',records=[];
  do{const r=await api(cursor?'?cursor='+encodeURIComponent(cursor):'');records.push(...r.records);cursor=r.hasMore?r.cursor:''}while(cursor);
  const missing=records.filter(r=>cache.get(r.path)?.stamp!==r.uploadedAt);
  for(let i=0;i<missing.length;i+=8)await Promise.all(missing.slice(i,i+8).map(async r=>{
   const [,kind,file]=r.path.split('/'),id=file.replace('.bin','');
   cache.set(r.path,{kind,id,stamp:r.uploadedAt,value:await readRecord(kind,id)});
  }));
  data=structuredClone(baseData);
  const changes=[...cache.values()].filter(r=>r.kind==='change').sort((a,b)=>a.value.created.localeCompare(b.value.created));
  for(const r of changes){const v=r.value;
   const ack=cache.get('desk/result/'+r.id+'.bin')?.value;
   if(ack?.state==='error')continue;
   if(ack?.state==='applied'&&baseData.generated&&Date.parse(baseData.generated)>=Date.parse(ack.created))continue;
   if(v.type==='event'&&v.event){const e=v.event;data.events=data.events.filter(x=>x.id!==e.id);data.events.push(e)}
   if(v.type==='focus')data.focus=v.subject;
  }
  render();if(data.focus)$('focus').value=data.focus;
  $('syncStatus').textContent='Private storage connected. Changes appear here immediately and sync to the Mac when available.';
  const box=$('requests');box.replaceChildren();
  for(const r of [...cache.values()].filter(r=>r.kind==='ask').sort((a,b)=>b.value.created.localeCompare(a.value.created)).slice(0,8)){
   const result=cache.get('desk/result/'+r.id+'.bin')?.value;
   const card=node('div','entry',r.value.question);
   card.append(node('small','',result?result.state:'Waiting for the Mac’s Ollama agent'));
   if(result?.answer)card.append(node('div','answer',result.answer));
   if(result?.state==='approval'&&result.proposal&&
      ![...cache.values()].some(c=>c.kind==='change'&&c.value.type==='approve'&&c.value.requestId===r.id)){
    card.append(node('div','answer',JSON.stringify(result.proposal,null,2)));
    for(const accept of [true,false]){const b=node('button','',accept?'Approve':'Decline');
     b.onclick=async()=>{b.disabled=true;try{await saveRecord('change',{type:'approve',requestId:r.id,accept});b.textContent='Decision saved'}catch(e){$('syncStatus').textContent=e.message;b.disabled=false}};card.append(b)}
   }
   box.append(card);
  }
 }catch(e){$('syncStatus').textContent=e.message+' Changes may not have synced.'}
 finally{busy=false}
}
function editEvent(e){
 edit=e.id||null;$('eventDay').value=e.day;$('eventKind').value=e.kind;$('eventSubject').value=e.subject||'';
 $('eventTopic').value=e.topic||'';$('eventStart').value=e.start||'';$('eventEnd').value=e.end||'';
 $('eventForm').closest('details').open=true;$('eventForm').scrollIntoView({behavior:'smooth',block:'center'});
}
function clearEdit(){edit=null;$('eventForm').reset()}
$('cancelEdit').onclick=clearEdit;
$('focusForm').onsubmit=async e=>{e.preventDefault();try{
 await saveRecord('change',{type:'focus',day:add(currentDay(),1),subject:$('focus').value});
 $('syncStatus').textContent='Focus saved online. The Mac will apply it when available.';
}catch(err){$('syncStatus').textContent=err.message}};
$('eventForm').onsubmit=async e=>{e.preventDefault();
 const start=$('eventStart').value,end=$('eventEnd').value;
 if(start&&end&&start>=end){$('syncStatus').textContent='End time must follow start time.';return}
 const event={id:edit||'web:'+crypto.randomUUID().replaceAll('-',''),day:$('eventDay').value,
  kind:$('eventKind').value,subject:$('eventSubject').value||null,topic:$('eventTopic').value,start:start||null,end:end||null};
 try{await saveRecord('change',{type:'event',event});clearEdit();$('syncStatus').textContent='Timetable saved online.'}
 catch(err){$('syncStatus').textContent=err.message}
};
const findLookup=$('lookup').onsubmit;
$('lookup').onsubmit=async e=>{
 if(e.submitter?.value!=='ask')return findLookup(e);
 e.preventDefault();const question=$('query').value.trim();if(!question)return;
 try{await saveRecord('ask',{question});$('query').value='';$('result').textContent='Request saved. Ollama will respond when the Mac is awake.'}
 catch(err){$('result').textContent=err.message}
};
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&key&&auth)syncCloud()});
setInterval(async()=>{
 if(!key||!auth||busy)return;
 const pending=[...cache.values()].filter(r=>r.kind==='ask'&&
   !['done','error','approval'].includes(cache.get('desk/result/'+r.id+'.bin')?.value.state));
 for(const r of pending.slice(0,8)){
   try{const result=await readRecord('result',r.id);
     cache.set('desk/result/'+r.id+'.bin',{kind:'result',id:r.id,stamp:'poll',value:result});
     if(['done','error','approval'].includes(result.state))await syncCloud();
   }catch{}
 }
},30000);

$('workUpload').onsubmit=async e=>{
 e.preventDefault();const file=$('workFile').files[0],day=$('workDay').value,status=$('workStatus');
 if(!key||!file||!day)return;
 if(file.size>100*1024*1024){status.textContent='Maximum PDF size is 100 MB.';return}
 const ids=[];
 try{
  for(let offset=0;offset<file.size;offset+=1024*1024){
   status.textContent='Uploading '+Math.min(100,Math.round(offset/file.size*100))+'%';
   const plain=await file.slice(offset,offset+1024*1024).arrayBuffer(),iv=crypto.getRandomValues(new Uint8Array(12));
   const cipher=new Uint8Array(await crypto.subtle.encrypt({name:'AES-GCM',iv},key,plain));
   const bytes=new Uint8Array(12+cipher.length);bytes.set(iv);bytes.set(cipher,12);
   const id=crypto.randomUUID().replaceAll('-','');
   const r=await fetch('/api/chunk?id='+id,{method:'POST',headers:{Authorization:'Bearer '+auth,'Content-Type':'application/octet-stream'},body:bytes});
   if(!r.ok)throw Error('Upload failed ('+r.status+').');ids.push(id);
  }
  await saveRecord('change',{type:'upload',day,chunks:ids,size:file.size});
  status.textContent='Uploaded privately. Waiting for the Mac to review.';$('workFile').value='';
 }catch(err){status.textContent=err.message}
};
$('showWork').onclick=async()=>{
 const day=$('workDay').value,box=$('workResults');box.replaceChildren();
 try{
  const hash=await crypto.subtle.digest('SHA-256',enc.encode('work-review:'+day));
  const id=Array.from(new Uint8Array(hash),b=>b.toString(16).padStart(2,'0')).join('').slice(0,32);
  const review=await readRecord('result',id);
  if(!review.items?.length){box.textContent=review.message||'No review yet.';return}
  box.append(node('p','muted','Model answers and reasoning can be wrong. Save verified options to improve future reviews.'));
  for(const i of review.items){
   const d=i.detail||{},card=node('div','entry',i.subject+' · Q'+i.number+' · '+i.state.replaceAll('_',' '));
   card.append(node('small','',[d.selected?'Read '+d.selected:'',d.predicted?'Suggested '+d.predicted:'',d.reason||d.evidence||''].filter(Boolean).join(' · ')));
   const picks=[];
   for(const [label,value] of [['Your option',d.selected],['Verified answer',d.uncertain?'':d.predicted]]){
    const wrap=node('label','',label),sel=node('select');
    for(const v of ['', 'A','B','C','D']){const opt=node('option','',v||'Choose');opt.value=v;sel.append(opt)}
    sel.value=value||'';wrap.append(sel);card.append(wrap);picks.push(sel);
   }
   const button=node('button','','Save verified options');
   button.onclick=async()=>{if(!picks[0].value||!picks[1].value)return;
    try{await saveRecord('change',{type:'work-label',day,question:i.id,selected:picks[0].value,answer:picks[1].value});button.textContent='Saved for sync'}
    catch(e){button.textContent=e.message}};
   card.append(button);box.append(card);
  }
 }catch{box.textContent='No review published yet. The Mac may still be syncing.'}
};

// Cloud mode uses a limited credential from the encrypted vault. No Mac relay.
async function cloudApi(path,body){
 if(!cloud)throw Error('Cloud connection unavailable');
 const r=await fetch(cloud.url+path,{method:body?'POST':'GET',cache:'no-store',
  headers:{Authorization:'Bearer '+cloud.token,...(body?{'Content-Type':'application/json'}:{})},
  ...(body?{body:JSON.stringify(body)}:{})});
 if(!r.ok){let msg='Cloud request failed ('+r.status+')';try{msg=(await r.json()).error||msg}catch{};throw Error(msg)}
 return r;
}
async function refreshDesk(){
 if(!cloud||!key)return;
 const next=await (await cloudApi('/v1/desk')).json();
 data=next;baseData=structuredClone(next);render();
 $('focus').value=data.focus;
 $('syncStatus').textContent='Connected directly to the cloud planner.';
 document.querySelector('.badge').textContent='Cloud connected';
 document.querySelector('.foot').textContent='The cloud planner runs on a schedule. Packet availability depends on verified source material.';
 document.querySelector('#workUpload').hidden=false;
 $('showWork').hidden=false;
 document.querySelector('#workUpload').previousElementSibling.textContent='Upload an annotated packet for cloud review. Maximum 25 MB.';
 document.querySelector('#lookup button[value="ask"]').textContent='Ask cloud';
 try{await cloudApi('/v1/archive/status');$('archiveCard').hidden=false}
 catch{$('archiveCard').hidden=true}
}
const oldFocus=$('focusForm').onsubmit,oldEvent=$('eventForm').onsubmit,oldLookup=$('lookup').onsubmit;
$('focusForm').onsubmit=async e=>{
 if(!cloud)return oldFocus(e);e.preventDefault();
 try{await cloudApi('/v1/focus/'+add(currentDay(),1),{subject:$('focus').value});
 $('syncStatus').textContent='Tomorrow’s focus saved in the cloud.'}
 catch(err){$('syncStatus').textContent=err.message}
};
$('eventForm').onsubmit=async e=>{
 if(!cloud)return oldEvent(e);e.preventDefault();
 const start=$('eventStart').value,end=$('eventEnd').value;
 if(start&&end&&start>=end){$('syncStatus').textContent='End time must follow start time.';return}
 const event={id:edit||'web:'+crypto.randomUUID().replaceAll('-',''),day:$('eventDay').value,
  kind:$('eventKind').value,subject:$('eventSubject').value||'',topic:$('eventTopic').value,start:start||null,end:end||null};
 try{await cloudApi('/v1/events',[event]);clearEdit();await refreshDesk();$('syncStatus').textContent='Timetable saved in the cloud.'}
 catch(err){$('syncStatus').textContent=err.message}
};
$('lookup').onsubmit=async e=>{
 if(!cloud||e.submitter?.value!=='ask')return oldLookup(e);
 e.preventDefault();const question=$('query').value.trim();if(!question)return;
 $('result').textContent='Checking the cloud planner…';
 try{const r=await (await cloudApi('/v1/ask',{question})).json();
 $('result').textContent=typeof r==='string'?r:(r.response||r.choices?.[0]?.message?.content||JSON.stringify(r));}
 catch(err){$('result').textContent=err.message}
};
setInterval(()=>{if(cloud&&key&&!document.hidden)refreshDesk().catch(e=>{$('syncStatus').textContent=e.message})},120000);

const legacyUpload=$('workUpload').onsubmit,legacyShow=$('showWork').onclick;
$('workUpload').onsubmit=async e=>{
 if(!cloud)return legacyUpload(e);e.preventDefault();
 const file=$('workFile').files[0],day=$('workDay').value,status=$('workStatus');
 if(!file||!day)return;
 if(file.size>25000000){status.textContent='Maximum cloud PDF size is 25 MB.';return}
 try{
  status.textContent='Preparing upload…';
  const raw=await file.arrayBuffer(),hash=new Uint8Array(await crypto.subtle.digest('SHA-256',raw));
  const digest=Array.from(hash,b=>b.toString(16).padStart(2,'0')).join('');
  const sub=await (await cloudApi('/v1/submission',{day,digest,size:file.size})).json();
  if(sub.state==='uploading'){
   for(let i=0;i*700000<file.size;i++){
    status.textContent='Uploading '+Math.round(i*700000/file.size*100)+'%';
    const r=await fetch(cloud.url+'/v1/submission/'+sub.id+'/'+i,{method:'PUT',
     headers:{Authorization:'Bearer '+cloud.token,'Content-Type':'application/octet-stream'},
     body:file.slice(i*700000,(i+1)*700000)});
    if(!r.ok)throw Error('Upload failed ('+r.status+').');
   }
   await cloudApi('/v1/submission/'+sub.id+'/finish',{});
  }
  status.textContent='Uploaded. The hosted reviewer will process it on its next run.';
  $('workFile').value='';
 }catch(err){status.textContent=err.message}
};
$('showWork').onclick=async()=>{
 if(!cloud)return legacyShow();
 const box=$('workResults');box.replaceChildren();
 try{
  const r=await (await cloudApi('/v1/review/status/'+$('workDay').value)).json();
  if(!r.submissions.length){box.textContent='No uploaded work for this packet.';return}
  box.append(node('p','muted',r.submissions[0].state+' · '+(r.submissions[0].detail||'Cloud review queued')));
  for(const i of r.items)if(i.verdict!=='blank'){
   const card=node('div','entry','Q'+i.number+' · '+i.verdict);
   card.append(node('small','',i.evidence));box.append(card);
  }
 }catch(err){box.textContent=err.message}
};

$('requestPacket').onclick=async()=>{
 const out=$('cloudAction');if(!cloud){out.textContent='Cloud planner unavailable.';return}
 try{await cloudApi('/v1/plan/'+add(currentDay(),1),{});out.textContent='Tomorrow’s packet is queued. Missing source material can delay publication.'}
 catch(e){out.textContent=e.message}
};
$('makeReport').onclick=async()=>{
 const out=$('cloudAction');if(!cloud){out.textContent='Cloud reports unavailable.';return}
 try{const r=await (await cloudApi('/v1/report/'+currentDay(),{})).json();
 out.textContent='Daily report · '+r.period+'\nCorrect '+r.counts.correct+' · Incorrect '+r.counts.incorrect+' · Uncertain '+r.counts.uncertain+'\n'+r.note;}
 catch(e){out.textContent=e.message}
};

let archiveCursor=null;
async function archiveSearch(more=false){
 const box=$('archiveResults'),q=$('archiveQuery').value.trim();
 if(!more){box.replaceChildren();archiveCursor=null}
 try{
  const params=new URLSearchParams({q,...(more&&archiveCursor?{cursor:archiveCursor}:{})});
  const r=await (await cloudApi('/v1/archive/catalog?'+params)).json();
  for(const f of r.files){
   const row=node('div','entry',f.names[0]);
   row.append(node('small','',Math.ceil(f.size/1024)+' KB · '+f.names.length+' source name(s)'));
   const b=node('button','','Download');b.onclick=async()=>{
    b.disabled=true;
    try{const blob=await (await cloudApi('/v1/archive/'+f.sha256)).blob();
     const url=URL.createObjectURL(blob),a=document.createElement('a');
     a.href=url;a.download=f.names[0].split('/').pop();a.click();setTimeout(()=>URL.revokeObjectURL(url),60000);
    }catch(e){b.textContent=e.message}finally{b.disabled=false}
   };row.append(b);box.append(row);
  }
  if(!r.files.length&&!more)box.textContent='No matching files.';
  archiveCursor=r.cursor;$('archiveMore').hidden=!archiveCursor;
 }catch(e){box.textContent=e.message}
}
$('archiveSearch').onsubmit=e=>{e.preventDefault();archiveSearch()};
$('archiveMore').onclick=()=>archiveSearch(true);
