"""Index local PDFs incrementally. Every question retains its source coordinates."""
from __future__ import annotations
import json
import re
import subprocess
import tempfile
from pathlib import Path
from functools import lru_cache
import pymupdf
from .store import ARCHIVE, HOME, MODULES, STUDY, atomic, fingerprint, qid, sha
from .topics import SUBJECTS, kind_match, subject_match, topic_match

ROOT = Path(__file__).resolve().parent.parent
OCR = HOME / "bin/ocr"
LABEL = re.compile(r"^\s*(?:Q(?:uestion)?[.\s]*)?(\d{1,3})(?:[.)]\s+|\s+)(\S.*)", re.I)
KEY = re.compile(r"\b(answer\s*key|solutions?|hints|solved examples|illustrations?)\b", re.I)
CUE = re.compile(r"\b(which|what|find|calculate|determine|select|choose|given|if|value|number|equation|is|are|let|when|how|the)\b|\?|\([a-d]\)",re.I)

def pdf_lines(page):
    w,h=page.rect.width,page.rect.height
    out=[]
    for block in page.get_text("dict",sort=True)["blocks"]:
        for line in block.get("lines",[]):
            text="".join(s["text"] for s in line["spans"]).strip()
            if text:
                x0,y0,x1,y1=line["bbox"]
                out.append({"text":text,"box":[x0/w,y0/h,x1/w,y1/h],"confidence":1})
    return out

def image_lines(page,force_columns=False):
    """Read visible text locally, separating columns before OCR."""
    import csv, io, os, shutil
    executable=shutil.which("tesseract") or "/opt/homebrew/bin/tesseract"
    if not Path(executable).is_file():raise RuntimeError("Tesseract is required for scanned PDFs")
    rect=page.rect; w,h=rect.width,rect.height
    gray=page.get_pixmap(matrix=pymupdf.Matrix(.6,.6),colorspace=pymupdf.csGRAY,alpha=False)
    samples=gray.samples; gw,gh=gray.width,gray.height
    def density(a,b):
        total=dark=0
        for y in range(int(gh*.10),int(gh*.94),2):
            for x in range(int(gw*a),int(gw*b),2):
                total+=1
                if samples[y*gray.stride+x]<145:dark+=1
        return dark/max(1,total)
    center=density(.487,.513)
    split=force_columns or (center<.028 and density(.12,.42)>.025 and density(.58,.88)>.025)
    clips=[(0,0,.50,1),(.50,0,1,1)] if split else [(0,0,1,1)]
    env={**os.environ,"OMP_THREAD_LIMIT":"1"};out=[]
    for col,(x0,y0,x1,y1) in enumerate(clips):
        clip=pymupdf.Rect(x0*w,y0*h,x1*w,y1*h)
        pix=page.get_pixmap(matrix=pymupdf.Matrix(2.2,2.2),clip=clip,alpha=False)
        p=subprocess.run([executable,"stdin","stdout","--psm","4" if split else "3","tsv"],
           input=pix.tobytes("png"),capture_output=True,timeout=30,env=env)
        if p.returncode:raise RuntimeError("Local OCR failed")
        groups={}
        for word in csv.DictReader(io.StringIO(p.stdout.decode()),delimiter="\t"):
            try:
                if not word["text"].strip() or float(word["conf"])<0:continue
                key=(word["block_num"],word["par_num"],word["line_num"])
                x,y,ww,hh=map(int,(word["left"],word["top"],word["width"],word["height"]))
                groups.setdefault(key,[]).append((word["text"],x,y,x+ww,y+hh,float(word["conf"])/100))
            except (KeyError,ValueError):continue
        for words in groups.values():
            out.append({"text":" ".join(v[0] for v in words),"column":col if split else None,
              "box":[x0+min(v[1] for v in words)/pix.width*(x1-x0),
                     min(v[2] for v in words)/pix.height,
                     x0+max(v[3] for v in words)/pix.width*(x1-x0),
                     max(v[4] for v in words)/pix.height],
              "confidence":sum(v[5] for v in words)/len(words)})
    return sorted(out,key=lambda l:(l["box"][1],l["box"][0]))

def answer_page(lines):
    """Reject pages explicitly headed as answers or worked solutions."""
    for line in lines:
        if line["box"][1]>.20:continue
        t=line["text"].strip()
        if re.match(r"^(?:answer\s*key|answers|solutions|worked solutions|hints and solutions)(?:\s*[:#-]|\s*$)",t,re.I):
            return True
    return False

