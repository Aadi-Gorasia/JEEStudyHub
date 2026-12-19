"""Catalog the local subject libraries without copying or altering source files."""
from pathlib import Path
import re
from .store import STUDY
from .topics import kind_match, normalize, topic_match

ROOTS={"Physics":"Physics","Chemistry":"Chemistry","Math":"Mathematics"}

def classify_path(path,subject):
    name=path.stem
    normalized=normalize(name)
    # Answer material is never a student question source.
    if normalized=="solutions" and subject=="Chemistry":
        kind="module"
    elif re.search(r"\b(sol|soln|solns|solutions?|answer ?key|ans key|answers?|hints)\b",normalized):
        kind="key"
    elif re.search(r"\b(dpp)\b",normalized):
        kind="dpp"
    elif re.search(r"\b(assignment|assignments|race|races|sqb|practice|questions|worksheet|sheet)\b",normalized):
        kind="practice"
    elif "module allen" in str(path.parent).lower() or "modules allen" in str(path.parent).lower():
        kind="module"
    elif any(t in str(path.parent).lower() for t in ("practice assignments","maths assignments","physics - star","revision races","revision programme","rev programme","physics sqb","physics sqb (")):
        kind="practice"
    else:
        kind="other"
    chapter=topic_match(name,subject)
    if not chapter and kind in ("practice","dpp","module","key"):
        chapter=topic_match(path.parent.name,subject)
    # Broad books and multi-chapter papers remain catalogued, never auto-assigned.
    if not chapter and kind in ("practice","dpp","module"):
        kind="other"
    return kind,chapter

def discover_library(db):
    from .indexer import register
    db.execute("""CREATE TABLE IF NOT EXISTS library_files(
      path TEXT PRIMARY KEY,size INTEGER,mtime INTEGER,kind TEXT,subject TEXT,chapter TEXT)""")
    added=0
    for folder,subject in ROOTS.items():
        root=STUDY/folder
        if not root.is_dir():continue
        for path in root.rglob("*.pdf"):
            stat=path.stat()
            old=db.execute("SELECT size,mtime FROM library_files WHERE path=?",(str(path),)).fetchone()
            if old and tuple(old)==(stat.st_size,stat.st_mtime_ns):continue
            kind,chapter=classify_path(path,subject)
            if kind in ("module","practice","dpp","key") and chapter:
                h=register(db,path,subject,kind,path.name,chapter=chapter)
                # A previous generic Telegram registration may share this file.
                db.execute("""UPDATE documents SET subject=COALESCE(subject,?),
                  chapter=COALESCE(chapter,?) WHERE hash=?""",(subject,chapter,h))
                added+=1
            db.execute("INSERT OR REPLACE INTO library_files VALUES(?,?,?,?,?,?)",
                       (str(path),stat.st_size,stat.st_mtime_ns,kind,subject,chapter))
    db.commit()
    return added

def index_target(db,chapter,subject,max_pages=40):
    """Index small, relevant local sheets ahead of the background queue."""
    from .indexer import index_document
    remaining=max_pages
    available=db.execute("""SELECT count(*) FROM questions q JOIN documents d ON d.hash=q.doc
      LEFT JOIN assigned a ON a.question=q.id WHERE d.subject=? AND q.chapter=?
      AND d.kind IN ('dpp','practice') AND a.question IS NULL
      AND NOT EXISTS (SELECT 1 FROM assigned f WHERE f.fingerprint=q.fingerprint AND q.fingerprint<>'')""",
      (subject,chapter)).fetchone()[0]
    rows=db.execute("""SELECT * FROM documents WHERE subject=? AND chapter=?
      AND kind IN ('dpp','practice','module') AND state IN ('new','indexing')
      ORDER BY CASE kind WHEN 'dpp' THEN 0 WHEN 'practice' THEN 1 ELSE 2 END,
      CASE WHEN pages>0 THEN pages ELSE 999 END,title""",(subject,chapter)).fetchall()
    for row in rows:
        if remaining<=0:break
        if available>=12 and row["kind"]!="dpp":continue
        try:
            n=index_document(db,row,min(remaining,12))
            remaining-=n
        except Exception as exc:
            db.execute("UPDATE documents SET state='error',error=? WHERE hash=?",
                       (f"{type(exc).__name__}: {exc}"[:500],row["hash"]))
            db.commit()
    return max_pages-remaining

def resolve_unclassified(db):
    """Resolve titles using explicit aliases, and numbered DPPs using visible headings."""
    from .topics import subject_match
    from .indexer import image_lines
    import pymupdf
    rows=db.execute("SELECT * FROM documents WHERE subject IS NULL AND kind='dpp'").fetchall()
    resolved=0
    for row in rows:
        title=row["title"]
        explicit=[s for s in ROOTS.values() if topic_match(title,s)]
        subject=explicit[0] if len(explicit)==1 else None
        if re.search(r"\bthermochemistry\b",title,re.I):subject="Chemistry"
        chapter=topic_match(title,subject or "")
        if not subject:
            try:
                with pymupdf.open(row["path"]) as pdf:
                    lines=image_lines(pdf[0])
                heading=" ".join(l["text"] for l in lines if l["box"][1]<.22)
                if "revision" in title.lower():
                    heading=" ".join(l["text"] for l in lines[:25])
            except (OSError,RuntimeError,ValueError):continue
            # These headings identify a subject even when the file is numbered.
            if re.search(r"conservation of linear momentum|relative motion|river boat|rain man|velocity of separ|kinematics|newton.s laws",heading,re.I):
                subject="Physics"
                chapter=None if "revision" in title.lower() else topic_match(heading,subject)
                if not chapter and re.search(r"relative motion|river boat|rain man|velocity of separ",heading,re.I):
                    chapter="Kinematics"
                if not chapter and re.search(r"conservation of linear momentum",heading,re.I):
                    chapter="Centre of Mass"
            elif re.search(r"centroid|circumcent(?:re|er)|orthocent(?:re|er)|incent(?:re|er)",heading+" "+" ".join(l["text"] for l in lines[:20]),re.I):
                subject="Mathematics"  # Multi-topic coordinate geometry sheet.
        if subject:
            db.execute("UPDATE documents SET subject=?,chapter=COALESCE(?,chapter) WHERE hash=?",
                       (subject,chapter,row["hash"]))
            resolved+=1
    db.commit()
    return resolved

def repair_title_metadata(db):
    """Correct old OCR running-header guesses using unambiguous DPP titles."""
    from .topics import SUBJECTS
    from .store import setting, put_setting
    if setting(db,"library_metadata_v2",False):return
    for row in db.execute("SELECT hash,title,subject FROM documents WHERE kind='dpp'").fetchall():
        title=row["title"]
        matches=[s for s in SUBJECTS if topic_match(title,s)]
        if re.search(r"thermochemistry",title,re.I):matches=["Chemistry"]
        if len(matches)!=1:continue
        subject=matches[0];chapter=topic_match(title,subject)
        if not chapter:continue
        db.execute("UPDATE documents SET subject=?,chapter=? WHERE hash=?",(subject,chapter,row["hash"]))
        db.execute("""UPDATE questions SET chapter=?,evidence='document title'
          WHERE doc=? AND id NOT IN (SELECT question FROM assigned)""",(chapter,row["hash"]))
    db.commit()
    put_setting(db,"library_metadata_v2",True)
