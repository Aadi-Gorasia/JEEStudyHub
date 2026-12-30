import {list,put,get} from '@vercel/blob';
import {timingSafeEqual,randomUUID} from 'node:crypto';
function authorized(req){
 const expected=Buffer.from(process.env.JEEHUB_DESK_TOKEN||'');
 const actual=Buffer.from((req.headers.authorization||'').replace(/^Bearer /,''));
 return expected.length===64&&actual.length===expected.length&&timingSafeEqual(actual,expected);
}
const valid=(kind,id)=>['change','ask','result'].includes(kind)&&/^[a-f0-9]{32}$/.test(id||'');
export default async function handler(req,res){
 res.setHeader('Cache-Control','private, no-store');
 if(!authorized(req))return res.status(401).json({error:'Unlock required'});
 try{
  if(req.method==='GET'){
   if(req.query.signal==='1'){
    try{
     const r=await get('desk-signal.bin',{access:'private',useCache:false});
     if(r?.statusCode!==200)return res.status(200).json({signal:''});
     return res.status(200).json({signal:await new Response(r.stream).text()});
    }catch{return res.status(200).json({signal:''})}
   }
   const {kind,id,cursor}=req.query;
   if(kind||id){
    if(!valid(kind,id))return res.status(400).json({error:'Invalid record'});
    const file=await get('desk/'+kind+'/'+id+'.bin',{access:'private',useCache:false});
    if(!file||file.statusCode!==200)return res.status(404).json({error:'Record not found'});
    const bytes=Buffer.from(await new Response(file.stream).arrayBuffer());
    return res.status(200).json({body:bytes.toString('base64')});
   }
   const result=await list({prefix:'desk/',limit:1000,...(cursor?{cursor}:{})});
   return res.status(200).json({records:result.blobs.map(b=>({path:b.pathname,uploadedAt:b.uploadedAt})),cursor:result.cursor,hasMore:result.hasMore});
  }
  if(req.method==='POST'){
   const {kind,id,body}=req.body||{};
   if(!valid(kind,id)||typeof body!=='string'||body.length>48000||!/^[-A-Za-z0-9+/]*={0,2}$/.test(body))
    return res.status(400).json({error:'Invalid record'});
   const bytes=Buffer.from(body,'base64');
   if(bytes.length<29||bytes.length>36000)return res.status(400).json({error:'Invalid size'});
   await put('desk/'+kind+'/'+id+'.bin',bytes,{access:'private',addRandomSuffix:false,
       allowOverwrite:true,contentType:'application/octet-stream'});
   if(kind!=='result')await put('desk-signal.bin',randomUUID(),{access:'private',addRandomSuffix:false,
       allowOverwrite:true,contentType:'application/octet-stream'});
   return res.status(200).json({saved:true});
  }
  res.setHeader('Allow','GET, POST');return res.status(405).json({error:'Method not allowed'});
 }catch(e){return res.status(503).json({error:'Private storage unavailable'});}
}