def regions(lines):
    """Find numbered stems in each column and stop before the next stem."""
    if not lines or answer_page(lines):return []
    # Some worksheets print each question number alone at the left edge and
    # place its stem on the same baseline several points to the right.
    paired=set();merged=[]
    for i,line in enumerate(lines):
        m=re.fullmatch(r"\s*(?:Q(?:uestion)?[.\s]*)?(\d{1,3})[.)]\s*",line["text"],re.I)
        if not m or line.get("confidence",1)<.55:continue
        candidates=[(j,nxt) for j,nxt in enumerate(lines) if j!=i
                    and j not in paired
                    and abs(nxt["box"][1]-line["box"][1])<.012
                    and line["box"][2]<=nxt["box"][0]<line["box"][2]+.10
                    and len(nxt["text"].strip())>=8]
        if not candidates:continue
        j,nxt=min(candidates,key=lambda item:item[1]["box"][0])
        paired.update((i,j))
        merged.append({"text":m[1]+". "+nxt["text"],
          "box":[line["box"][0],min(line["box"][1],nxt["box"][1]),
                 nxt["box"][2],max(line["box"][3],nxt["box"][3])],
          "confidence":min(line.get("confidence",1),nxt.get("confidence",1)),
          "column":nxt.get("column")})
    lines=[line for i,line in enumerate(lines) if i not in paired]+merged
    starts=[]
    for line in lines:
        m=LABEL.match(line["text"])
        if m and 0<int(m.group(1))<100 and line.get("confidence",1)>=.55 and len(m.group(2))>=8 and (not m.group(2)[0].isdigit() or line["text"].lstrip().lower().startswith("q")) and not re.match(r"^\(?[a-d]\)?[.\s]*$",m.group(2),re.I):
            starts.append((int(m.group(1)),line))
    if not starts:return []
    left=sum(x[1]["box"][0]<.47 for x in starts)
    right=len(starts)-left
    explicit=any(l.get("column") is not None for l in lines)
    columns=2 if explicit or (left>=2 and right>=2) else 1
    groups=[[] for _ in range(columns)]
    for n,l in starts:
        col=l.get("column") if explicit else int(columns==2 and l["box"][0]>=.47)
        groups[col or 0].append((n,l))
    results=[]
    for col,group in enumerate(groups):
        group.sort(key=lambda x:x[1]["box"][1])
        x0,x1=(.015,.49) if columns==2 and col==0 else ((.49,.99) if columns==2 else (.005,.995))
        for i,(n,line) in enumerate(group):
            y0=max(.015,line["box"][1]-.004)
            end=group[i+1][1]["box"][1]-.006 if i+1<len(group) else .955
            y1=min(end,.955)
            # Even low-confidence numbering and answer headings end a crop.
            for l in lines:
                lx,ly,_,_=l["box"]
                if not (x0<=lx<x1 and y0+.012<ly<y1):continue
                t=l["text"].strip()
                heading=re.match(r"^(?:answer\s*key|key|answers?|hints|explanations?)\b|^solutions?\s*(?:[:\-]|$|\d)",t,re.I)
                next_number=(lx<x0+.075 and re.match(r"^\d{1,3}[.)](?:\s|$)",t))
                key_row=re.match(r"^\d{1,3}[.)]\s*\([a-d]\)",t,re.I)
                if heading or next_number or key_row:y1=min(y1,ly-.006)
            if y1-y0<.012:continue
            content=[l for l in lines if x0<=l["box"][0]<x1 and y0<=l["box"][1]<y1]
            content.sort(key=lambda l:(l["box"][1],l["box"][0]))
            # For multiple-choice items, stop at the final option. This
            # excludes graphical answer-key bars immediately below the item.
            option_lines=[l for l in content if re.search(r"\([a-d]\)",l["text"],re.I)]
            labels=set(re.findall(r"\(([a-d])\)"," ".join(l["text"] for l in option_lines),re.I))
            d_lines=[l for l in option_lines if re.search(r"\(d\)",l["text"],re.I)]
            if len(labels)>=3 and d_lines:
                stop=max(l["box"][3] for l in d_lines)+.006
                content=[l for l in content if l["box"][1]<stop]
                y1=min(y1,stop)
            text=" ".join(l["text"] for l in content)
            stem=LABEL.match(line["text"]).group(2)
            options=len(re.findall(r"\([a-d]\)",text,re.I))
            strong=re.search(r"\b(which|what|find|calculate|determine|select|choose|given|how|value|number|equation|correct|following|equal|equals|then|is|are|draw|construct|sketch|write|derive|prove|explain|show|state|give|list|match|arrange)\b|\?",stem,re.I)
            if re.match(r"^\([a-d]\)",stem,re.I):continue
            if len(text)<24 or not (strong or options>=2) or KEY.match(stem.strip()):continue
            # End at the last recognized line plus a small margin.
            y1=min(y1,max((l["box"][3] for l in content),default=y1)+.008)
            if y1-y0>.32:continue
            if re.search(r"\s(?:\d{1,2})[.)]\s+[A-Z][a-z]{2,}",text[len(line["text"]):]):continue
            results.append((n,[x0,y0,x1,y1],text))
    return results

