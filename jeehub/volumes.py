"""Index chapter ranges in large local volumes without treating books as modules.

Book questions are available only after the primary-source exhaustion check.
Unmapped or unfinished primary volumes keep that check closed.
"""
import json
import re
import subprocess
from pathlib import Path
import pymupdf
from .topics import topic_match, normalize, question_topic
from .store import STUDY, qid, fingerprint

BOOKS=re.compile(r"physics galaxy|anurag mishra|b\.?\s*m\.?\s*sharma|fundamentals of physics|"
                 r"n\.?\s*a[wv]asthi|n\.?\s*awathi|v\.?\s*k\.?\s*jaiswal|"
                 r"chauhan|vikas.?gupta|advanced problem in mathematics|blackbook|"
                 r"cengage|general[ _-]chemistry|chemistry.lr|srg allen|organic chem",re.I)
EXCLUDE=re.compile(r"solution|answer|ans.key|soln|manual|race|assignment|revision",re.I)
VOLUME=re.compile(r"(?:physics|maths|chemistry|mathematics|ioc|oc|pc)[ -]*module|"
                  r"(?:allen|nurture|enthuse).*module|module[ _-]*\d",re.I)
DPP=re.compile(r"\bdpp\b",re.I)

def volume_kind(path):
    name=path.name
    if EXCLUDE.search(name):return None
    if DPP.search(name):return "dpp"
    if VOLUME.search(name) and re.search(r"\d|allen|module",name,re.I):return "module"
    if any(x in str(path.parent).lower() for x in
           ("module allen","modules allen","nurture modules","enthuse modules")):return "module"
    if BOOKS.search(str(path)):return "book"
    return None

def schema(db):
    db.executescript("""
      CREATE TABLE IF NOT EXISTS volume_scan(
        doc TEXT PRIMARY KEY,cursor INTEGER NOT NULL DEFAULT 0,pages INTEGER NOT NULL,
        complete INTEGER NOT NULL DEFAULT 0,uncertain INTEGER NOT NULL DEFAULT 0);
      CREATE TABLE IF NOT EXISTS volume_pages(
        doc TEXT NOT NULL,page INTEGER NOT NULL,chapter TEXT NOT NULL,evidence TEXT NOT NULL,
        PRIMARY KEY(doc,page));
      CREATE TABLE IF NOT EXISTS volume_unmapped(
        doc TEXT NOT NULL,page INTEGER NOT NULL,PRIMARY KEY(doc,page));
      CREATE TABLE IF NOT EXISTS volume_toc(
        doc TEXT PRIMARY KEY,text TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS volume_toc_attempt(
        doc TEXT NOT NULL,chapter TEXT NOT NULL,PRIMARY KEY(doc,chapter));
      CREATE TABLE IF NOT EXISTS volume_roles(
        doc TEXT NOT NULL,page INTEGER NOT NULL,role TEXT NOT NULL,PRIMARY KEY(doc,page));
      CREATE TABLE IF NOT EXISTS volume_ambiguous(
        doc TEXT NOT NULL,page INTEGER NOT NULL,chapter TEXT NOT NULL,PRIMARY KEY(doc,page,chapter));
      CREATE TABLE IF NOT EXISTS volume_checked(
        doc TEXT NOT NULL,page INTEGER NOT NULL,chapter TEXT NOT NULL,
        PRIMARY KEY(doc,page,chapter));
    """)

def title_topics(title,subject):
    from .topics import TOPICS,ALIASES
    text=normalize(title)
    return [topic for topic in TOPICS.get(subject,[]) if any(
        re.search(r"\b"+re.escape(normalize(name))+r"\b",text)
        for name in [topic,*ALIASES.get(topic,[])])]

