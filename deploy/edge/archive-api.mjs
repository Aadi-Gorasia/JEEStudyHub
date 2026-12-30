// Private, checksum-verified chunk storage. No public bucket access is required.
const HASH='[a-f0-9]{64}';
const j=(v,status=200)=>Response.json(v,{status,headers:{'Cache-Control':'no-store'}});
const hex=b=>b?Array.from(new Uint8Array(b),n=>n.toString(16).padStart(2,'0')).join(''):'';
export async function archiveAPI(req,env,path){
 if(!env.ARCHIVE)return j({error:'Archive storage is not connected'},503);
 const bucket=env.ARCHIVE,method=req.method;
 if(path==='/v1/archive/status'&&method==='GET')return j({connected:true});
 if(path==='/v1/archive/catalog'&&method==='GET'){
  const url=new URL(req.url),q=(url.searchParams.get('q')||'').slice(0,100),cursor=url.searchParams.get('cursor')||'';
  if(cursor&&!new RegExp('^'+HASH+'$').test(cursor))throw Error('Invalid cursor');
  const rows=(await env.DB.prepare(`SELECT * FROM archive_files WHERE sha256>? AND instr(lower(names),lower(?))>0
    ORDER BY sha256 LIMIT 100`).bind(cursor,q).all()).results;
  return j({files:rows.map(r=>({...r,names:JSON.parse(r.names)})),cursor:rows.length===100?rows[99].sha256:null});
 }

 let m=path.match(new RegExp('^/v1/archive/('+HASH+')/part/(\\d{1,5})$'));
 if(m){
  const [,hash,part]=m,key='parts/'+hash+'/'+Number(part);
  if(method==='HEAD'){
   const o=await bucket.head(key);
   return new Response(null,{status:o?200:404,headers:o?{'X-Part-SHA256':hex(o.checksums?.sha256),'X-Part-Size':String(o.size)}:{}});
  }
  if(method==='PUT'){
   const sum=req.headers.get('X-Part-SHA256'),size=Number(req.headers.get('Content-Length'));
   if(!sum||!new RegExp('^'+HASH+'$').test(sum)||!Number.isSafeInteger(size)||size<1||size>16*1024*1024)
    throw Error('Invalid archive part');
   const result=await bucket.put(key,req.body,{sha256:sum});
   if(!result||result.size!==size)throw Error('Archive part size mismatch');
   return j({saved:true});
  }
 }
 m=path.match(new RegExp('^/v1/archive/('+HASH+')(?:/(commit|meta))?$'));
 if(!m)return j({error:'Not found'},404);
 const [,hash,action]=m,key='manifests/'+hash;
 if(action==='commit'&&method==='POST'){
  const raw=await req.text();if(raw.length>150000)throw Error('Manifest too large');
  const b=JSON.parse(raw);
  if(!Array.isArray(b.parts)||b.parts.length>640||!Array.isArray(b.names)||
   !b.names.length||b.names.length>1000||b.names.some(n=>typeof n!=='string'||n.length>500||n.includes('\0')))
   throw Error('Invalid archive manifest');
  let size=0;
  for(const [i,p] of b.parts.entries()){
   if(!p||!new RegExp('^'+HASH+'$').test(p.sha256)||!Number.isSafeInteger(p.size)||p.size<1||p.size>16*1024*1024)
    throw Error('Invalid archive part metadata');
   const o=await bucket.head('parts/'+hash+'/'+i);
   if(!o||o.size!==p.size||hex(o.checksums?.sha256)!==p.sha256)throw Error('Archive part not verified');
   size+=p.size;
  }
  if(size!==b.size)throw Error('Archive size mismatch');
  const old=await bucket.get(key);
  if(old){
   const prev=await old.json();b.names=[...new Set([...prev.names,...b.names])];
  }
  await bucket.put(key,JSON.stringify({...b,sha256:hash}),{httpMetadata:{contentType:'application/json'}});
  await env.DB.prepare('INSERT OR REPLACE INTO archive_files VALUES(?,?,?,?)')
   .bind(hash,size,JSON.stringify(b.names),new Date().toISOString()).run();
  return j({verified:true,size});
 }
 if(method==='GET'||method==='HEAD'){
  const o=await bucket.get(key);if(!o)return j({error:'Archive not found'},404);
  if(action==='meta')return j(await o.json());
  if(action)return j({error:'Not found'},404);
  const meta=await o.json();if(method==='HEAD')return new Response(null,{headers:{'Content-Length':String(meta.size)}});
  let part=0;
  const stream=new ReadableStream({async pull(c){
   if(part>=meta.parts.length){c.close();return;}
   const item=await bucket.get('parts/'+hash+'/'+part++);
   if(!item){c.error(Error('Archive part missing'));return;}
   const reader=item.body.getReader();
   for(;;){const x=await reader.read();if(x.done)break;c.enqueue(x.value);}
  }});
  return new Response(stream,{headers:{'Content-Type':'application/octet-stream','Cache-Control':'no-store'}});
 }
 return j({error:'Method not allowed'},405);
}