def register(db,path,subject,kind,title,sent=None,chapter=None,known_hash=None):
    path=Path(path)
    if not path.is_file() or path.suffix.lower()!=".pdf":return None
    h=known_hash or sha(path)
    db.execute("""INSERT INTO documents(hash,path,subject,kind,title,sent,chapter)
      VALUES(?,?,?,?,?,?,?) ON CONFLICT(hash) DO UPDATE SET
      path=CASE WHEN excluded.kind='module' THEN excluded.path ELSE documents.path END,
      subject=COALESCE(documents.subject,excluded.subject),
      chapter=COALESCE(documents.chapter,excluded.chapter)""",
      (h,str(path),subject,kind,title,sent,chapter))
    return h

@lru_cache(maxsize=512)
def cached_sha(path, size, mtime):
    return sha(path)

def running_header(lines,subject):
    """Only running headers can change a module chapter."""
    from .topics import TOPICS, ALIASES, normalize
    from difflib import SequenceMatcher
    best=(0,None)
    for line in lines:
        x,y,_,_=line["box"];text=line["text"]
        if y>.065 or x<.60 or len(text)>75:continue
        if re.match(r"^\s*\d+[.)]\s",text):continue
        text=re.sub(r"\d+[.,]\d+|\d+","",text)
        compact=re.sub(r"[^a-z]","",text.lower())
        if len(compact)<5:continue
        for topic in TOPICS.get(subject,[]):
            for name in [topic,*ALIASES.get(topic,[])]:
                target=re.sub(r"[^a-z]","",name.lower())
                score=SequenceMatcher(None,compact,target).ratio()
                if score>best[0]:best=(score,topic)
    return best[1] if best[0]>=.80 else None

def index_document(db,row,max_pages=12):
    from .store import lock
    try:
        with lock("document-"+row["hash"]):
            # Refresh the cursor after acquiring the per-document lock.
            fresh=db.execute("SELECT * FROM documents WHERE hash=?",(row["hash"],)).fetchone()
            return _index_document(db,fresh,max_pages)
    except RuntimeError as exc:
        if "already running" in str(exc):return 0
        raise