def map_single_chapter_volumes(db):
    """A chapter-named module or DPP can be mapped without scanning its headers."""
    for r in db.execute("""SELECT d.hash,d.title,d.subject,v.pages FROM volume_scan v
       JOIN documents d ON d.hash=v.doc WHERE d.kind IN ('module','dpp') AND v.complete=0""").fetchall():
        topics=title_topics(r["title"],r["subject"])
        if len(topics)!=1:continue
        chapter=topics[0]
        db.executemany("INSERT OR REPLACE INTO volume_pages VALUES(?,?,?,?)",
            ((r["hash"],n,chapter,"Chapter in volume title") for n in range(1,r["pages"]+1)))
        db.execute("DELETE FROM volume_unmapped WHERE doc=?",(r["hash"],))
        db.execute("UPDATE volume_scan SET cursor=pages,complete=1,uncertain=0 WHERE doc=?",(r["hash"],))
    db.commit()

def discover(db):
    """Register broad volumes, preserving existing chapter sheets and keys."""
    from .indexer import register
    from .store import setting,put_setting
    schema(db)
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='library_files'").fetchone():return 0
    count=0
    for r in db.execute("SELECT path,subject FROM library_files WHERE kind='other'").fetchall():
        p=Path(r["path"]);kind=volume_kind(p)
        if not kind or not p.is_file():continue
        if db.execute("SELECT 1 FROM documents WHERE path=?",(str(p),)).fetchone():continue
        # Hashing large books is done once per file.
        marker="volume-file:"+str(p)
        st=p.stat();stamp=[st.st_size,st.st_mtime_ns]
        if setting(db,marker)==stamp:continue
        with pymupdf.open(p) as pdf:
            pages=len(pdf);toc=pdf.get_toc()
        from .store import sha
        h=sha(p)
        if db.execute("SELECT 1 FROM documents WHERE hash=?",(h,)).fetchone():
            put_setting(db,marker,stamp);continue
        h=register(db,p,r["subject"],kind,p.name,known_hash=h)
        existing=db.execute("SELECT kind FROM documents WHERE hash=?",(h,)).fetchone()
        if existing[0] not in (kind,"other"):
            put_setting(db,marker,stamp);continue
        db.execute("UPDATE documents SET kind=?,chapter=NULL,pages=?,state='catalogued' WHERE hash=?",
                   (kind,pages,h))
        db.execute("INSERT OR IGNORE INTO volume_scan(doc,pages) VALUES(?,?)",(h,pages))
        # Chapter-level bookmarks delimit ranges. Unknown headings end the preceding range.
        roots=[(title,page) for level,title,page in toc if level==1 and 1<=page<=pages]
        roots.sort(key=lambda x:x[1])
        mapped=0
        for i,(title,start) in enumerate(roots):
            chapter=topic_match(title,r["subject"])
            if not chapter:continue
            end=roots[i+1][1]-1 if i+1<len(roots) else pages
            if end<start:continue
            db.executemany("INSERT OR IGNORE INTO volume_pages VALUES(?,?,?,?)",
                ((h,n,chapter,"PDF chapter bookmark") for n in range(start,end+1)))
            mapped+=end-start+1
        # Unbookmarked pages are scanned incrementally, including volumes with partial bookmarks.
        db.execute("UPDATE volume_scan SET cursor=0,complete=0,uncertain=0 WHERE doc=?",(h,))
        put_setting(db,marker,stamp);count+=1
    # Chapter-specific extracts of named reference books are supplementary too.
    for r in db.execute("""SELECT * FROM documents WHERE kind IN ('other','practice')
      AND subject IS NOT NULL""").fetchall():
        name=r["title"]
        if EXCLUDE.search(name) or not BOOKS.search(name) or DPP.search(name):continue
        chapter=topic_match(name,r["subject"])
        if not chapter:continue
        with pymupdf.open(r["path"]) as pdf:pages=len(pdf)
        db.execute("UPDATE documents SET kind='book',state='catalogued',chapter=?,pages=? WHERE hash=?",
                   (chapter,pages,r["hash"]))
        db.execute("INSERT OR REPLACE INTO volume_scan VALUES(?,?,?,1,0)",(r["hash"],pages,pages))
        db.executemany("INSERT OR IGNORE INTO volume_pages VALUES(?,?,?,?)",
             ((r["hash"],n,chapter,"Chapter-specific book extract") for n in range(1,pages+1)))
        count+=1
    # Numbered or mixed-chapter DPPs need page-level chapter mapping.
    for r in db.execute("""SELECT * FROM documents WHERE kind='dpp' AND chapter IS NULL
      AND subject IS NOT NULL AND state<>'catalogued'""").fetchall():
        with pymupdf.open(r["path"]) as pdf:pages=len(pdf)
        db.execute("UPDATE documents SET state='catalogued',pages=? WHERE hash=?",(pages,r["hash"]))
        db.execute("INSERT OR IGNORE INTO volume_scan(doc,pages) VALUES(?,?)",(r["hash"],pages))
    db.commit()
    map_single_chapter_volumes(db)
    return count

