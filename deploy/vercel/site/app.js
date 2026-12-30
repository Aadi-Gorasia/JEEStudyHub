const $=id=>document.getElementById(id);
let key=null,data=null,objectUrl=null;
const enc=new TextEncoder(), dec=new TextDecoder();
const b64=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
async function get(url){const r=await fetch(url,{cache:'no-cache'});if(!r.ok)throw Error('Could not load the latest snapshot.');return r}
async function decrypt(path,k){const bytes=new Uint8Array(await (await get(path)).arrayBuffer());
 return crypto.subtle.decrypt({name:'AES-GCM',iv:bytes.slice(0,12)},k,bytes.slice(12))}
async function derive(pass){
 const cfg=await (await get('/vault/config.json')).json();
 const base=await crypto.subtle.importKey('raw',enc.encode(pass),'PBKDF2',false,['deriveKey']);
 return crypto.subtle.deriveKey({name:'PBKDF2',salt:b64(cfg.salt),iterations:310000,hash:'SHA-256'},
   base,{name:'AES-GCM',length:256},false,['decrypt']);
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
 packet();$('tests').replaceChildren();
 const tests=data.tests.filter(t=>t.day>=day).slice(0,12);
 if(!tests.length)entry($('tests'),'No upcoming test recorded.');
 for(const t of tests)entry($('tests'),(t.subject||'Test')+' · '+label(t.day),t.topic);
 const dt=dateISO(day),monday=add(day,-((dt.getUTCDay()+6)%7));$('week').replaceChildren();
 for(let i=0;i<7;i++){const d=add(monday,i),box=node('div','day'+(d===day?' today':''));
 box.append(node('strong','',label(d)));
 for(const e of data.events.filter(e=>e.day===d))box.append(node('div','event',[e.start,e.subject||e.kind,e.topic].filter(Boolean).join(' · ')));
 $('week').append(box)}
 $('homework').replaceChildren();for(const h of data.homework)entry($('homework'),h.subject+' · '+h.chapter,(h.items||[]).join(' / '));
 if(!data.homework.length)entry($('homework'),'No homework references recorded.');
}
async function unlock(k){
 const bytes=await decrypt('/vault/status.bin',k);data=JSON.parse(dec.decode(bytes));key=k;
 render();$('unlock').hidden=true;$('desk').hidden=false;$('lock').hidden=false;$('key').value='';
}
$('unlockForm').onsubmit=async e=>{e.preventDefault();$('error').textContent='Unlocking…';
 try{const k=await derive($('key').value);await unlock(k);if($('remember').checked)try{await keyStore(k)}catch{};$('error').textContent=''}
 catch{$('error').textContent='That key did not unlock the snapshot. Check it and try again.'}};
$('lock').onclick=async()=>{try{await keyStore(null)}catch{};key=null;data=null;closeViewer();
 $('desk').hidden=true;$('lock').hidden=true;$('unlock').hidden=false;$('result').textContent=''};
$('packetSelect').onchange=packet;
function closeViewer(){$('viewer').hidden=true;$('pdf').removeAttribute('src');$('download').removeAttribute('href');
 if(objectUrl)URL.revokeObjectURL(objectUrl);objectUrl=null}
$('closeViewer').onclick=closeViewer;
$('openPacket').onclick=async()=>{const day=$('packetSelect').value;if(!key||!/^\d{4}-\d\d-\d\d$/.test(day))return;
 $('openPacket').disabled=true;
 try{const pdf=await decrypt('/vault/'+day+'.bin',key);closeViewer();objectUrl=URL.createObjectURL(new Blob([pdf],{type:'application/pdf'}));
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
(async()=>{try{const k=await keyStore();if(k)await unlock(k)}catch{}})();