def _index_document(db,row,max_pages=12):
    path=Path(row["path"])
    if not path.is_file():
        db.execute("UPDATE documents SET state='missing',error=? WHERE hash=?",("Source file missing",row["hash"]))
        db.commit();return 0
    stat=path.stat()
    if cached_sha(str(path),stat.st_size,stat.st_mtime_ns)!=row["hash"]:
        db.execute("UPDATE documents SET state='changed',error=? WHERE hash=?",("Source hash changed",row["hash"]))
        db.commit();return 0
    processed=0
    with pymupdf.open(path) as pdf:
        chapter=row["chapter"]
        subject=row["subject"]
        title_chapter=topic_match(row["title"],subject or "")
        chapter=title_chapter or chapter
        cursor=row["cursor"]
        for page_no in range(cursor,min(len(pdf),cursor+max_pages)):
            page=pdf[page_no]; lines=pdf_lines(page)
            if (row["kind"]=="module" and not path.is_relative_to(MODULES)) or (sum(len(l["text"].strip()) for l in lines)<120 and row["kind"] in ("module","dpp","practice")) or (row["kind"] in ("dpp","practice") and page.get_images()):
                lines=image_lines(page)
            heading=" ".join(l["text"] for l in sorted(lines,key=lambda x:x["box"][1]) if l["box"][1]<.13)
            # Chapter changes are accepted only from the running header.
            header_topic=running_header(lines,subject or "") if row["kind"]=="module" else topic_match(heading,subject or "")
            if header_topic and not title_chapter:
                chapter=header_topic
            if row["kind"] in ("dpp","practice"):
                chapter=title_chapter or row["chapter"]
            hint=db.execute("SELECT chapter FROM page_hints WHERE doc=? AND page=?",(row["hash"],page_no+1)).fetchone()
            actual=hint[0] if hint else chapter
            printed_key=answer_page(lines)
            if printed_key and len(pdf)<=45 and title_chapter:
                # Chapter sheets place their printed key after the questions.
                db.execute("DELETE FROM questions WHERE doc=? AND page>=? AND id NOT IN (SELECT question FROM assigned)",
                           (row["hash"],page_no+1))
                db.execute("UPDATE documents SET cursor=?,pages=?,state='ready' WHERE hash=?",
                           (len(pdf),len(pdf),row["hash"]))
                db.commit()
                return processed+1
            key_heading=printed_key or any(KEY.match(l["text"].strip()) for l in lines if l["box"][1]<.13)
            if not key_heading and row["kind"] in ("module","dpp","practice"):
                for n,box,text in regions(lines):
                    q=qid(row["hash"],page_no+1,n)
                    db.execute("""INSERT INTO questions
                      (id,doc,page,number,box,text,fingerprint,chapter,evidence) VALUES(?,?,?,?,?,?,?,?,?)
                      ON CONFLICT(id) DO UPDATE SET text=excluded.text, fingerprint=excluded.fingerprint,
                      chapter=CASE WHEN questions.id IN (SELECT question FROM assigned) THEN questions.chapter ELSE excluded.chapter END""",
                      (q,row["hash"],page_no+1,n,json.dumps(box),text,fingerprint(text),actual,
                       "page hint" if hint else "document title" if title_chapter else "running header" if header_topic else "section context"))
                    db.execute("UPDATE assigned SET fingerprint=? WHERE question=? AND (fingerprint IS NULL OR fingerprint='')",(fingerprint(text),q))
            processed+=1
            db.execute("UPDATE documents SET cursor=?,pages=?,chapter=?,state=? WHERE hash=?",
                       (page_no+1,len(pdf),chapter,"ready" if page_no+1==len(pdf) else "indexing",row["hash"]))
            db.commit()
    return processed

def run_index(db, pages=80):
    done=0
    failed=set()
    while done<pages:
        rows=db.execute("""SELECT * FROM documents WHERE state IN ('new','indexing','error')
          AND kind IN ('module','dpp','practice') AND subject IS NOT NULL
          ORDER BY CASE kind WHEN 'dpp' THEN 0 WHEN 'practice' THEN 1 ELSE 2 END,
          sent DESC, title""").fetchall()
        rows=[r for r in rows if r["hash"] not in failed]
        if not rows:break
        progress=0
        for row in rows:
            if done>=pages:break
            try:
                n=index_document(db,row,min(24,pages-done))
                done+=n;progress+=n
                if not n:failed.add(row["hash"])
            except Exception as exc:
                failed.add(row["hash"])
                db.execute("UPDATE documents SET state='error',error=? WHERE hash=?",(str(exc)[:500],row["hash"]))
                db.commit()
        if not progress:break
    return done

def trim_rule(page,box):
    """Exclude wide blue answer-key rules below a question."""
    r=page.rect; x0,y0,x1,y1=box
    clip=pymupdf.Rect(x0*r.width,y0*r.height,x1*r.width,y1*r.height)
    pix=page.get_pixmap(matrix=pymupdf.Matrix(1,1),clip=clip,alpha=False,colorspace=pymupdf.csRGB)
    data=pix.samples;w,h=pix.width,pix.height
    for y in range(max(3,int(h*.30)),h):
        n=0
        for x in range(w):
            i=y*pix.stride+x*3
            red,green,blue=data[i:i+3]
            if blue>red*1.35 and blue>green*1.08 and blue>105:n+=1
        if n>w*.35:
            return [x0,y0,x1,max(y0+.015,y0+(y-2)/h*(y1-y0))]
    return box