def header_text(page,subject=None):
    rect=page.rect;clip=pymupdf.Rect(0,0,rect.width,rect.height*.24)
    text=page.get_text(clip=clip).strip()
    if subject:
        for line in text.splitlines():
            if len(line)<85 and topic_match(line,subject):return line
    elif len(re.findall(r"[A-Za-z]{3,}",text))>=3:return text
    import shutil,os
    executable=shutil.which("tesseract") or "/opt/homebrew/bin/tesseract"
    pix=page.get_pixmap(matrix=pymupdf.Matrix(1.7,1.7),clip=clip,alpha=False)
    p=subprocess.run([executable,"stdin","stdout","--psm","6"],input=pix.tobytes("png"),
                     capture_output=True,timeout=20,env={**os.environ,"OMP_THREAD_LIMIT":"1"})
    if p.returncode:raise RuntimeError("Header OCR failed")
    text=p.stdout.decode(errors="replace")
    if subject:
        for line in text.splitlines():
            if len(line)<85 and not re.search(r"\b(find|which|what|given|calculate|determine)\b",line,re.I) and topic_match(line,subject):
                return line
        return ""
    return text

def scan(db,budget=120):
    """Scan headers in round-robin batches. Keep ambiguous question pages for review."""
    from .indexer import image_lines,regions
    from .store import setting,put_setting
    schema(db);done=0
    if not setting(db,"volume_scan_v2",False):
        # Earlier scans counted every front-matter page as uncertain.
        db.execute("UPDATE volume_scan SET cursor=0,complete=0,uncertain=0")
        db.execute("DELETE FROM volume_unmapped")
        put_setting(db,"volume_scan_v2",True)
    rows=db.execute("""SELECT v.*,d.path,d.subject,d.kind FROM volume_scan v
       JOIN documents d ON d.hash=v.doc WHERE v.complete=0
       ORDER BY v.cursor,CASE d.kind WHEN 'module' THEN 0 WHEN 'dpp' THEN 1 ELSE 2 END,d.title""").fetchall()
    for r in rows:
        if done>=budget:break
        try:
            with pymupdf.open(r["path"]) as pdf:
                n=r["cursor"];work=0;limit=min(2,budget-done)
                while n<r["pages"] and work<limit:
                    n+=1
                    if db.execute("SELECT 1 FROM volume_pages WHERE doc=? AND page=?",(r["doc"],n)).fetchone():
                        continue
                    if not db.execute("SELECT 1 FROM volume_pages WHERE doc=? AND page=?",(r["doc"],n)).fetchone():
                        header=header_text(pdf[n-1],r["subject"])
                        chapter=topic_match(header,r["subject"]) if len(header)<200 else None
                        if chapter:
                            db.execute("INSERT OR IGNORE INTO volume_pages VALUES(?,?,?,?)",
                                       (r["doc"],n,chapter,"Visible running header"))
                        elif r["kind"] in ("module","dpp"):
                            # Front matter and theory pages do not themselves create uncertainty.
                            lines=image_lines(pdf[n-1])
                            if regions(lines):
                                top=" ".join(l["text"] for l in lines if l["box"][1]<.22)
                                chapter=topic_match(top,r["subject"]) if len(top)<220 else None
                                if chapter:
                                    db.execute("INSERT OR IGNORE INTO volume_pages VALUES(?,?,?,?)",
                                               (r["doc"],n,chapter,"Visible chapter heading"))
                                else:
                                    db.execute("INSERT OR IGNORE INTO volume_unmapped VALUES(?,?)",(r["doc"],n))
                    done+=1;work+=1
                stop=n
                # Fill gaps only between two mapped pages of the same chapter.
                for (n,) in db.execute("SELECT page FROM volume_unmapped WHERE doc=?",(r["doc"],)).fetchall():
                    before=db.execute("SELECT page,chapter FROM volume_pages WHERE doc=? AND page<? ORDER BY page DESC LIMIT 1",(r["doc"],n)).fetchone()
                    after=db.execute("SELECT page,chapter FROM volume_pages WHERE doc=? AND page>? ORDER BY page LIMIT 1",(r["doc"],n)).fetchone()
                    if before and after and before["chapter"]==after["chapter"] and after["page"]-before["page"]<=30:
                        db.execute("INSERT OR IGNORE INTO volume_pages VALUES(?,?,?,?)",
                                   (r["doc"],n,before["chapter"],"Between matching chapter headings"))
                        db.execute("DELETE FROM volume_unmapped WHERE doc=? AND page=?",(r["doc"],n))
                uncertain=db.execute("SELECT count(*) FROM volume_unmapped WHERE doc=?",(r["doc"],)).fetchone()[0]
                db.execute("UPDATE volume_scan SET cursor=?,complete=?,uncertain=? WHERE doc=?",
                           (stop,int(stop>=r["pages"]),uncertain,r["doc"]))
                db.commit()
        except (OSError,RuntimeError,subprocess.TimeoutExpired):
            db.rollback()
    return done

