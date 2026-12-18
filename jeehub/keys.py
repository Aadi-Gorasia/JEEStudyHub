"""Separate answer-reference sheets. Never invent an answer."""
import re
from functools import lru_cache
from pathlib import Path
import pymupdf
from .store import HOME, atomic

@lru_cache(maxsize=64)
def explicit_keys(path):
    """Only accept a clearly headed, numbered answer table."""
    found={}
    try:
        with pymupdf.open(path) as pdf:
            for i,page in enumerate(pdf):
                text=page.get_text(sort=True)
                if not re.search(r"\banswer\s+key\b",text[:250],re.I):continue
                pairs=re.findall(r"\b(\d{1,3})[.)]\s*\(([a-d])\)",text,re.I)
                if len(pairs)<5:continue
                for n,a in pairs:
                    found.setdefault(int(n),[]).append((a.lower(),i+1))
    except (OSError,ValueError):pass
    return found

def make(day,questions):
    out=pymupdf.open()
    page=None;y=800
    for i,q in enumerate(questions,1):
        if y>755:
            page=out.new_page(width=595,height=842)
            page.draw_rect(pymupdf.Rect(0,0,595,95),fill=(.07,.13,.20),color=(.07,.13,.20))
            page.insert_text((35,38),"JEE STUDY HUB  /  ANSWER REFERENCES",fontsize=11,color=(.65,.9,.84))
            page.insert_text((35,73),str(day),fontsize=20,color=(1,1,1));y=125
        # Numbering can restart in each exercise. Avoid inferring an answer
        # when the source does not establish an unambiguous mapping.
        entries=explicit_keys(q["path"]).get(q["number"],[])
        answer="Unverified"
        if len(entries)==1 and entries[0][1]==q["page"]:
            answer="("+entries[0][0]+") · source p. "+str(entries[0][1])
        title=Path(q["path"]).name.encode("latin-1","replace").decode("latin-1")[:58]
        page.insert_text((35,y),f'Q{i}  |  {q["subject"]}  |  {answer}'.encode("latin-1","replace").decode("latin-1"),fontsize=10)
        page.insert_text((35,y+12),f'{title}  /  p. {q["page"]}, source Q{q["number"]}',fontsize=8,color=(.35,.4,.4))
        y+=31
    path=HOME/"Answer Keys"/(str(day)+".pdf")
    atomic(path,out.tobytes(garbage=3,deflate=True));out.close()
    return path
