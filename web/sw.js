const VERSION='study-hub-v5';
const SHELL=['/','/style.css','/app.js','/manifest.webmanifest','/icon.svg',
 '/fonts/FiraSansCondensed-Light.ttf','/fonts/FiraSansCondensed-Regular.ttf','/fonts/FiraSansCondensed-Medium.ttf'];
self.addEventListener('install',e=>e.waitUntil(caches.open(VERSION).then(c=>c.addAll(SHELL)).then(()=>self.skipWaiting())));
self.addEventListener('activate',e=>e.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k.startsWith('study-hub-')&&k!==VERSION).map(k=>caches.delete(k)))).then(()=>self.clients.claim())));
async function cachedRange(response,range){
  const blob=await response.blob(),m=/^bytes=(\d+)-(\d*)$/.exec(range);
  if(!m)return response;
  const start=+m[1],end=m[2]?Math.min(+m[2],blob.size-1):blob.size-1;
  if(start>end||start>=blob.size)return new Response(null,{status:416});
  return new Response(blob.slice(start,end+1),{status:206,headers:{'Content-Type':'application/pdf','Content-Range':`bytes ${start}-${end}/${blob.size}`,'Content-Length':end-start+1,'Accept-Ranges':'bytes'}});
}
self.addEventListener('fetch',e=>{
 const r=e.request,u=new URL(r.url);
 if(r.method!=='GET'||u.origin!==self.location.origin)return;
 const eligible=SHELL.includes(u.pathname)||u.pathname==='/api/status'||/^\/(packet|answers|sources)\/\d{4}-\d\d-\d\d$/.test(u.pathname);
 if(!eligible)return;
 e.respondWith((async()=>{
   const c=await caches.open(VERSION);
   try{
     const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),5000);
     let response;try{response=await fetch(r,{signal:controller.signal});}finally{clearTimeout(timer);}
     if(response.ok&&response.status===200&&!r.headers.has('Range'))await c.put(r,response.clone());
     if(response.ok)return response;
     const saved=await c.match(r.url);return saved||response;
   }catch(error){
     const saved=await c.match(r.url);
     if(saved){
       if(r.headers.has('Range'))return cachedRange(saved,r.headers.get('Range'));
       const headers=new Headers(saved.headers);headers.set('X-Study-Cached','1');
       return new Response(await saved.blob(),{status:200,headers});
     }
     return new Response('Unavailable offline',{status:503,headers:{'Content-Type':'text/plain'}});
   }
 })());
});
self.addEventListener('message',e=>{
 if(e.data?.type!=='SAVE_PACKETS')return;
 e.waitUntil((async()=>{
   const c=await caches.open(VERSION);
   const failed=[];
   // The initial page may load before the worker controls it.
   try{
     const status=await fetch('/api/status',{cache:'no-store'});
     if(!status.ok)throw Error('Status unavailable');
     await c.put('/api/status',status);
   }catch{failed.push('dashboard status')}
   for(const packet of e.data.packets||[]){
     const {day,version}=packet;
     if(!/^\d{4}-\d\d-\d\d$/.test(day))continue;
     const marker='/__saved/'+day,previous=await c.match(marker);
     if(!e.data.manual&&previous&&await previous.text()===version)continue;
     let ok=true;
     for(const route of ['packet','answers','sources']){
       try{const res=await fetch('/'+route+'/'+day,{cache:'no-store'});if(res.ok&&res.status===200)await c.put('/'+route+'/'+day,res);else{ok=false;failed.push(route+' '+day)}}
       catch{ok=false;failed.push(route+' '+day)}
     }
     if(ok)await c.put(marker,new Response(version||'saved'));
   }
   if(e.data.manual)for(const client of await self.clients.matchAll())client.postMessage({type:'OFFLINE_SAVED',manual:true,failed});
 })());
});