def verify_question(db,row):
    """Check the visible page with local OCR before a question is published."""
    import json
    cached=db.execute("SELECT regions FROM verified_pages WHERE doc=? AND page=?",
                      (row["doc"],row["page"])).fetchone()
    if cached:
        found=json.loads(cached[0])
    else:
        with pymupdf.open(row["path"]) as pdf:
            found=regions(image_lines(pdf[row["page"]-1],row["kind"]=="module" and Path(row["path"]).is_relative_to(MODULES)))
        db.execute("INSERT OR REPLACE INTO verified_pages VALUES(?,?,?)",
                   (row["doc"],row["page"],json.dumps(found)))
        db.commit()
    b=json.loads(row["box"])
    candidates=[r for r in found if r[0]==row["number"] and abs(r[1][1]-b[1])<.055]
    if candidates:
        n,box,text=min(candidates,key=lambda r:abs(r[1][1]-b[1]))
    else:
        # Tesseract sometimes drops tiny standalone numerals from a worksheet
        # even while independently reading the complete question stem.
        from difflib import SequenceMatcher
        import string
        with pymupdf.open(row["path"]) as pdf:
            lines=image_lines(pdf[row["page"]-1],row["kind"]=="module" and Path(row["path"]).is_relative_to(MODULES))
        normalize=lambda t:"".join(ch.lower() for ch in t if ch.isalnum())
        source=normalize(re.split(r"\s*\([A-Da-d]\)",row["text"],1)[0])
        matches=[]
        for line in lines:
            if abs(line["box"][1]-b[1])>.015 or line["box"][0]>b[0]+.14:continue
            visible=normalize(line["text"])
            score=SequenceMatcher(None,source,visible,autojunk=False).ratio()
            if len(visible)>=24 and score>=.82:matches.append((score,line))
        if not matches:return None
        _,line=max(matches,key=lambda x:x[0])
        box=b;text=row["text"]
    with pymupdf.open(row["path"]) as pdf:
        box=trim_rule(pdf[row["page"]-1],box)
    return {**dict(row),"box":json.dumps(box),"text":text,"fingerprint":fingerprint(text)}

def hydrate_chapter(db,chapter,subject,goal=35,max_pages=100):
    """Index visible question stems on relevant pages, including scan-only questions."""
    rows=db.execute("""SELECT q.doc,q.page,d.path,d.kind,count(*) n
      FROM questions q JOIN documents d ON d.hash=q.doc
      WHERE q.chapter=? AND d.subject=? AND d.state IN ('ready','indexing','catalogued')
      AND d.kind IN ('module','dpp','practice')
      AND NOT EXISTS (SELECT 1 FROM assigned a WHERE a.question=q.id
        OR (q.fingerprint<>'' AND a.fingerprint=q.fingerprint))
      GROUP BY q.doc,q.page ORDER BY CASE d.kind WHEN 'dpp' THEN 0 WHEN 'practice' THEN 1 ELSE 2 END,
      CASE WHEN EXISTS(SELECT 1 FROM verified_pages v WHERE v.doc=q.doc AND v.page=q.page)
      THEN 1 ELSE 0 END,n DESC,q.page
      LIMIT ?""",(chapter,subject,max_pages)).fetchall()
    usable=0
    for row in rows:
        cached=db.execute("SELECT regions FROM verified_pages WHERE doc=? AND page=?",
                          (row["doc"],row["page"])).fetchone()
        if cached:found=json.loads(cached[0])
        else:
            with pymupdf.open(row["path"]) as pdf:found=regions(image_lines(pdf[row["page"]-1],row["kind"]=="module" and Path(row["path"]).is_relative_to(MODULES)))
            db.execute("INSERT OR REPLACE INTO verified_pages VALUES(?,?,?)",
                       (row["doc"],row["page"],json.dumps(found)))
        for number,box,text in found:
            ident=qid(row["doc"],row["page"],number)
            fp=fingerprint(text)
            db.execute("""INSERT INTO questions VALUES(?,?,?,?,?,?,?,?,?)
              ON CONFLICT(id) DO UPDATE SET box=excluded.box,text=excluded.text,
              fingerprint=excluded.fingerprint,chapter=excluded.chapter WHERE questions.id NOT IN (SELECT question FROM assigned)""",
              (ident,row["doc"],row["page"],number,json.dumps(box),text,fp,chapter,"visible OCR"))
            if not db.execute("SELECT 1 FROM assigned WHERE question=? OR (fingerprint=? AND ?<>'')",
                              (ident,fp,fp)).fetchone():usable+=1
        db.commit()
        if usable>=goal:break
    return usable

