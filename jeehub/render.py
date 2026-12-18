"""Render a cover and four source question cards per page."""
from __future__ import annotations
import json
import pymupdf as fitz

NAVY=(.07,.13,.20); TEAL=(.05,.49,.45); INK=(.12,.18,.23); MUTED=(.36,.41,.45)
LINE=(.78,.83,.84); PAPER=(.96,.97,.96)
def text(page,x,y,s,size=10,color=INK,font="helv"):
    page.insert_text((x,y),str(s).encode("latin-1","replace").decode("latin-1"),fontsize=size,fontname=font,color=color)

def layout(questions):
    """Use full-width cards for single-column source pages."""
    result=[];page=1;slot=0;wide_before=None
    for q in questions:
        b=json.loads(q["box"]);wide=(b[2]-b[0])>.70
        capacity=4
        if slot and (wide!=wide_before or slot>=capacity):
            page+=1;slot=0
        x=18 if wide else 18+(slot%2)*281
        y=28+slot*199 if wide else 28+(slot//2)*399
        result.append({"page":page,"x":x,"y":y,"width":551 if wide else 270,
                       "height":190 if wide else 385})
        slot+=1;wide_before=wide
    return result

def render(path,day,questions,events):
    out=fitz.open()
    cover=out.new_page(width=595,height=842)
    cover.draw_rect(cover.rect,fill=PAPER,color=PAPER)
    cover.draw_rect(fitz.Rect(24,24,571,818),color=LINE,width=1)
    cover.draw_rect(fitz.Rect(25,25,570,184),fill=NAVY,color=NAVY)
    cover.draw_rect(fitz.Rect(25,25,32,184),fill=TEAL,color=TEAL)
    text(cover,48,55,"JEE STUDY HUB  /  DAILY PACKET",10,(.65,.90,.84),"hebo")
    text(cover,48,100,day.strftime("%A, %d %B %Y"),23,(1,1,1),"hebo")
    text(cover,48,139,f"{len(questions)} questions   |   {round(len(questions)*2.5)} min practice estimate",12,(.85,.92,.93))
    text(cover,45,218,"STUDY WINDOW",10,TEAL,"hebo")
    text(cover,45,240,"03:00 - 06:00 IST  |  Optional evening: up to 60 min",11)
    upcoming=[e for e in events if e["kind"]=="test" and e.get("subject")]
    text(cover,45,280,"UPCOMING TESTS",10,TEAL,"hebo")
    y=300
    for e in upcoming[:6]:
        text(cover,45,y,f'{e["day"]}  |  {e["subject"]}: {e["topic"]}'[:85],9)
        y+=17
    y=max(410,y+25)
    text(cover,45,y,"TODAY'S WORK",10,TEAL,"hebo");y+=19
    for subject in ("Physics","Chemistry","Mathematics"):
        qs=[q for q in questions if q["subject"]==subject]
        kinds={k:sum(q["kind"]==k for q in qs) for k in ("module","dpp","practice")}
        cover.draw_rect(fitz.Rect(43,y,551,y+65),color=LINE,fill=(1,1,1))
        text(cover,55,y+20,subject,13,INK,"hebo")
        text(cover,55,y+38,f'{len(qs)} questions  |  Module {kinds["module"]}  |  DPP {kinds["dpp"]}  |  Practice {kinds["practice"]}',9,MUTED)
        chapters=", ".join(dict.fromkeys(q.get("chapter") or "General revision" for q in qs))
        text(cover,55,y+53,chapters[:88],8,MUTED);y+=74
    text(cover,45,799,"Answers are kept separate. Source details are in the packet manifest.",8,MUTED)
    opened={}
    try:
        placements=layout(questions);last_page=0
        for i,(q,place) in enumerate(zip(questions,placements)):
            if place["page"]!=last_page:
                last_page=place["page"]
                page=out.new_page(width=595,height=842)
                text(page,20,18,f"JEE STUDY HUB  |  {day}  |  {last_page}",8,TEAL,"hebo")
            x,y,w,h=place["x"],place["y"],place["width"],place["height"]
            page.draw_rect(fitz.Rect(x,y,x+w,y+h),color=LINE,width=.8)
            text(page,x+8,y+15,f'{q["subject"]}  |  Q{i+1}',9,INK,"hebo")
            text(page,x+8,y+28,(q.get("chapter") or "General revision")[:43],8,MUTED)
            doc=opened.get(q["path"])
            if doc is None:
                doc=fitz.open(q["path"]);opened[q["path"]]=doc
            src=doc[q["page"]-1]; b=json.loads(q["box"]); r=src.rect
            clip=fitz.Rect(b[0]*r.width,b[1]*r.height,b[2]*r.width,b[3]*r.height)
            pix=src.get_pixmap(matrix=fitz.Matrix(2.3,2.3),clip=clip,alpha=False,annots=False)
            height=min(90 if h<300 else 215,(w-14)*clip.height/clip.width)
            page.insert_image(fitz.Rect(x+7,y+36,x+w-7,y+36+height),pixmap=pix,keep_proportion=True)
            text(page,x+8,y+50+height,"Working",8,TEAL,"hebo")
            for ly in range(int(y+65+height),int(y+h-8),18 if h<300 else 22):
                page.draw_line((x+8,ly),(x+w-8,ly),color=LINE,width=.35)
        out.save(str(path),garbage=3,deflate=True)
    finally:
        for d in opened.values():d.close()
        out.close()
