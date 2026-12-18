"""One-time migration of local evidence and history. Sources remain in place."""
from __future__ import annotations
import json
import re
import sqlite3
from datetime import date, datetime
from pathlib import Path
import pymupdf
from .store import ARCHIVE, MODULES, STUDY, HOME, fingerprint, qid, sha, now
from .topics import SUBJECTS, kind_match, subject_match, topic_match
from .indexer import register

OLD_WORKFLOW=STUDY/"Workflow"
OLD_DB=ARCHIVE/"manifest.sqlite3"
OLD_TIMETABLE=ARCHIVE/"Planning/timetable_index.json"

def ingest_notice(db, key, sent, text):
    if not text or not re.search(r"\b(test|exam)\b",text,re.I):return
    title=re.search(r"\b(?:weekly\s+test|btest|test)\s*[-#]?\s*\d*",text,re.I)
    dates=re.findall(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\s+(\d{4})\b",text,re.I)
    if not title or not dates:return
    day=None
    for d,m,y in reversed(dates):
        for fmt in ("%B","%b"):
            try:day=date(int(y),datetime.strptime(m.title(),fmt).month,int(d)).isoformat();break
            except ValueError:pass
        if day:break
    if not day:return
    subjects=[]
    for line in text.splitlines():
        match=re.search(r"(Physics|Chemistry|Maths|Mathematics)\s*:\s*(.+)",line,re.I)
        if match:
            subject={"maths":"Mathematics"}.get(match[1].lower(),match[1].title())
            subjects.append((subject,match[2].strip(" •\t")))
    for subject,topic in subjects or [(None,None)]:
        eid=f"notice:{key}:{subject or 'general'}"
        db.execute("INSERT OR REPLACE INTO events VALUES(?,?,?,?,?,?,?,?,?,?)",
          (eid,day,"test",subject,topic,None,None,text[:1000],key, sent or now().isoformat()))

def ingest_timetable(db):
    if not OLD_TIMETABLE.is_file():return
    data=json.loads(OLD_TIMETABLE.read_text())
    for source in data.get("sources",[]):
        if not source.get("personalized"):continue
        sid=source.get("message_id","")
        for i,e in enumerate(source.get("events",[])):
            activity=e.get("activity","")
            subject=e.get("subject") or ({"P":"Physics","C":"Chemistry","M":"Mathematics"}.get(activity[:1].upper()) if re.fullmatch(r"[PCM]\d+.*",activity,re.I) else None)
            db.execute("INSERT OR REPLACE INTO events VALUES(?,?,?,?,?,?,?,?,?,?)",
                (f"tt:{sid}:{i}",e.get("date"),e.get("kind","class"),subject,e.get("chapter"),
                 e.get("start"),e.get("end"),e.get("evidence",""),sid,source.get("sent_at",now().isoformat())))
    db.commit()

def import_local(db):
    for subject in SUBJECTS:
        for path in sorted(MODULES.glob("*.pdf")):
            if subject_match(path.name)==subject or (
                subject=="Mathematics" and "math" in path.name.lower()):
                register(db,path,subject,"module",path.name)
    if OLD_DB.is_file():
        with sqlite3.connect(OLD_DB.as_uri()+"?mode=ro",uri=True) as old:
            old.row_factory=sqlite3.Row
            for row in old.execute("SELECT * FROM messages"):
                path=Path(row["destination"]) if row["destination"] else None
                name=row["source_name"] or ""
                text=row["text"] or ""
                db.execute("INSERT OR REPLACE INTO messages VALUES(?,?,?,?,?,?)",
                    (row["chat_id"],row["message_id"],row["sent_at"],text,name,str(path) if path else None))
                if path and path.is_file():
                    subject=subject_match(name+" "+str(path)) or subject_match(text)
                    kind=kind_match(name,str(path))
                    register(db,path,subject,kind,name,row["sent_at"],
                             topic_match(name,subject or ""),row["sha256"])
                ingest_notice(db,f'{row["chat_id"]}:{row["message_id"]}',row["sent_at"],text)
            for chat,last in old.execute("SELECT chat_id,last_message_id FROM checkpoints"):
                db.execute("""INSERT INTO checkpoints VALUES(?,?) ON CONFLICT(chat)
                  DO UPDATE SET last_id=max(last_id,excluded.last_id)""",(chat,last))
    # Import historical assignments and page labels from the old packet manifests.
    for file in sorted((OLD_WORKFLOW/"Today’s Work").glob("*/Homework Packet.json")):
        try:
            manifest=json.loads(file.read_text())
            sources={s["id"]:s for s in manifest.get("sources",[])}
            for s in sources.values():
                path=Path(s.get("path",""))
                if not path.is_file():continue
                subject=next((t.get("subject") for t in manifest.get("tasks",[])
                              if t.get("id")==s.get("task_id")),None)
                chapter=topic_match(s.get("chapter",""),subject or "") or s.get("chapter")
                kind="module" if s.get("kind")=="textbook" else kind_match(path.name,str(path))
                h=s.get("sha256") or sha(path)
                register(db,path,subject,kind,path.name,chapter=chapter,known_hash=h)
                if chapter:
                    for page in s.get("source_pages",[]):
                        db.execute("INSERT OR REPLACE INTO page_hints VALUES(?,?,?)",(h,page,chapter))
            for q in manifest.get("questions",[]):
                src=sources.get(q.get("source_id"))
                if not src or not src.get("sha256"):continue
                h=src["sha256"];page=q.get("source_page");number=q.get("source_question")
                box=q.get("source_bbox")
                if not page or not number or not box or not db.execute("SELECT 1 FROM documents WHERE hash=?",(h,)).fetchone():continue
                ident=qid(h,page,number)
                chapter=topic_match(q.get("chapter",""),q.get("subject","")) or q.get("chapter")
                db.execute("INSERT OR IGNORE INTO questions VALUES(?,?,?,?,?,?,?,?,?)",
                    (ident,h,page,number,json.dumps(box),"","",chapter,"previous packet"))
                db.execute("INSERT OR IGNORE INTO assigned VALUES(?,?,?)",(ident,"",manifest.get("day",file.parent.name)))
        except (OSError,ValueError,KeyError,TypeError):
            continue
    ingest_timetable(db)
    db.commit()
