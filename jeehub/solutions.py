"""Locate printed answer pages by exercise and question number. Preserve the original page."""
import json
import re
from pathlib import Path
import pymupdf

SECTION=re.compile(r"\bEXERCISE\s*#?\s*([SOJ])\s*[-–]\s*(III|II|IV|I|1|MAIN|ADVANCED)\b",re.I)
ROMAN={"1":"I"}
def sections(text):
    return [(m.start(),m[1].upper()+"-"+ROMAN.get(m[2].upper(),m[2].upper())) for m in SECTION.finditer(text)]

def page_text(db,path,doc,page):
    from .indexer import image_lines
    db.execute("""CREATE TABLE IF NOT EXISTS source_ocr(
      doc TEXT,page INTEGER,text TEXT,PRIMARY KEY(doc,page))""")
    cached=db.execute("SELECT text FROM source_ocr WHERE doc=? AND page=?",(doc,page)).fetchone()
    if cached:return cached[0]
    with pymupdf.open(path) as pdf:
        lines=image_lines(pdf[page-1])
    text="\n".join(l["text"] for l in lines)
    db.execute("INSERT OR REPLACE INTO source_ocr VALUES(?,?,?)",(doc,page,text))
    db.commit()
    return text

def answer_locations(db,path,doc):
    db.execute("""CREATE TABLE IF NOT EXISTS answer_locations(
      doc TEXT,section TEXT,number INTEGER,page INTEGER,PRIMARY KEY(doc,section,number))""")
    db.execute("""CREATE TABLE IF NOT EXISTS answer_scan(doc TEXT PRIMARY KEY)""")
    if db.execute("SELECT 1 FROM answer_scan WHERE doc=?",(doc,)).fetchone():return
    with pymupdf.open(path) as pdf:
        # Only inspect the end of short chapter sheets. Large books need explicit indexing.
        if len(pdf)>45:
            db.execute("INSERT OR IGNORE INTO answer_scan VALUES(?)",(doc,));db.commit();return
        length=len(pdf)
    active=False
    section=None
    for page in range(max(1,length-9),length+1):
        text=page_text(db,path,doc,page)
        if re.search(r"\bANSWER\s*KEY\b",text,re.I):active=True
        if not active:continue
        markers=sections(text)
        if markers:
            section=markers[0][1]
            # Process each section separately, including continuation at the top.
            pieces=[(s,text[pos:markers[i+1][0] if i+1<len(markers) else len(text)])
                    for i,(pos,s) in enumerate(markers)]
        else:pieces=[(section,text)]
        for sec,chunk in pieces:
            if not sec:continue
            for n in re.findall(r"\bQ(?:ue)?[.\s]*(\d{1,3})\b",chunk,re.I):
                if 1<=int(n)<=99:
                    db.execute("INSERT OR IGNORE INTO answer_locations VALUES(?,?,?,?)",(doc,sec,int(n),page))
        if markers:section=markers[-1][1]
    db.execute("INSERT OR IGNORE INTO answer_scan VALUES(?)",(doc,));db.commit()

def locate(db,q):
    path=Path(q["path"])
    # Chapter-sized printed modules are the only sources supported by this resolver.
    with pymupdf.open(path) as pdf:
        if len(pdf)>45:return None
    answer_locations(db,path,q["doc"])
    for page in range(q["page"],max(0,q["page"]-12),-1):
        text=page_text(db,path,q["doc"],page)
        found=sections(text)
        if found:
            if len(found)!=1:return None
            if page==q["page"] and found[0][0]>0:
                before=text[:found[0][0]]
                if re.search(r"\bQ[.\s]*"+str(q["number"])+r"\b",before,re.I):return None
            section=found[-1][1]
            row=db.execute("SELECT page FROM answer_locations WHERE doc=? AND section=? AND number=?",
                           (q["doc"],section,q["number"])).fetchone()
            return (section,row[0]) if row else None
    return None
