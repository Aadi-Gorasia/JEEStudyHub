// Small self-contained PDF writer. Only verified text is accepted by the planner.
const W=595,H=842;
const clean=s=>String(s??'').replace(/[−–—]/g,'-').replace(/[×]/g,' x ').replace(/[÷]/g,'/').replace(/[π]/g,'pi').replace(/[θ]/g,'theta').replace(/[^\x20-\x7e\n]/g,'?');
const esc=s=>clean(s).replace(/([\\()])/g,'\$1');
function lines(s,max) {
 const out=[];
 for(const para of clean(s).split('\n')) {
  let line='';
  for(const word of para.split(/\s+/)) {
   if(line && (line.length+word.length+1)>max){out.push(line);line='';}
   if(word.length>max){if(line){out.push(line);line='';} for(let i=0;i<word.length;i+=max)out.push(word.slice(i,i+max));}
   else line+=(line?' ':'')+word;
  }
  if(line)out.push(line);
 }
 return out.length?out:[''];
}
function text(s,x,y,size=11,font='F1',color='0.13 0.17 0.22') {
 return `BT /${font} ${size} Tf ${color} rg 1 0 0 1 ${x} ${y} Tm (${esc(s)}) Tj ET\n`;
}
function rect(x,y,w,h,color='0.78 0.81 0.84') {
 return `${color} RG 0.6 w ${x} ${y} ${w} ${h} re S\n`;
}
function backdrop() {
 let s='0.97 0.975 0.98 rg 0 0 595 842 re f\n0.86 0.88 0.90 rg\n';
 for(let x=24;x<575;x+=13)for(let y=24;y<815;y+=13)s+=`${x} ${y} 0.55 0.55 re f\n`;
 s+=rect(20,20,555,802,'0.28 0.36 0.45');
 return s;
}
function bg(n,day) {
 return '/BG Do\n'+text('JEE STUDY HUB',35,29,8)+text(`${day}  /  ${n}`,460,29,8);
}
// Diagram coordinates are bounded to a 1000 x 1000 source canvas.
function diagram(shapes,x,top,size){
 const px=n=>x+n*size/1000,py=n=>top-n*size/1000;
 let out=`0.15 0.20 0.25 RG 0.9 w\n`;
 for(const s of shapes){
  if(s.kind==='line')out+=`${px(s.a[0])} ${py(s.a[1])} m ${px(s.b[0])} ${py(s.b[1])} l S\n`;
  if(s.kind==='rect'){
   const l=Math.min(px(s.a[0]),px(s.b[0])),b=Math.min(py(s.a[1]),py(s.b[1]));
   out+=rect(l,b,Math.abs(px(s.a[0])-px(s.b[0])),Math.abs(py(s.a[1])-py(s.b[1])),'0.15 0.20 0.25');
  }
  if(s.kind==='circle'){
   const cx=px(s.center[0]),cy=py(s.center[1]),r=s.radius*size/1000,k=r*0.55228475;
   out+=`${cx+r} ${cy} m ${cx+r} ${cy+k} ${cx+k} ${cy+r} ${cx} ${cy+r} c ${cx-k} ${cy+r} ${cx-r} ${cy+k} ${cx-r} ${cy} c ${cx-r} ${cy-k} ${cx-k} ${cy-r} ${cx} ${cy-r} c ${cx+k} ${cy-r} ${cx+r} ${cy-k} ${cx+r} ${cy} c S\n`;
  }
  if(s.kind==='label')out+=text(s.text,px(s.at[0]),py(s.at[1]),8);
 }
 return out;
}
export function makePDF(p,answers=false) {
 const pages=[];
 let s=bg(1,p.day)+text(answers?'Answer reference':'Daily practice',45,690,30,'F2')+
  text(p.day,45,652,15)+text('Physics   /   Chemistry   /   Mathematics',45,615,12)+
  text(answers?'Verified answers only. Unverified entries are marked.':'Work in the space provided. Answers are in a separate file.',45,575,10);
 pages.push(s);
 if(answers) {
  let y=760,n=2; s=bg(n,p.day)+text('Answer reference',35,795,18,'F2');
  for(const [i,q] of p.questions.entries()) {
   const rows=lines(`${i+1}. ${q.answer || 'No verified answer available'}`,75);
   if(y-rows.length*14<60){pages.push(s);s=bg(++n,p.day);y=780;}
   for(const l of rows){s+=text(l,38,y,10);y-=14;} y-=7;
  }
  pages.push(s);
 } else {
  let n=2;
  for(const subject of ['Physics','Chemistry','Mathematics']) {
   const qs=p.questions.filter(q=>q.subject===subject);
   let y=0;
   for(const q of qs) {
    const ls=lines(q.text,76);
    const hasDiagram=Array.isArray(q.shapes)&&q.shapes.length>0;
    // Long questions get their own page and can span pages without truncation.
    let pos=0;
    while(pos<ls.length) {
     if(!y || y<(hasDiagram?360:220)) {
      if(y)pages.push(s);
      s=bg(n++,p.day)+text(subject,35,793,18,'F2');y=760;
     }
     const available=Math.min(40,Math.floor((y-(hasDiagram?330:170))/14));
     const part=ls.slice(pos,pos+available);
     const final=pos+part.length===ls.length;
     const dh=final&&hasDiagram?160:0;
     const work=final?Math.max(75,Math.min(130,(y-75)-part.length*14-35-dh)):45;
     const bottom=y-part.length*14-work-32-dh;
     s+=`1 1 1 rg 34 ${bottom} 527 ${y-bottom+12} re f\n`+rect(34,bottom,527,y-bottom+12);
     s+=text(`Q${p.questions.indexOf(q)+1}  |  ${q.kind}  |  ~${Math.ceil(q.seconds/60)} min`,44,y-3,9,'F2');
     let yy=y-20;
     for(const l of part){s+=text(l,44,yy,10);yy-=14;}
     if(dh)s+=diagram(q.shapes,50,yy-4,150);
     const source=lines(q.source,94)[0];s+=text(source,44,bottom+8,8);
     y=bottom-16;pos+=part.length;
    }
   }
   if(y)pages.push(s);
  }
 }
 const objects=['','<< /Type /Catalog /Pages 2 0 R >>','',
  '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
  '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>'];
 const background=backdrop();
 objects.push(`<< /Type /XObject /Subtype /Form /BBox [0 0 595 842] /Resources << >> /Length ${background.length} >>\nstream\n${background}endstream`);
 const refs=[];
 for(const page of pages) {
  const id=objects.length;refs.push(id+' 0 R');
  objects.push(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${W} ${H}] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> /XObject << /BG 5 0 R >> >> /Contents ${id+1} 0 R >>`);
  objects.push(`<< /Length ${page.length} >>\nstream\n${page}endstream`);
 }
 objects[2]=`<< /Type /Pages /Count ${refs.length} /Kids [${refs.join(' ')}] >>`;
 let out='%PDF-1.4\n',offsets=[0];
 for(let i=1;i<objects.length;i++){offsets.push(out.length);out+=`${i} 0 obj\n${objects[i]}\nendobj\n`;}
 const x=out.length;out+=`xref\n0 ${objects.length}\n0000000000 65535 f \n`;
 for(const o of offsets.slice(1))out+=String(o).padStart(10,'0')+' 00000 n \n';
 out+=`trailer\n<< /Size ${objects.length} /Root 1 0 R >>\nstartxref\n${x}\n%%EOF\n`;
 return new TextEncoder().encode(out);
}
