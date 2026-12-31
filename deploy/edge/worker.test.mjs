import {test} from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {readFileSync,writeFileSync,mkdtempSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import worker,{plan,tick,localDay} from './worker.mjs';
import {makePDF} from './pdf.mjs';
import {vision,extractOne} from './extract.mjs';
class D1 {
 constructor(){this.db=new DatabaseSync(':memory:');this.db.exec(readFileSync(new URL('./schema.sql',import.meta.url),'utf8'));}
 prepare(sql){const db=this.db;return {sql,args:[],bind(...args){this.args=args.map(v=>v instanceof ArrayBuffer?new Uint8Array(v):v);return this;},
  async first(){return db.prepare(sql).get(...this.args)??null;},
  async all(){return {results:db.prepare(sql).all(...this.args)};},
  async run(){return db.prepare(sql).run(...this.args);},
  execute(){return db.prepare(sql).run(...this.args);}};}
 async batch(items){this.db.exec('BEGIN');try{const r=items.map(i=>i.execute());this.db.exec('COMMIT');return r;}catch(e){this.db.exec('ROLLBACK');throw e;}}
}
class R2 {
 constructor(){this.data=new Map();}
 async head(k){return this.data.has(k)?{}:null;}
 async put(k,v){this.data.set(k,v);}
 async get(k){const v=this.data.get(k);return v?{body:v}:null;}
}
const token='test-token-'.repeat(5);
function setup(){return {DB:new D1(),FILES:new R2(),HUB_TOKEN:token,AI:{run:async()=>({response:'ok'})}};}
async function call(env,path,method='GET',value,auth=true){
 return worker.fetch(new Request('https://test'+path,{method,headers:{
  ...(auth?{Authorization:'Bearer '+token}:{}),...(value?{'Content-Type':'application/json'}:{})},
  ...(value?{body:JSON.stringify(value)}:{})}),env);
}
const day='2026-12-05';
async function seed(env){
 const subjects=['Physics','Chemistry','Mathematics'];
 const qs=subjects.flatMap((subject,s)=>Array.from({length:21},(_,i)=>({
  id:'q'+s+'-'+i,fingerprint:'fp'+s+'-'+i,subject,chapter:'Topic',
  kind:i%2?'module':'dpp',text:'Find the value of x. (A) 1 (B) 2 (C) 3 (D) 4',
  source:'Document page '+i,seconds:180,ready:1,answer:'B'
 })));
 for(let i=0;i<qs.length;i+=50)assert.equal((await call(env,'/v1/questions','POST',qs.slice(i,i+50))).status,200);
 assert.equal((await call(env,'/v1/events','POST',subjects.map((subject,i)=>({
  id:'event'+i,day,kind:'homework',subject,topic:'Topic'
 })))).status,200);
}
test('authorization and input validation',async()=>{
 const env=setup();
 assert.equal((await call(env,'/v1/status','GET',null,false)).status,401);
 assert.equal((await call(env,'/v1/questions','POST',[{id:'x'}])).status,400);
 assert.equal((await call(env,'/v1/plan/2026-02-30','POST')).status,400);
 assert.equal(localDay(new Date('2026-12-04T20:00:00Z')),day);
});
test('publishing, deduplication, separate PDFs and results',async()=>{
 const env=setup();await seed(env);
 const p=await plan(env,day);
 assert.equal(p.state,'published');assert.equal(p.questions.length,60);
 assert.equal(new Set(p.questions.map(q=>q.fingerprint)).size,60);
 const response=await call(env,'/v1/packet/'+day);
 assert.equal((await response.json()).questions[0].answer,undefined);
 await tick(env,new Date('2026-12-04T21:00:00Z'));
 assert.ok(await env.FILES.head('packets/'+day+'/packet.pdf'));
 assert.ok(await env.FILES.head('packets/'+day+'/answers.pdf'));
 assert.equal((await call(env,'/v1/result/'+day,'POST',{question:p.questions[0].id,verdict:'incorrect'})).status,200);
 assert.equal((await call(env,'/v1/result/'+day,'POST',{question:'missing',verdict:'correct'})).status,404);
 const student=new TextDecoder().decode(makePDF(p));
 assert.ok(student.startsWith('%PDF-1.4'));assert.ok(!student.includes('No verified answer available'));
 assert.ok(new TextDecoder().decode(makePDF(p,true)).includes('(1. B)'));
 const next=await plan(env,'2026-12-06');
 assert.equal(next.state,'waiting');assert.ok(next.shortages.length);
});
test('missing material stays pending and daily reporting runs',async()=>{
 const env=setup();
 await tick(env,new Date('2026-12-05T17:30:00Z'));
 await tick(env,new Date('2026-12-05T17:45:00Z'));
 const status=await (await call(env,'/v1/status')).json();
 assert.ok(status.jobs.some(j=>j.kind==='plan'&&j.state==='pending'));
});
test('past tests cannot override current homework and aliases map to source chapters',async()=>{
 const env=setup();
 await call(env,'/v1/events','POST',[
  {id:'old',day:'2026-12-01',kind:'test',subject:'Physics',topic:'Fluids - viscosity'},
  {id:'hw',day:'2026-12-04',kind:'homework',subject:'Physics',topic:'SHM - Linear SHM'}
 ]);
 await call(env,'/v1/focus/'+day,'POST',{subject:'Physics'});
 const p=await plan(env,day);
 assert.equal(p.state,'waiting');
 assert.ok(p.shortages[0].includes('Oscillations'));
 const target=await env.DB.prepare("SELECT value FROM settings WHERE key=?").bind('targets:'+day).first();
 assert.equal(JSON.parse(target.value).Physics,'Oscillations');
});
test('collector cursors advance atomically and reject invalid messages',async()=>{
 const env=setup();
 assert.equal((await call(env,'/v1/collect/message','POST',{chat:'-123',message:10,events:[],removed:[]})).status,200);
 let s=await (await call(env,'/v1/collect/state')).json();
 assert.equal(s.cursors[0].last_id,10);
 assert.equal((await call(env,'/v1/collect/message','POST',{chat:'-123',message:11,events:[],removed:['bad id']})).status,400);
 s=await (await call(env,'/v1/collect/state')).json();assert.equal(s.cursors[0].last_id,10);
});
test('transcription rejects incomplete options and unsafe diagrams',async()=>{
 const {validSpec}=await import('./extract.mjs');
 const base={complete:true,seconds:180,shapes:[]};
 assert.equal(validSpec({...base,text:'The value of n will be'}),false);
 assert.equal(validSpec({...base,text:'Find x. (A) 2 (B) 3'}),false);
 assert.equal(validSpec({...base,text:'Find x. (A) 2 (B) 3 (C) 4 (D) 5'}),true);
 assert.equal(validSpec({...base,text:'Find x.',shapes:[{kind:'line',a:[-1,0],b:[1,2]}]}),false);
});
test('desk and collector credentials are restricted',async()=>{
 const env=setup();env.DESK_TOKEN='desk-'.repeat(10);env.COLLECTOR_TOKEN='collector-'.repeat(10);
 async function scoped(path,token,method='GET',value){
  return worker.fetch(new Request('https://test'+path,{method,headers:{
   Authorization:'Bearer '+token,Origin:'https://study-desk-private-aadi.vercel.app',
   ...(value?{'Content-Type':'application/json'}:{})},...(value?{body:JSON.stringify(value)}:{})}),env);
 }
 const desk=await scoped('/v1/desk',env.DESK_TOKEN);
 assert.equal(desk.status,200);
 assert.equal(desk.headers.get('Access-Control-Allow-Origin'),'https://study-desk-private-aadi.vercel.app');
 assert.equal((await scoped('/v1/collect/state',env.DESK_TOKEN)).status,401);
 assert.equal((await scoped('/v1/questions',env.DESK_TOKEN,'POST',[])).status,401);
 assert.equal((await scoped('/v1/collect/state',env.COLLECTOR_TOKEN)).status,200);
 assert.equal((await scoped('/v1/status',env.COLLECTOR_TOKEN)).status,401);
});
test('cloud submission upload, review access and incomplete review guard',async()=>{
 const env=setup();env.DESK_TOKEN='desk-'.repeat(10);env.COLLECTOR_TOKEN='collector-'.repeat(10);
 await seed(env);await plan(env,day);
 const req=(path,method,token,body,raw=false)=>worker.fetch(new Request('https://test'+path,{
  method,headers:{Authorization:'Bearer '+token,...(body&&!raw?{'Content-Type':'application/json'}:{})},
  ...(body?{body:raw?body:JSON.stringify(body)}:{})}),env);
 const digest='a'.repeat(64),begin=await req('/v1/submission','POST',env.DESK_TOKEN,{day,digest,size:5});
 assert.equal(begin.status,200);const {id}=await begin.json();
 assert.equal((await req('/v1/submission/'+id+'/0','PUT',env.DESK_TOKEN,new TextEncoder().encode('%PDF-'),true)).status,200);
 assert.equal((await req('/v1/submission/'+id+'/finish','POST',env.DESK_TOKEN,{})).status,200);
 assert.equal((await req('/v1/submission/'+id+'/0','GET',env.DESK_TOKEN)).status,401);
 const pending=await (await req('/v1/review/pending','GET',env.COLLECTOR_TOKEN)).json();
 assert.equal(pending[0].id,id);
 assert.equal((await req('/v1/review/packet/'+day,'GET',env.COLLECTOR_TOKEN)).status,200);
 assert.equal((await req('/v1/review/record','POST',env.COLLECTOR_TOKEN,{submission:id,items:[],done:true})).status,400);
});
test('private archive parts, checksums, manifest and retrieval',async()=>{
 const {createHash}=await import('node:crypto');
 const env=setup();env.COLLECTOR_TOKEN='collector-'.repeat(5);env.DESK_TOKEN='desk-'.repeat(10);
 const objects=new Map(),digest=b=>createHash('sha256').update(b).digest('hex');
 env.ARCHIVE={
  async put(k,data,opts={}){
   const b=Buffer.from(await new Response(data).arrayBuffer()),sum=digest(b);
   if(opts.sha256&&sum!==opts.sha256)throw Error('Checksum mismatch');
   objects.set(k,b);return {size:b.length};
  },
  async head(k){const b=objects.get(k);return b?{size:b.length,checksums:{sha256:Buffer.from(digest(b),'hex')}}:null;},
  async get(k){const b=objects.get(k);return b?{body:new Response(b).body,json:async()=>JSON.parse(b.toString())}:null;}
 };
 const content=Buffer.from('example archive bytes'),hash=digest(content);
 async function req(path,method,token,body,headers={}){
  return worker.fetch(new Request('https://test'+path,{method,headers:{Authorization:'Bearer '+token,...headers},
   ...(body?{body}: {})}),env);
 }
 assert.equal((await req('/v1/archive/status','GET',env.DESK_TOKEN)).status,200);
 assert.equal((await req('/v1/archive/'+ 'a'.repeat(64)+'/part/0','PUT',env.DESK_TOKEN,'x')).status,401);
 const part='/v1/archive/'+hash+'/part/0';
 assert.equal((await req(part,'PUT',env.COLLECTOR_TOKEN,content,{'Content-Length':String(content.length),'X-Part-SHA256':hash})).status,200);
 const commit=JSON.stringify({size:content.length,names:['Study/example.pdf'],parts:[{size:content.length,sha256:hash}]});
 assert.equal((await req('/v1/archive/'+hash+'/commit','POST',env.COLLECTOR_TOKEN,commit)).status,200);
 const result=await req('/v1/archive/'+hash,'GET',env.COLLECTOR_TOKEN);
 assert.equal(Buffer.from(await result.arrayBuffer()).toString(),content.toString());
});

test('secondary free account handles primary cap without exceeding its own cap',async()=>{
 const env=setup(),day=new Date().toISOString().slice(0,10);
 env.SECOND_AI_ACCOUNT='a'.repeat(32);env.SECOND_AI_TOKEN='test-secret';
 env.DB.db.prepare('INSERT INTO settings VALUES(?,?)').run('vision-calls:'+day,'160');
 const saved=globalThis.fetch;let calls=0;
 globalThis.fetch=async()=>{calls++;return Response.json({success:true,result:{choices:[{message:{content:'{"complete":true}'}}]}});};
 try{
  assert.deepEqual(await vision(env,['abc'],'test'),{complete:true});
  assert.equal(calls,1);
  env.DB.db.prepare('UPDATE settings SET value=? WHERE key=?').run('600','vision-secondary-calls:'+day);
  await assert.rejects(vision(env,['abc'],'test'),/limit/);
  assert.equal(calls,1);
 }finally{globalThis.fetch=saved;}
});

test('preparation records targets without issuing questions; manual publication is idempotent',async()=>{
 const env=setup();await seed(env);
 const prepared=await plan(env,day,true);
 assert.equal(prepared.state,'prepared');
 assert.equal(env.DB.db.prepare('SELECT count(*) n FROM issued').get().n,0);
 assert.equal(env.DB.db.prepare('SELECT count(*) n FROM packets').get().n,0);
 for(let i=0;i<2;i++){
  const r=await call(env,'/v1/plan/'+day,'POST');
  assert.equal(r.status,200);assert.equal((await r.json()).state,'published');
 }
 assert.equal(env.DB.db.prepare('SELECT count(*) n FROM packets').get().n,1);
});
test('extraction checks source crops and stops when target is published',async()=>{
 const env=setup(),now=new Date('2026-12-05T04:00:00Z');
 env.AI_ENABLED='true';
 const db=env.DB.db;
 db.prepare('INSERT INTO settings VALUES(?,?)').run('targets:2026-12-05',JSON.stringify({Physics:'Topic'}));
 db.prepare('INSERT INTO questions VALUES(?,?,?,?,?,?,?,?,?,?)').run(
  'sample','fp','Physics','Topic','module','Pending source','Source page',null,180,0);
 db.prepare('INSERT INTO extraction(id,updated) VALUES(?,?)').run('sample','now');
 db.prepare('INSERT INTO question_refs VALUES(?,?,?,?,?)').run('sample','doc',1,1,'[0,0,1,1]');
 db.prepare('INSERT INTO question_images VALUES(?,?,?)').run('sample',0,new Uint8Array([1,2,3]));
 db.prepare('INSERT INTO source_pages VALUES(?,?,?,?)').run('doc',1,0,new Uint8Array([4,5,6]));
 let calls=0;
 env.AI={run:async()=>({response:++calls===1?
  {complete:true,text:'Find the value of x when x + 2 = 4.',shapes:[],seconds:120}:{match:true}})};
 await extractOne(env,now);
 assert.equal(db.prepare('SELECT ready FROM questions WHERE id=?').get('sample').ready,1);
 assert.equal(calls,2);
 db.prepare('INSERT INTO packets VALUES(?,?,?)').run('2026-12-05','{}','now');
 await extractOne(env,now);assert.equal(calls,2);
});
