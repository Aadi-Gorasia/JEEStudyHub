import {get,put,del} from '@vercel/blob';
import {timingSafeEqual} from 'node:crypto';
export const config={api:{bodyParser:false}};
export default async function handler(req,res){
 res.setHeader('Cache-Control','private, no-store');
 const expected=Buffer.from(process.env.JEEHUB_DESK_TOKEN||'');
 const actual=Buffer.from((req.headers.authorization||'').replace(/^Bearer /,''));
 if(expected.length!==64||actual.length!==expected.length||!timingSafeEqual(actual,expected))
  return res.status(401).end();
 const id=req.query.id;
 if(typeof id!=='string'||!/^[a-f0-9]{32}$/.test(id))return res.status(400).end();
 const path='desk-upload/'+id+'.bin';
 try{
  if(req.method==='POST'){
   let size=0;const parts=[];
   for await(const part of req){size+=part.length;if(size>1100000)return res.status(413).end();parts.push(part)}
   if(size<29)return res.status(400).end();
   await put(path,Buffer.concat(parts),{access:'private',addRandomSuffix:false,allowOverwrite:false,contentType:'application/octet-stream'});
   return res.status(200).json({saved:true});
  }
  if(req.method==='GET'){
   const f=await get(path,{access:'private',useCache:false});
   if(!f||f.statusCode!==200)return res.status(404).end();
   return res.status(200).send(Buffer.from(await new Response(f.stream).arrayBuffer()));
  }
  if(req.method==='DELETE'){await del(path);return res.status(200).json({deleted:true})}
  return res.status(405).end();
 }catch{return res.status(503).end()}
}