def page_role(lines):
    """Recognize printed exercise headings and exclude worked examples and keys."""
    role=None
    for line in sorted(lines,key=lambda l:(l["box"][1],l["box"][0])):
        t=line["text"].strip()
        if len(t)>85:continue
        if re.match(r"^(?:answer\s*key|answers|solutions?|hints(?: and solutions)?|solved examples|illustrations|worked examples)\b",t,re.I):
            role="answer"
        elif re.match(r"^(?:exercise(?:\s*#|\s*[-:0-9])|practice (?:questions|problems)|objective questions|subjective questions|"
                      r"single correct|multiple correct|numerical (?:type|value)|level\s*[-– ]?(?:[123]|I{1,3})\b|"
                      r"questions for practice|problems for practice|unsolved exercises)",t,re.I):
            role="questions"
    return role

def role_at(db,pdf,doc,number,lines):
    from .indexer import image_lines
    for n in range(number,max(0,number-5),-1):
        cached=db.execute("SELECT role FROM volume_roles WHERE doc=? AND page=?",(doc,n)).fetchone()
        if cached:role=cached[0]
        else:
            role=page_role(lines if n==number else image_lines(pdf[n-1])) or "unknown"
            db.execute("INSERT OR REPLACE INTO volume_roles VALUES(?,?,?)",(doc,n,role))
        if role!="unknown":return role
    return "unknown"

