// Local-only cloud workflow test server. Never deploy this file.
import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import {createServer} from 'node:http';
import worker from './worker.mjs';
const db=new DatabaseSync(process.argv[2]);
db.exec(readFileSync(new URL('./schema.sql',import.meta.url),'utf8'));
class D1 {
 prepare(sql){return {args:[],bind(...args){this.args=args.map(v=>v instanceof ArrayBuffer?new Uint8Array(v):v);return this;},
  async first(){return db.prepare(sql).get(...this.args)??null;},
  async all(){return {results:db.prepare(sql).all(...this.args)};},
  async run(){return db.prepare(sql).run(...this.args);},
  execute(){return db.prepare(sql).run(...this.args);}};}
 async batch(items){db.exec('BEGIN');try{const r=items.map(i=>i.execute());db.exec('COMMIT');return r;}catch(e){db.exec('ROLLBACK');throw e;}}
}
const env={DB:new D1(),HUB_TOKEN:'local-test-only-'.repeat(4),AI_ENABLED:'true',
 AI:{async run(){return {response:JSON.stringify({selected:'A',evidence:'Synthetic mark A'})};}}};
const RealDate=Date;let virtual=RealDate.now();
globalThis.Date=class extends RealDate {
 constructor(...args){super(...(args.length?args:[virtual]));}
 static now(){return virtual;}
};
const server=createServer(async(req,res)=>{
 try{
  let chunks=[];for await(const c of req)chunks.push(c);
  const data=Buffer.concat(chunks);
  if(req.url==='/__clock'&&req.method==='POST'){
   const t=Date.parse(JSON.parse(data).time);if(!Number.isFinite(t))throw Error('Invalid time');
   virtual=t;res.end('ok');return;
  }
  if(req.url==='/__tick'&&req.method==='POST'){
   const t=Date.parse(JSON.parse(data).time);if(!Number.isFinite(t))throw Error('Invalid time');virtual=t;
   let task;await worker.scheduled({scheduledTime:t},env,{waitUntil(p){task=p;}});await task;
   res.end('ok');return;
  }
  const request=new Request('http://127.0.0.1'+req.url,{method:req.method,
   headers:{...req.headers,authorization:'Bearer '+env.HUB_TOKEN},
   ...(data.length?{body:data}: {})});
  const response=await worker.fetch(request,env);
  res.writeHead(response.status,Object.fromEntries(response.headers));
  res.end(Buffer.from(await response.arrayBuffer()));
 }catch(e){res.writeHead(500);res.end(String(e.message));}
});
server.listen(0,'127.0.0.1',()=>console.log(server.address().port));
