"""Question provenance, working-space estimates and a separate source index."""
import csv
import io
import json
import re
from functools import lru_cache
from pathlib import Path
import pymupdf
from .store import HOME, atomic, connect

def estimate(q):
    t=(q.get("text") or "").lower()
    t=re.sub(r"^\s*(?:q[.\s]*)?\d+[.)]?\s*","",t)
    chapter=(q.get("chapter") or "").lower()
    theory=bool(re.search(r"\b(define|state the|conjugate acid of|conjugate base of|which statement|meaning of|what is meant)\b",t))
    calculation=bool(re.search(r"\b(calculate|evaluate|find|determine|solve|value of|number of|pH of|summation|coefficient|expansion)\b",t,re.I))
    hard=bool(re.search(r"\b(integral|integration|differentiate|differential equation|locus|comprehension|maximum value|minimum value)\b",t))
    hard=hard or ("integration" in chapter and not theory)
    visual=bool(re.search(r"\b(fig(?:ure)?|diagram|graph|shown|circuit)\b",t))
    multi=bool(re.search(r"\b(multiple correct|one or more|is/are|are correct|correct options|consider the following)\b",t))
    numeric=bool(re.search(r"\d|[=+×]",t))
    if hard or len(t)>650:minutes,space,level=6.5,165,"Extended"
    elif visual and (calculation or multi or len(t)>300):minutes,space,level=5,140,"Multi-step"
    elif multi or visual or len(t)>380:minutes,space,level=4,115,"Multi-step"
    elif theory and not calculation:minutes,space,level=1.5,48,"Concept"
    elif calculation or (numeric and q.get("subject") in ("Mathematics","Physics")):minutes,space,level=3.5,95,"Calculation"
    elif not numeric and re.search(r"\b(is|are|which|what)\b",t) and len(t)<170:minutes,space,level=2,55,"Concept"
    else:minutes,space,level=2.5,75,"Standard"
    return {"minutes":minutes,"working":space,"level":level}

def section_headings(db,q,page):
    """OCR a title strip without splitting colored exercise banners into words."""
    import csv,os,shutil,subprocess
    db.execute("""CREATE TABLE IF NOT EXISTS source_sections(
      doc TEXT,page INTEGER,headings TEXT,PRIMARY KEY(doc,page))""")
    cached=db.execute("SELECT headings FROM source_sections WHERE doc=? AND page=?",
                      (q["doc"],page)).fetchone()
    if cached:return json.loads(cached[0])
    with pymupdf.open(q["path"]) as pdf:
        p=pdf[page-1];r=p.rect
        pix=p.get_pixmap(matrix=pymupdf.Matrix(2,2),
          clip=pymupdf.Rect(0,0,r.width,r.height*.30),alpha=False)
    exe=shutil.which("tesseract") or "/opt/homebrew/bin/tesseract"
    out=subprocess.run([exe,"stdin","stdout","--psm","6","tsv"],
        input=pix.tobytes("png"),capture_output=True,timeout=25,
        env={**os.environ,"OMP_THREAD_LIMIT":"1"})
    if out.returncode:raise RuntimeError("Exercise-heading OCR failed")
    lines={}
    for word in csv.DictReader(io.StringIO(out.stdout.decode(errors="replace")),delimiter="\t"):
        if not word.get("text","").strip():continue
        key=(word["block_num"],word["par_num"],word["line_num"])
        lines.setdefault(key,[]).append(word)
    heads=[]
    for words in lines.values():
        text=" ".join(w["text"] for w in words)
        y=min(int(w["top"]) for w in words)/(pix.height/.30)
        m=re.search(r"\bEXERCISE\s*[-#:]?\s*([1-4]|[SOJ]\s*[-–]\s*(?:III|IV|II|I|MAIN|ADVANCED))\b",text,re.I)
        if m:heads.append((y,"Exercise "+re.sub(r"\s+","",m[1]).upper()))
        m=re.search(r"\bIN[ -]?TEXT\s*[-#:]?\s*([1-4])\b",text,re.I)
        if m:heads.append((y,"In-text "+m[1]))
        m=re.search(r"\bJEE\s*(MAIN|ADVANCED)\s*(?:PYQ|20\d{2})\b",text,re.I)
        if m:heads.append((y,"JEE "+m[1].title()+" PYQ"))
    db.execute("INSERT OR REPLACE INTO source_sections VALUES(?,?,?)",
               (q["doc"],page,json.dumps(heads)));db.commit()
    return heads