def index_pages(db,doc,chapter,budget=24,mapped=None):
    """Extract only visible question regions from mapped chapter pages."""
    from .indexer import image_lines,regions,answer_page
    schema(db)
    mapped=mapped or chapter
    row=db.execute("SELECT * FROM documents WHERE hash=?",(doc,)).fetchone()
    pages=db.execute("""SELECT p.page FROM volume_pages p LEFT JOIN volume_checked c
      ON c.doc=p.doc AND c.page=p.page AND c.chapter=?
      WHERE p.doc=? AND p.chapter=? AND c.page IS NULL ORDER BY p.page LIMIT ?""",
      (chapter,doc,mapped,budget)).fetchall()
    if not pages:return 0
    with pymupdf.open(row["path"]) as pdf:
        for (number,) in pages:
            lines=image_lines(pdf[number-1])
            found=regions(lines) if not answer_page(lines) else []
            role=role_at(db,pdf,doc,number,lines) if found else "empty"
            if found:
                db.execute("INSERT OR REPLACE INTO volume_roles VALUES(?,?,?)",(doc,number,role))
            if role=="unknown" and found:
                db.execute("INSERT OR IGNORE INTO volume_ambiguous VALUES(?,?,?)",(doc,number,chapter))
            if role=="questions":
                for n,box,text in found:
                    detected=question_topic(text,row["subject"])
                    if (mapped!=chapter and detected!=chapter) or (detected and detected!=chapter):continue
                    ident=qid(doc,number,n)
                    db.execute("""INSERT OR IGNORE INTO questions
                      VALUES(?,?,?,?,?,?,?,?,?)""",
                      (ident,doc,number,n,json.dumps(box),text,fingerprint(text),chapter,"volume chapter"))
            db.execute("INSERT OR IGNORE INTO volume_checked VALUES(?,?,?)",(doc,number,chapter))
            db.commit()
    return len(pages)

def primary_ready(db,chapter,subject):
    """Require mapped primary volumes and chapter sources to be checked first."""
    schema(db)
    # Unknown pages in a primary volume may contain this chapter.
    unknown=db.execute("""SELECT count(*) FROM volume_scan v JOIN documents d ON d.hash=v.doc
       WHERE d.subject=? AND d.kind IN ('module','dpp') AND (v.complete=0 OR v.uncertain>0)""",
       (subject,)).fetchone()[0]
    pending=db.execute("""SELECT count(*) FROM documents d WHERE d.subject=?
       AND d.kind IN ('module','dpp') AND d.state IN ('new','indexing','error')
       AND (d.chapter=? OR d.chapter IS NULL)""",(subject,chapter)).fetchone()[0]
    unchecked=db.execute("""SELECT count(*) FROM volume_pages p JOIN documents d ON d.hash=p.doc
       LEFT JOIN volume_checked c ON c.doc=p.doc AND c.page=p.page AND c.chapter=p.chapter
       WHERE d.subject=? AND d.kind IN ('module','dpp') AND p.chapter=? AND c.page IS NULL""",
       (subject,chapter)).fetchone()[0]
    ambiguous=db.execute("""SELECT count(*) FROM volume_ambiguous a JOIN documents d ON d.hash=a.doc
       WHERE d.subject=? AND d.kind IN ('module','dpp') AND a.chapter=?""",(subject,chapter)).fetchone()[0]
    return not (unknown or pending or unchecked or ambiguous)

def index_primary_volumes(db,chapter,subject,budget=24):
    schema(db)
    rows=db.execute("""SELECT DISTINCT d.hash FROM documents d JOIN volume_pages p ON p.doc=d.hash
      WHERE d.subject=? AND d.kind IN ('module','dpp') AND p.chapter=?""",(subject,chapter)).fetchall()
    used=0
    for r in rows:
        if used>=budget:break
        used+=index_pages(db,r[0],chapter,budget-used)
    return used

def book_candidates(db,chapter,subject):
    schema(db)
    mapped=("Fluids" if chapter in ("Surface Tension","Viscosity") else chapter)
    return db.execute("""SELECT DISTINCT d.hash,p.chapter FROM documents d JOIN volume_pages p ON p.doc=d.hash
       WHERE d.kind='book' AND d.subject=? AND p.chapter IN (?,?) ORDER BY d.title""",
       (subject,chapter,mapped)).fetchall()

