"""Variable-height question cards on a full-page dotted writing grid."""
import json
from functools import lru_cache
import pymupdf as fitz
from .sources import estimate
from .typography import pdf_text

NAVY=(.07,.13,.20); TEAL=(.05,.49,.45); INK=(.12,.18,.23); MUTED=(.36,.41,.41)
LINE=(.78,.83,.82); PAPER=(.97,.98,.97); DOT=(.81,.86,.84)
def text(page,x,y,s,size=10,color=INK,font="helv"):
    weight="Medium" if font=="hebo" else "Regular"
    pdf_text(page,(x,y),s,fontsize=size,color=color,weight=weight)

@lru_cache(maxsize=1)
def grid_png():
    """A high-resolution page grid, reused as a single PDF image."""
    import struct,zlib,math
    w,h=1190,1684
    rows=[]
    for y in range(h):
        row=bytearray(b"\xfb\xfc\xf9"*w)
        dy=(y-20+13)%26-13
        if abs(dy)<=1:
            for x in range(20,w,26):
                for dx in (-1,0,1):
                    if dx*dx+dy*dy<=2 and x+dx>=0:
                        j=(x+dx)*3;row[j:j+3]=b"\xcd\xd8\xd0"
        rows.append(b"\x00"+row)
    def chunk(kind,data):
        return struct.pack(">I",len(data))+kind+data+struct.pack(">I",zlib.crc32(kind+data)&0xffffffff)
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",w,h,8,2,0,0,0))+chunk(b"IDAT",zlib.compress(b"".join(rows),9))+chunk(b"IEND",b"")

def dots(page):
    page.insert_image(page.rect,stream=grid_png(),overlay=False)

@lru_cache(maxsize=2048)
def dimensions(path,page):
    with fitz.open(path) as doc:
        r=doc[page-1].rect
        return r.width,r.height

def card(q):
    from .typeset import checked_spec, measure, Unsafe
    spec=checked_spec(q)
    if spec:
        try:
            _,_,_,h=measure(spec,270)
            if not spec.get("diagram") and h<=300:
                return False,270,h,min(740,max(115,40+h+q.get("working",estimate(q)["working"])))
        except Unsafe:pass
        _,_,_,h=measure(spec,551)
        return True,551,h,min(740,max(115,40+h+q.get("working",estimate(q)["working"])))
    b=json.loads(q["box"]);sw,sh=dimensions(q["path"],q["page"])
    cw=max(1,(b[2]-b[0])*sw);ch=max(1,(b[3]-b[1])*sh)
    wide=(b[2]-b[0])>.70 or ch/cw>1.65
    width=551 if wide else 270
    image_h=min(255 if wide else 235,(width-16)*ch/cw)
    work=q.get("working",estimate(q)["working"])
    height=min(740,max(115,42+image_h+work))
    return wide,width,image_h,height

def layout(questions):
    result=[];page=1;y=31;count=0;i=0
    while i<len(questions):
        q=questions[i];wide,w,ih,h=card(q)
        group=[(q,wide,w,ih,h)]
        if not wide and i+1<len(questions):
            nxt=card(questions[i+1])
            if not nxt[0]:group.append((questions[i+1],*nxt))
        row_h=max(x[4] for x in group)
        if y+row_h>815 or count+len(group)>6:
            page+=1;y=31;count=0
        for col,(_,iswide,width,image_h,height) in enumerate(group):
            result.append({"page":page,"x":18 if iswide else 18+col*281,
              "y":round(y,2),"width":width,"height":round(row_h-6,2),
              "image_height":round(image_h,2)})
        y+=row_h;count+=len(group);i+=len(group)
    return result

