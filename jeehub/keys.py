"""Separate source-answer references without inventing solutions."""
import re
from pathlib import Path
import pymupdf
from .store import HOME, atomic, connect

def key_name(name):
    text=Path(name).stem.lower()
    text=re.sub(r"\b(?:answer\s*key|answers?|solutions?|solns?)\b","",text)
    return " ".join(re.findall(r"[a-z0-9]+",text))

def make(day,questions):
    db=connect()
    try:
        keys={}
        for r in db.execute("SELECT path,title FROM documents WHERE kind='key'"):
            keys.setdefault(key_name(r["title"]),[]).append(r["path"])
    finally:db.close()
    out=pymupdf.open();page=None;y=800
    for i,q in enumerate(questions,1):
        if y>755:
            page=out.new_page(width=595,height=842)
            page.draw_rect(pymupdf.Rect(0,0,595,95),fill=(.07,.13,.20),color=(.07,.13,.20))
            page.insert_text((35,38),"JEE STUDY HUB  /  ANSWER REFERENCES",fontsize=11,color=(.65,.9,.84))
            page.insert_text((35,73),str(day),fontsize=20,color=(1,1,1));y=125
        matching=keys.get(key_name(q["title"]),[])
        answer="Key file: "+Path(matching[0]).name if len(matching)==1 else "Answer unverified"
        title=Path(q["path"]).name.encode("latin-1","replace").decode("latin-1")[:58]
        page.insert_text((35,y),f'Q{i}  |  {q["subject"]}  |  {answer}'.encode("latin-1","replace").decode("latin-1")[:95],fontsize=10)
        page.insert_text((35,y+12),f'{title}  /  p. {q["page"]}, source Q{q["number"]}',fontsize=8,color=(.35,.4,.4))
        y+=31
    path=HOME/"Answer Keys"/(str(day)+".pdf")
    atomic(path,out.tobytes(garbage=3,deflate=True));out.close()
    return path