def audit_primary(db,chapter,subject,budget=32):
    """Check chapter-specific source pages before allowing supplementary books.

    Previously indexed question pages in multi-chapter modules are included.
    Unreadable pages and unfinished sources keep the gate closed.
    """
    from .indexer import image_lines,regions,answer_page
    from .store import MODULES
    schema(db)
    db.execute("""CREATE TABLE IF NOT EXISTS primary_checked(
      doc TEXT,page INTEGER,chapter TEXT,ok INTEGER NOT NULL,PRIMARY KEY(doc,page,chapter))""")
    docs=db.execute("""SELECT DISTINCT d.* FROM documents d LEFT JOIN questions q ON q.doc=d.hash
      WHERE d.subject=? AND d.kind IN ('module','dpp')
      AND d.state<>'catalogued' AND (d.chapter=? OR q.chapter=?)""",(subject,chapter,chapter)).fetchall()
    remaining=budget
    pending=False
    for d in docs:
        if d["state"] not in ("ready",):
            pending=True
            continue
        title_chapter=topic_match(d["title"],subject)
        if title_chapter==chapter and d["pages"]:
            numbers=range(1,d["pages"]+1)
        else:
            numbers=[r[0] for r in db.execute("SELECT DISTINCT page FROM questions WHERE doc=? AND chapter=?",
                                             (d["hash"],chapter))]
        todo=[n for n in numbers if not db.execute(
          "SELECT 1 FROM primary_checked WHERE doc=? AND page=? AND chapter=?",
          (d["hash"],n,chapter)).fetchone()]
        if len(todo)>remaining:pending=True
        if not todo or remaining<=0:continue
        try:
            with pymupdf.open(d["path"]) as pdf:
                for n in todo[:remaining]:
                    cached=db.execute("SELECT regions FROM verified_pages WHERE doc=? AND page=?",
                                      (d["hash"],n)).fetchone()
                    if cached:found=json.loads(cached[0])
                    else:
                        lines=image_lines(pdf[n-1],d["kind"]=="module" and Path(d["path"]).is_relative_to(MODULES))
                        found=regions(lines)
                        db.execute("INSERT OR REPLACE INTO verified_pages VALUES(?,?,?)",
                                   (d["hash"],n,json.dumps(found)))
                    had=db.execute("SELECT 1 FROM questions WHERE doc=? AND page=? AND chapter=?",
                                   (d["hash"],n,chapter)).fetchone()
                    known={r[0] for r in db.execute(
                        "SELECT number FROM questions WHERE doc=? AND page=? AND chapter=?",
                        (d["hash"],n,chapter))}
                    ok=known.issubset({x[0] for x in found})
                    for num,box,text in found:
                        detected=question_topic(text,subject)
                        if detected and detected!=chapter:continue
                        ident=qid(d["hash"],n,num)
                        db.execute("""INSERT INTO questions VALUES(?,?,?,?,?,?,?,?,?)
                          ON CONFLICT(id) DO UPDATE SET box=excluded.box,text=excluded.text,
                          fingerprint=excluded.fingerprint,chapter=excluded.chapter
                          WHERE questions.id NOT IN (SELECT question FROM assigned)""",
                          (ident,d["hash"],n,num,json.dumps(box),text,fingerprint(text),chapter,"primary audit"))
                    # Retry unreadable question pages later; never infer exhaustion from them.
                    db.execute("INSERT OR REPLACE INTO primary_checked VALUES(?,?,?,?)",
                               (d["hash"],n,chapter,int(ok)))
                    db.commit();remaining-=1
        except (OSError,RuntimeError,ValueError,subprocess.TimeoutExpired):
            pending=True
    bad=db.execute("SELECT count(*) FROM primary_checked WHERE chapter=? AND ok=0",(chapter,)).fetchone()[0]
    return not pending and not bad

def outstanding_primary(db,chapter,subject):
    """An issued but unfinished packet is still work for the student."""
    return db.execute("""SELECT count(*) FROM assigned a JOIN questions q ON q.id=a.question
      JOIN documents d ON d.hash=q.doc JOIN packets p ON p.day=a.day
      LEFT JOIN submissions s ON s.day=p.day LEFT JOIN performance f ON f.question=q.id
      WHERE d.subject=? AND q.chapter=? AND d.kind IN ('module','dpp')
      AND COALESCE(s.state,'')<>'done' AND COALESCE(f.result,'') NOT IN ('right','wrong')""",(subject,chapter)).fetchone()[0]