def discover(db):
    """Register new or changed local modules without modifying the originals."""
    from .topics import subject_match
    count=0
    if not MODULES.exists():return count
    for path in MODULES.rglob("*.pdf"):
        subject=subject_match(str(path))
        if not subject:continue
        known=db.execute("SELECT hash FROM documents WHERE path=?",(str(path),)).fetchone()
        stat=path.stat()
        marker=f"file:{path}"
        stamp=[stat.st_size,stat.st_mtime_ns]
        from .store import setting
        if known and setting(db,marker)==stamp:continue
        h=register(db,path,subject,"module",path.name)
        from .store import put_setting
        put_setting(db,marker,stamp)
        if not known or known[0]!=h:count+=1
    db.commit()
    return count

def materials(db,query=""):
    rows=db.execute("""SELECT hash,title,subject,kind,chapter,state,cursor,pages,error
       FROM documents WHERE title LIKE ? ORDER BY
       CASE WHEN state IN ('error','missing','changed') THEN 0
       WHEN subject IS NULL OR kind='other' THEN 1 ELSE 2 END,title LIMIT 150""",
       ("%"+query[:100]+"%",)).fetchall()
    result=[dict(r) for r in rows]
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='library_files'").fetchone():
        extra=db.execute("""SELECT l.path,l.subject,l.kind,l.chapter FROM library_files l
          WHERE l.kind='other' AND l.path NOT IN (SELECT path FROM documents)
          AND l.path LIKE ? ORDER BY l.path LIMIT 150""",("%"+query[:100]+"%",)).fetchall()
        for r in extra:
            result.append({"hash":None,"path":r["path"],"title":Path(r["path"]).name,
              "subject":r["subject"],"kind":r["kind"],"chapter":r["chapter"],
              "state":"catalogued","cursor":0,"pages":0,"error":"Not assigned automatically"})
    return result[:150]

def classify(db,data):
    from .topics import SUBJECTS,TOPICS
    subject=data.get("subject")
    kind=data.get("kind")
    chapter=data.get("chapter") or None
    if subject not in SUBJECTS or kind not in ("module","dpp","practice","notes","key","timetable","other"):
        raise ValueError("Invalid material classification")
    if chapter and chapter not in TOPICS.get(subject,[]):raise ValueError("Unknown chapter")
    row=db.execute("SELECT * FROM documents WHERE hash=?",(data.get("hash"),)).fetchone()
    if not row and data.get("path"):
        known=db.execute("SELECT path FROM library_files WHERE path=?",(data["path"],)).fetchone()
        if not known:raise ValueError("Material not found")
        path=Path(known[0])
        h=register(db,path,subject,kind,path.name,chapter=chapter)
        row=db.execute("SELECT * FROM documents WHERE hash=?",(h,)).fetchone()
    if not row:raise ValueError("Material not found")
    db.execute("UPDATE documents SET subject=?,kind=?,chapter=?,cursor=0,state='new',error=NULL WHERE hash=?",
               (subject,kind,chapter,row["hash"]))
    db.commit()

def visible_chapter(db,row):
    """Read only the running header, avoiding topic words in question stems."""
    if row["kind"]!="module":return None
    db.execute("""CREATE TABLE IF NOT EXISTS visible_chapters(
      doc TEXT,page INTEGER,chapter TEXT,PRIMARY KEY(doc,page))""")
    cached=db.execute("SELECT chapter FROM visible_chapters WHERE doc=? AND page=?",
                      (row["doc"],row["page"])).fetchone()
    if cached:return cached[0]
    import subprocess,os,shutil
    from .topics import topic_match
    with pymupdf.open(row["path"]) as pdf:
        page=pdf[row["page"]-1];r=page.rect
        pix=page.get_pixmap(matrix=pymupdf.Matrix(2,2),
              clip=pymupdf.Rect(0,0,r.width,r.height*.09),alpha=False)
    exe=shutil.which("tesseract") or "/opt/homebrew/bin/tesseract"
    out=subprocess.run([exe,"stdin","stdout","--psm","6"],input=pix.tobytes("png"),
          capture_output=True,timeout=25,env={**os.environ,"OMP_THREAD_LIMIT":"1"})
    if out.returncode:raise RuntimeError("Running-header OCR failed")
    header=out.stdout.decode(errors="replace")
    chapter=topic_match(header,row["subject"] if "subject" in row.keys() else "")
    db.execute("INSERT OR REPLACE INTO visible_chapters VALUES(?,?,?)",
               (row["doc"],row["page"],chapter));db.commit()
    return chapter