def printed_label(db,q,cached_only=False):
    if q["kind"]!="module":return {"dpp":"DPP","book":"Reference book","practice":"Practice"}.get(q["kind"],q["kind"])
    for page in range(q["page"],max(0,q["page"]-8),-1):
        if page!=q["page"]:
            hint=db.execute("SELECT chapter FROM page_hints WHERE doc=? AND page=?",(q["doc"],page)).fetchone()
            current=db.execute("SELECT chapter FROM page_hints WHERE doc=? AND page=?",(q["doc"],q["page"])).fetchone()
            # Do not carry an exercise heading across an unverified chapter boundary.
            if not hint or not current or hint[0]!=q.get("chapter") or current[0]!=q.get("chapter"):break
        limit=json.loads(q["box"])[1] if page==q["page"] else 1
        if cached_only:
            exists=db.execute("SELECT 1 FROM sqlite_master WHERE name='source_sections'").fetchone()
            row=db.execute("SELECT headings FROM source_sections WHERE doc=? AND page=?",(q["doc"],page)).fetchone() if exists else None
            headings=json.loads(row[0]) if row else []
        else:headings=section_headings(db,q,page)
        hits=[(y,label) for y,label in headings if y<=limit+.005]
        if hits:return max(hits,key=lambda x:x[0])[1]
    return "Module - section unverified"

def annotate(questions,cached_only=False):
    db=connect()
    try:
        result=[]
        for q in questions:
            q=dict(q)
            q["source_label"]=printed_label(db,q,cached_only)
            q.update(estimate(q))
            result.append(q)
        return result
    finally:db.close()

def write(day,questions):
    """Write a PDF, CSV and JSON index with exact source pages and crop coordinates."""
    folder=HOME/"Sources"/str(day)
    folder.mkdir(parents=True,exist_ok=True)
    entries=[]
    for i,q in enumerate(questions,1):
        entries.append({"packet_question":i,"subject":q["subject"],"chapter":q.get("chapter"),
          "source_label":q.get("source_label") or q["kind"],"file":q["path"],
          "source_page":q["page"],"source_question":q["number"],"crop":json.loads(q["box"]),
          "minutes":q.get("minutes",estimate(q)["minutes"]),"sha256":q["doc"],
          "question_text":q.get("text",""),
          "render_mode":(q.get("typeset") or {}).get("mode","original"),
          "typeset_revision":(q.get("typeset") or {}).get("revision")})
    atomic(folder/"Sources.json",json.dumps(entries,ensure_ascii=False,indent=2).encode())
    out=io.StringIO();writer=csv.DictWriter(out,fieldnames=list(entries[0]) if entries else [])
    writer.writeheader();writer.writerows(entries);atomic(folder/"Sources.csv",out.getvalue().encode("utf-8"))
    import subprocess
    base=None
    try:
        from .transfer import TS
        status=json.loads(subprocess.run([TS,"status","--json"],capture_output=True,text=True,timeout=8,check=True).stdout)
        dns=status["Self"]["DNSName"].rstrip(".")
        if re.fullmatch(r"[a-zA-Z0-9.-]+\.ts\.net",dns):base="https://"+dns
    except (OSError,TypeError,KeyError,ValueError,subprocess.SubprocessError):pass
    from .typography import pdf_text
    pdf=pymupdf.open()
    for i,e in enumerate(entries):
        if i%10==0:
            p=pdf.new_page(width=595,height=842)
            p.draw_rect(pymupdf.Rect(0,0,595,82),fill=(.08,.16,.17),color=(.08,.16,.17))
            pdf_text(p,(30,35),"STUDY HUB / SOURCE INDEX",fontsize=12,color=(.72,.9,.83))
            pdf_text(p,(30,62),str(day),fontsize=19,color=(1,1,1))
        y=110+(i%10)*70
        clean=lambda s:str(s).encode("latin-1","replace").decode("latin-1")
        pdf_text(p,(30,y),clean(f'Q{e["packet_question"]}  |  {e["subject"]}  |  {e["source_label"]}')[:90],fontsize=11)
        pdf_text(p,(30,y+15),clean(Path(e["file"]).name)[:90],fontsize=9)
        pdf_text(p,(30,y+29),clean(f'Source page {e["source_page"]}, question {e["source_question"]}  |  {e["minutes"]} min estimate')[:90],fontsize=9)
        snippet=" ".join(e["question_text"].split())[:95]
        pdf_text(p,(30,y+43),clean(snippet),fontsize=8,color=(.3,.4,.4))
        if base:
            p.insert_link({"kind":pymupdf.LINK_URI,"from":pymupdf.Rect(28,y-12,560,y+47),
                           "uri":f'{base}/source/{day}/{i+1}#page={e["source_page"]}'})
        # Full paths and crop coordinates are also available in the CSV and JSON.
    if not entries:pdf.new_page()
    atomic(folder/"Sources.pdf",pdf.tobytes(garbage=3,deflate=True));pdf.close()
    return folder