def ready_for_books(db,chapter,subject):
    if not audit_primary(db,chapter,subject):return False
    if not primary_ready(db,chapter,subject):return False
    if outstanding_primary(db,chapter,subject):return False
    # An unclassified DPP could belong to this subject or chapter.
    unknown=db.execute("""SELECT count(*) FROM documents d WHERE d.kind='dpp'
      AND (d.subject IS NULL OR (d.subject=? AND d.chapter IS NULL AND d.state<>'catalogued'))""",
      (subject,)).fetchone()[0]
    return unknown==0

def has_books(db,subject):
    schema(db)
    return bool(db.execute("SELECT 1 FROM documents WHERE subject=? AND kind='book' LIMIT 1",
                           (subject,)).fetchone())

def map_book_toc(db,doc,chapter,subject):
    """Use a printed contents range only to search for verified chapter headers."""
    from .indexer import image_lines
    schema(db)
    if db.execute("SELECT 1 FROM volume_toc_attempt WHERE doc=? AND chapter=?",(doc,chapter)).fetchone():return
    row=db.execute("SELECT path FROM documents WHERE hash=?",(doc,)).fetchone()
    with pymupdf.open(row[0]) as pdf:
        cached=db.execute("SELECT text FROM volume_toc WHERE doc=?",(doc,)).fetchone()
        if cached:text=cached[0]
        else:
            parts=[]
            for i in range(min(8,len(pdf))):
                lines=image_lines(pdf[i])
                parts.extend(l["text"] for l in lines if "\t" not in l["text"])
            text="\n".join(parts)
            db.execute("INSERT OR REPLACE INTO volume_toc VALUES(?,?)",(doc,text));db.commit()
        ranges=[]
        for line in text.splitlines():
            m=re.search(r"(.{3,85}?)\s+(\d{1,4})\s*[-–—]\s*(\d{1,4})\s*$",line)
            if m and topic_match(m[1],subject)==chapter:
                lo,hi=int(m[2]),int(m[3])
                if 1<=lo<=hi and hi-lo<=250:ranges.append((lo,hi))
        for lo,hi in ranges[:2]:
            # Printed and PDF page numbers often differ. Confirm each page's
            # visible header, so an offset estimate can never label a question.
            for n in range(max(1,lo-12),min(len(pdf),hi+20)+1):
                if db.execute("SELECT 1 FROM volume_pages WHERE doc=? AND page=?",(doc,n)).fetchone():continue
                header=header_text(pdf[n-1],subject)
                if len(header)<200 and topic_match(header,subject)==chapter:
                    db.execute("INSERT OR IGNORE INTO volume_pages VALUES(?,?,?,?)",
                               (doc,n,chapter,"Contents range and visible chapter header"))
    db.execute("INSERT OR IGNORE INTO volume_toc_attempt VALUES(?,?)",(doc,chapter));db.commit()

def index_books(db,chapter,subject,budget=24):
    if not ready_for_books(db,chapter,subject):return 0
    candidates=book_candidates(db,chapter,subject)
    if not candidates:
        # Search a small number of unmapped books per attempt.
        rows=db.execute("""SELECT d.hash FROM documents d LEFT JOIN volume_toc_attempt a
          ON a.doc=d.hash AND a.chapter=? WHERE d.kind='book' AND d.subject=?
          AND a.doc IS NULL ORDER BY d.title LIMIT 2""",(chapter,subject)).fetchall()
        for row in rows:map_book_toc(db,row[0],chapter,subject)
        candidates=book_candidates(db,chapter,subject)
    used=0
    for row in candidates:
        if used>=budget:break
        used+=index_pages(db,row[0],chapter,budget-used,mapped=row[1])
    return used