def render(path,day,questions,events):
    out=fitz.open()
    cover=out.new_page(width=595,height=842);dots(cover)
    cover.draw_rect(fitz.Rect(24,24,571,818),color=LINE,width=1)
    cover.draw_rect(fitz.Rect(25,25,570,184),fill=NAVY,color=NAVY)
    text(cover,48,55,"JEE STUDY HUB / DAILY PACKET",10,(.65,.90,.84),"hebo")
    text(cover,48,100,day.strftime("%A, %d %B %Y"),23,(1,1,1),"hebo")
    minutes=sum(q.get("minutes",estimate(q)["minutes"]) for q in questions)
    text(cover,48,140,f"{len(questions)} questions  |  {minutes:g} min estimated",12,(.85,.92,.93))
    text(cover,45,218,"STUDY WINDOW",10,TEAL,"hebo")
    text(cover,45,240,"03:00 - 06:00 IST  |  Evening optional",11)
    text(cover,45,280,"UPCOMING TESTS",10,TEAL,"hebo")
    y=300
    for e in [e for e in events if e["kind"]=="test" and e.get("subject")][:6]:
        text(cover,45,y,f'{e["day"]}  |  {e["subject"]}: {e.get("topic") or ""}'[:85],9);y+=17
    y=max(410,y+25)
    text(cover,45,y,"TODAY'S WORK",10,TEAL,"hebo");y+=19
    for subject in ("Physics","Chemistry","Mathematics"):
        qs=[q for q in questions if q["subject"]==subject]
        kinds={k:sum(q["kind"]==k for q in qs) for k in ("module","dpp","practice","book")}
        cover.draw_rect(fitz.Rect(43,y,551,y+65),color=LINE)
        text(cover,55,y+20,subject,13,INK,"hebo")
        text(cover,55,y+38,f'{len(qs)} questions  |  Module {kinds["module"]}  |  DPP {kinds["dpp"]}  |  Book {kinds["book"]}',9,MUTED)
        text(cover,55,y+53,", ".join(dict.fromkeys(q.get("chapter") or "Revision" for q in qs))[:88],8,MUTED);y+=74
    text(cover,45,799,"Sources and answers are in separate files. Times are estimates.",8,MUTED)
    opened={}
    try:
        last=0
        for i,(q,p) in enumerate(zip(questions,layout(questions)),1):
            if p["page"]!=last:
                last=p["page"];page=out.new_page(width=595,height=842);dots(page)
                text(page,20,18,f"JEE STUDY HUB  |  {day}  |  {last}",8,TEAL,"hebo")
            x,y,w,h=p["x"],p["y"],p["width"],p["height"]
            page.draw_rect(fitz.Rect(x,y,x+w,y+h),color=LINE,width=.55)
            text(page,x+8,y+13,f'{q["subject"]}  |  Q{i}',9,INK,"hebo")
            label=q.get("source_label") or q["kind"]
            text(page,x+8,y+25,f'{label[:30]} | p.{q["page"]} Q{q["number"]} | {q.get("minutes",estimate(q)["minutes"]):g}m',8,TEAL)
            from .typeset import checked_spec,draw_spec
            spec=checked_spec(q)
            if spec:
                draw_spec(page,fitz.Rect(x,y+33,x+w,y+33+p["image_height"]+8),spec)
                continue
            if q["path"] not in opened:opened[q["path"]]=fitz.open(q["path"])
            src=opened[q["path"]][q["page"]-1];b=json.loads(q["box"]);r=src.rect
            clip=fitz.Rect(b[0]*r.width,b[1]*r.height,b[2]*r.width,b[3]*r.height)
            t=q.get("typeset") or {}
            from .typeset import revision,source_key
            if t.get("mode")=="vector" and t.get("revision")==revision(source_key(q),t.get("spec")):
                from .vectorfont import pixmap
                pix=pixmap(q,t["spec"])
            else:
                pix=src.get_pixmap(matrix=fitz.Matrix(2.3,2.3),clip=clip,alpha=False,annots=False)
            ih=p["image_height"]
            page.insert_image(fitz.Rect(x+8,y+33,x+w-8,y+33+ih),pixmap=pix,keep_proportion=True)
        out.save(str(path),garbage=3,deflate=True)
    finally:
        for d in opened.values():d.close()
        out.close()
