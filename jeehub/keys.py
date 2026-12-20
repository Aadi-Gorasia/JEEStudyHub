"""Generate a separate answer document using original printed key pages where verified."""
import re
from pathlib import Path
import pymupdf
from .store import HOME, atomic, connect
from .typography import pdf_text

def key_name(name):
    text=Path(name).stem.lower()
    text=re.sub(r"\b(?:answer\s*key|answers?|solutions?|solns?)\b","",text)
    return " ".join(re.findall(r"[a-z0-9]+",text))

def make(day,questions,resolve=True):
    from .solutions import locate
    db=connect()
    out=pymupdf.open()
    references=[]
    try:
        keys={}
        for r in db.execute("SELECT path,title FROM documents WHERE kind='key'"):
            keys.setdefault(key_name(r["title"]),[]).append(r["path"])
        for i,q in enumerate(questions,1):
            location=None
            try:location=locate(db,q) if resolve else None
            except (OSError,ValueError,RuntimeError):pass
            matching=keys.get(key_name(q["title"]),[])
            if location:
                section,key_page=location
                answer=f"Printed key p. {key_page}, {section}, source Q{q['number']}"
            elif len(matching)==1:answer="Possible key file: "+Path(matching[0]).name
            else:answer="Answer unverified"
            references.append((q,location))
            if (i-1)%20==0:
                page=out.new_page(width=595,height=842)
                page.draw_rect(pymupdf.Rect(0,0,595,95),fill=(.07,.13,.20),color=(.07,.13,.20))
                pdf_text(page,(35,38),"JEE STUDY HUB  /  ANSWERS",fontsize=11,color=(.65,.9,.84))
                pdf_text(page,(35,73),str(day),fontsize=20,color=(1,1,1))
            y=125+((i-1)%20)*31
            clean=lambda t:str(t).encode("latin-1","replace").decode("latin-1")
            pdf_text(page,(35,y),clean(f"Q{i}  |  {q['subject']}  |  {answer}")[:95],fontsize=10)
            pdf_text(page,(35,y+12),clean(f"{Path(q['path']).name} / p. {q['page']}, source Q{q['number']}")[:90],
                             fontsize=8,color=(.35,.4,.4))
        # Embed only verified original key pages, preserving mathematical notation.
        embedded=set()
        for q,location in references:
            if not location:continue
            _,n=location
            ident=(q["doc"],n)
            if ident in embedded:continue
            embedded.add(ident)
            with pymupdf.open(q["path"]) as source:
                out.insert_pdf(source,from_page=n-1,to_page=n-1)
        path=HOME/"Answer Keys"/(str(day)+".pdf")
        atomic(path,out.tobytes(garbage=3,deflate=True))
        return path
    finally:out.close();db.close()
