const S=['Physics','Chemistry','Mathematics'];
const K=['module','dpp','practice','book','timetable','other'];
const sql=(env,s,...a)=>env.DB.prepare(s).bind(...a);
const j=(v,status=200)=>Response.json(v,{status,headers:{'Cache-Control':'no-store'}});
const stamp=()=>new Date().toISOString();
const valid=(s,n)=>typeof s==='string'&&s.length>0&&s.length<=n;
async function read(req,max){
 const len=Number(req.headers.get('Content-Length')||0);if(len>max)throw Error('Request too large');
 const reader=req.body?.getReader();if(!reader)throw Error('Missing body');
 let n=0;const chunks=[];
 for(;;){const r=await reader.read();if(r.done)break;n+=r.value.length;if(n>max){await reader.cancel();throw Error('Request too large');}chunks.push(r.value);}
 const b=new Uint8Array(n);let p=0;for(const c of chunks){b.set(c,p);p+=c.length;}
 return JSON.parse(new TextDecoder().decode(b));
}
export async function collectorAPI(req,env,path){
 const method=req.method;
 if(path==='/v1/collect/state'&&method==='GET'){
  const [c,d]=await Promise.all([
   sql(env,'SELECT * FROM collector_cursors').all(),
   sql(env,"SELECT * FROM collector_docs WHERE state='pending' ORDER BY updated LIMIT 100").all()]);
  return j({cursors:c.results,documents:d.results});
 }
 if(path==='/v1/collect/events'&&method==='GET')
  return j((await sql(env,'SELECT * FROM events ORDER BY day LIMIT 1000').all()).results);
 if(path==='/v1/collect/unarchived'&&method==='GET'){
  if(!env.ARCHIVE)return j({error:'Archive storage is not connected'},503);
  return j((await sql(env,`SELECT d.* FROM collector_docs d LEFT JOIN collector_archives a ON a.key=d.key
   WHERE a.key IS NULL ORDER BY d.sent LIMIT 20`).all()).results);
 }
 if(path==='/v1/collect/archived'&&method==='POST'){
  const b=await read(req,2000);
  if(!valid(b.key,80)||!/^[-0-9]+:[0-9]+$/.test(b.key)||!/^[a-f0-9]{64}$/.test(b.sha256)||
   !env.ARCHIVE||!await env.ARCHIVE.head('manifests/'+b.sha256))throw Error('Archive not verified');
  if(!await sql(env,'SELECT key FROM collector_docs WHERE key=?',b.key).first())throw Error('Document missing');
  await sql(env,'INSERT OR REPLACE INTO collector_archives VALUES(?,?,?)',b.key,b.sha256,stamp()).run();
  return j({saved:true});
 }
 if(path==='/v1/collect/message'&&method==='POST'){
  const b=await read(req,30000);
  if(!valid(b.chat,40)||!/^[-0-9]+$/.test(b.chat)||!Number.isSafeInteger(b.message)||b.message<1)throw Error('Invalid message');
  const stm=[];
  if(!Array.isArray(b.removed)||b.removed.length>12)throw Error('Invalid removals');
  for(const id of b.removed){if(!valid(id,160)||!/^[a-zA-Z0-9:._-]+$/.test(id))throw Error('Invalid event ID');stm.push(sql(env,'DELETE FROM events WHERE id=?',id));}
  if(b.document){
   const d=b.document;
   if(!valid(d.name,180)||!K.includes(d.kind)||!(d.subject==null||S.includes(d.subject))||
     !(d.chapter==null||valid(d.chapter,160))||!valid(d.sent,50))throw Error('Invalid document');
   stm.push(sql(env,`INSERT OR IGNORE INTO collector_docs
    (key,chat,message,name,subject,kind,chapter,sent,updated) VALUES(?,?,?,?,?,?,?,?,?)`,
    b.chat+':'+b.message,b.chat,b.message,d.name,d.subject??null,d.kind,d.chapter??null,d.sent,stamp()));
  }
  if(!Array.isArray(b.events)||b.events.length>12)throw Error('Invalid events');
  for(const e of b.events){
   if(!valid(e.id,160)||!/^[a-zA-Z0-9:._-]+$/.test(e.id)||!/^\d{4}-\d{2}-\d{2}$/.test(e.day)||
    !['class','test','no_class','homework','revision'].includes(e.kind)||![...S,''].includes(e.subject)||
    typeof e.topic!=='string'||e.topic.length>250)throw Error('Invalid event');
   for(const t of [e.start,e.end])if(t!=null&&!/^([01]\d|2[0-3]):[0-5]\d$/.test(t))throw Error('Invalid time');
   stm.push(sql(env,'INSERT OR REPLACE INTO events VALUES(?,?,?,?,?,?,?,?)',
     e.id,e.day,e.kind,e.subject,e.topic,e.start??null,e.end??null,stamp()));
  }
  // Advancing the cursor and saving the document/event are one transaction.
  stm.push(sql(env,`INSERT INTO collector_cursors VALUES(?,?)
    ON CONFLICT(chat) DO UPDATE SET last_id=max(last_id,excluded.last_id)`,b.chat,b.message));
  await env.DB.batch(stm);return j({saved:true});
 }
 if(path==='/v1/collect/progress'&&method==='POST'){
  const b=await read(req,8000);
  if(!valid(b.key,80)||!Number.isInteger(b.cursor)||b.cursor<1||
    !['pending','done','attention'].includes(b.state)||!(b.detail==null||valid(b.detail,1000))||
    !(b.chapter==null||valid(b.chapter,160)))throw Error('Invalid progress');
  await sql(env,`UPDATE collector_docs SET cursor=?,state=?,detail=?,chapter=coalesce(?,chapter),updated=? WHERE key=?`,
   b.cursor,b.state,b.detail??null,b.chapter??null,stamp(),b.key).run();
  return j({saved:true});
 }
 if(path==='/v1/collect/page'&&method==='POST'){
  const b=await read(req,1100000);
  if(!/^[a-f0-9]{64}$/.test(b.doc)||!Number.isInteger(b.page)||b.page<1||b.page>10000||
    !valid(b.image,1050000)||!Array.isArray(b.refs)||b.refs.length>10)throw Error('Invalid page');
  const binary=atob(b.image);if(binary.length<4||binary.charCodeAt(0)!==255||binary.charCodeAt(1)!==216)throw Error('Expected JPEG');
  const bytes=Uint8Array.from(binary,c=>c.charCodeAt(0));
  const present=await sql(env,'SELECT 1 AS ok FROM source_pages WHERE doc=? AND page=? LIMIT 1',b.doc,b.page).first();
  if(!present){
   const usage=await sql(env,'SELECT coalesce(sum(length(body)),0) AS n FROM source_pages').first();
   if(usage.n+bytes.length>250*1024*1024)throw Error('Source-page storage limit reached');
  }
  const stm=[];
  for(let i=0;i<bytes.length;i+=30000)
   stm.push(sql(env,'INSERT OR IGNORE INTO source_pages VALUES(?,?,?,?)',b.doc,b.page,i/30000,bytes.slice(i,i+30000).buffer));
  // Bound statements per invocation on the Free plan.
  if(stm.length>35)throw Error('Page too large');
  for(const r of b.refs){
   if(!Number.isInteger(r.number)||r.number<1||r.number>999||!S.includes(r.subject)||
     !['module','dpp','practice','book'].includes(r.kind)||!valid(r.chapter,160)||
     !Array.isArray(r.box)||r.box.length!==4||r.box.some(x=>!Number.isFinite(x)||x<0||x>1))throw Error('Invalid question reference');
   const id=b.doc+':p'+b.page+':q'+r.number;
   stm.push(sql(env,`INSERT OR IGNORE INTO questions VALUES(?,?,?,?,?,?,?,?,?,0)`,
    id,id,r.subject,r.chapter,r.kind,'Source page awaiting transcription',
    'Doc '+b.doc+' p'+b.page+' Q'+r.number,null,300));
   stm.push(sql(env,'INSERT OR IGNORE INTO question_refs VALUES(?,?,?,?,?)',id,b.doc,b.page,r.number,JSON.stringify(r.box)));
   stm.push(sql(env,'INSERT OR IGNORE INTO extraction(id,updated) VALUES(?,?)',id,stamp()));
  }
  if(stm.length>50)throw Error('Too many references for one page');
  await env.DB.batch(stm);return j({saved:true});
 }
 return null;
}
