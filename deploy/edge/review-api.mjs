const sql=(e,s,...a)=>e.DB.prepare(s).bind(...a);
const j=(v,status=200)=>Response.json(v,{status,headers:{'Cache-Control':'no-store'}});
const stamp=()=>new Date().toISOString();
const DAY=/^\d{4}-\d{2}-\d{2}$/, ID=/^\d{4}-\d{2}-\d{2}:[a-f0-9]{64}$/;
async function bytes(req,max){
 const r=req.body?.getReader();if(!r)throw Error('Missing upload');
 let n=0;const chunks=[];
 for(;;){const v=await r.read();if(v.done)break;n+=v.value.length;if(n>max){await r.cancel();throw Error('Upload too large');}chunks.push(v.value);}
 const b=new Uint8Array(n);let p=0;for(const c of chunks){b.set(c,p);p+=c.length;}return b;
}
async function obj(req){return JSON.parse(new TextDecoder().decode(await bytes(req,16000)));}
export async function reviewAPI(req,e,path){
 const method=req.method;
 if(path==='/v1/submission'&&method==='POST'){
  const b=await obj(req);
  if(!DAY.test(b.day)||!/^[a-f0-9]{64}$/.test(b.digest)||!Number.isSafeInteger(b.size)||b.size<5||b.size>25000000)throw Error('PDF must be at most 25 MB');
  if(!await sql(e,'SELECT day FROM packets WHERE day=?',b.day).first())throw Error('Packet not found');
  const id=b.day+':'+b.digest;
  const old=await sql(e,'SELECT state FROM submissions WHERE id=?',id).first();
  if(old)return j({id,state:old.state});
  const total=await sql(e,'SELECT coalesce(sum(size),0) AS n FROM submissions').first();
  if(total.n+b.size>150000000)throw Error('Review storage limit reached');
  await sql(e,'INSERT OR IGNORE INTO submissions VALUES(?,?,?,?,?,?,NULL)',id,b.day,b.size,b.digest,'uploading',stamp()).run();
  return j({id,state:'uploading'});
 }
 let m=path.match(/^\/v1\/submission\/(\d{4}-\d{2}-\d{2}:[a-f0-9]{64})\/(\d{1,3}|finish)$/);
 if(m){
  const [,id,part]=m;
  const sub=await sql(e,'SELECT * FROM submissions WHERE id=?',id).first();
  if(!sub)return j({error:'Submission not found'},404);
  if(method==='PUT'&&part!=='finish'){
   if(sub.state!=='uploading')return j({error:'Upload already finished'},409);
   const n=Number(part),data=await bytes(req,700000);
   if(n>=Math.ceil(sub.size/700000)||data.length!==Math.min(700000,sub.size-n*700000))throw Error('Invalid chunk');
   await sql(e,'INSERT OR REPLACE INTO submission_chunks VALUES(?,?,?)',id,n,data.buffer).run();
   return j({saved:true});
  }
  if(method==='POST'&&part==='finish'){
   const count=await sql(e,'SELECT count(*) AS n,coalesce(sum(length(body)),0) AS size FROM submission_chunks WHERE id=?',id).first();
   if(count.n!==Math.ceil(sub.size/700000)||count.size!==sub.size)throw Error('Upload incomplete');
   await e.DB.batch([
    sql(e,"UPDATE submissions SET state='superseded' WHERE day=? AND id<>? AND state IN ('pending','uploading')",sub.day,id),
    sql(e,'DELETE FROM results WHERE day=?',sub.day)
   ]);
   await sql(e,"UPDATE submissions SET state='pending',updated=? WHERE id=? AND state='uploading'",stamp(),id).run();
   return j({saved:true});
  }
  if(method==='GET'&&part!=='finish'){
   const row=await sql(e,'SELECT body FROM submission_chunks WHERE id=? AND part=?',id,Number(part)).first();
   return row?new Response(row.body,{headers:{'Content-Type':'application/octet-stream','Cache-Control':'no-store'}}):j({error:'Chunk not found'},404);
  }
 }
 if(path==='/v1/review/pending'&&method==='GET'){
  return j((await sql(e,`SELECT s.*,(SELECT json_group_array(question) FROM review_items WHERE submission=s.id) AS completed_json
    FROM submissions s WHERE state='pending' ORDER BY updated LIMIT 20`).all()).results.map(s=>({...s,completed:JSON.parse(s.completed_json)})));
 }
 let p=path.match(/^\/v1\/review\/(packet|status)\/(\d{4}-\d{2}-\d{2})$/);
 if(p&&method==='GET'){
  if(p[1]==='status'){
   const subs=(await sql(e,'SELECT id,state,detail,updated FROM submissions WHERE day=? ORDER BY updated DESC LIMIT 5',p[2]).all()).results;
   const items=subs.length?(await sql(e,'SELECT body FROM review_items WHERE submission=?',subs[0].id).all()).results.map(r=>JSON.parse(r.body)):[];
   return j({submissions:subs,items});
  }
  const packet=await sql(e,'SELECT body FROM packets WHERE day=?',p[2]).first();
  if(!packet)return j({error:'Packet missing'},404);
  const body=JSON.parse(packet.body),layout=await sql(e,'SELECT body FROM packet_layouts WHERE day=?',p[2]).first();
  const answers=(await sql(e,`SELECT id,answer FROM questions WHERE id IN
   (SELECT json_extract(value,'$.id') FROM json_each(?)) AND answer IS NOT NULL`,JSON.stringify(body.questions)).all()).results;
  const keys=new Map(answers.map(a=>[a.id,a.answer]));
  body.questions=body.questions.map(q=>({...q,answer:keys.get(q.id)||null}));
  return j({packet:body,layout:layout?JSON.parse(layout.body):null});
 }
 if(path==='/v1/review/record'&&method==='POST'){
  const b=await obj(req);
  if(!ID.test(b.submission)||!Array.isArray(b.items)||b.items.length>60)throw Error('Invalid review');
  const sub=await sql(e,'SELECT day FROM submissions WHERE id=?',b.submission).first();
  if(!sub)return j({error:'Submission missing'},404);
  const packet=await sql(e,'SELECT body FROM packets WHERE day=?',sub.day).first();
  const qs=new Set(JSON.parse(packet.body).questions.map(q=>q.id));
  const stm=[];
  for(const i of b.items){
   if(!qs.has(i.id)||!['correct','incorrect','uncertain','blank'].includes(i.verdict)||
    !(i.selected==null||/^[A-D]$/.test(i.selected))||typeof i.evidence!=='string'||i.evidence.length>1000)throw Error('Invalid review item');
   stm.push(sql(e,'INSERT OR REPLACE INTO review_items VALUES(?,?,?)',b.submission,i.id,JSON.stringify(i)));
   if(i.verdict!=='blank')stm.push(sql(e,'INSERT OR REPLACE INTO results VALUES(?,?,?,?,?,?)',
    sub.day,i.id,i.selected??null,i.verdict,i.evidence,stamp()));
  }
  if(stm.length)await e.DB.batch(stm);
  if(b.done){
   const n=await sql(e,'SELECT count(*) AS n FROM review_items WHERE submission=?',b.submission).first();
   if(n.n!==qs.size)throw Error('Review incomplete');
   await e.DB.batch([
    sql(e,"UPDATE submissions SET state='reviewed',detail=?,updated=? WHERE id=?",
     'Review finished. Uncertain items need your review.',stamp(),b.submission),
    sql(e,`INSERT INTO jobs(key,kind,day,state,attempts,lease,updated) VALUES(?,'report',?,'pending',0,0,?)
     ON CONFLICT(key) DO UPDATE SET state='pending',lease=0,updated=excluded.updated`,'report:'+sub.day,sub.day,stamp())
   ]);
  }
  return j({saved:true});
 }
 if(path==='/v1/review/attention'&&method==='POST'){
  const b=await obj(req);if(!ID.test(b.submission)||typeof b.detail!=='string'||b.detail.length>500)throw Error('Invalid review status');
  await sql(e,"UPDATE submissions SET state='attention',detail=?,updated=? WHERE id=?",b.detail,stamp(),b.submission).run();
  return j({saved:true});
 }
 return null;
}
