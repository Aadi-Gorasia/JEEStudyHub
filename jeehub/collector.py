"""Incremental Telegram collection using a private local session."""
import asyncio
import json
import os
import re
import shutil
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path
from .store import PRIVATE, HOME, connect, job, lock, now, sha
from .indexer import register
from .importer import ingest_notice
from .topics import kind_match, subject_match, topic_match

def seed_credentials():
    """Copy the existing authorized session using SQLite's consistent backup."""
    old=Path.home()/"Library/Application Support/JEEStudyAgent"
    PRIVATE.mkdir(parents=True,exist_ok=True,mode=0o700)
    os.chmod(PRIVATE,0o700)
    config=PRIVATE/"telegram.json"
    if not config.exists():
        shutil.copyfile(old/"telegram.json",config)
        os.chmod(config,0o600)
    session=PRIVATE/"telegram.session"
    if not session.exists():
        with sqlite3.connect((old/"telegram.session").as_uri()+"?mode=ro",uri=True) as src:
            with sqlite3.connect(session) as dst:src.backup(dst)
        os.chmod(session,0o600)

def timetable(db,path,source,sent):
    """Only import a personalized timetable with explicit dates and class codes."""
    import pymupdf
    with pymupdf.open(path) as doc:
        text="\n".join(p.get_text(sort=True) for p in doc)
    if not re.search(r"\bC28\b",Path(path).name+" "+text,re.I):return False
    months="January February March April May June July August September October November December".split()
    date_re=re.compile(r"\b(\d{1,2})[ /-]+("+"|".join(m+"|"+m[:3] for m in months)+r")[ /,-]+(\d{2,4})\b",re.I)
    matches=list(date_re.finditer(text))
    count=0
    for i,m in enumerate(matches):
        day=None
        for fmt in ("%d %B %Y","%d %b %Y","%d %B %y","%d %b %y"):
            try:day=datetime.strptime(" ".join(m.groups()),fmt).date().isoformat();break
            except ValueError:pass
        if not day:continue
        chunk=text[m.end():matches[i+1].start() if i+1<len(matches) else len(text)]
        for n,c in enumerate(re.finditer(r"\b([PCM])\d{2,3}\b",chunk,re.I)):
            subject={"P":"Physics","C":"Chemistry","M":"Mathematics"}[c[1].upper()]
            db.execute("INSERT OR REPLACE INTO events VALUES(?,?,?,?,?,?,?,?,?,?)",
                (f"tt:{source}:{i}:{n}",day,"class",subject,None,None,None,c[0],str(source),sent))
            count+=1
    return bool(count)

async def collect_async(db):
    from telethon import TelegramClient
    cfg=json.loads((PRIVATE/"telegram.json").read_text())
    chats={int(v["id"]):v for v in cfg["import_chats"].values()}
    client=TelegramClient(str(PRIVATE/"telegram"),cfg["api_id"],cfg["api_hash"],
        timeout=15,connection_retries=1,request_retries=1,auto_reconnect=False,flood_sleep_threshold=0)
    await asyncio.wait_for(client.connect(),30)
    if not await client.is_user_authorized():raise RuntimeError("Telegram sign-in is required in the private session")
    total=0
    try:
        for chat in chats:
            row=db.execute("SELECT last_id FROM checkpoints WHERE chat=?",(chat,)).fetchone()
            last=row[0] if row else 0
            async for msg in client.iter_messages(chat,min_id=last,reverse=True,limit=100):
                name=msg.file.name if msg.file and msg.file.name else ""
                text=msg.message or ""
                sent=msg.date.astimezone().isoformat()
                dest=None
                is_pdf=bool(msg.file and (name.lower().endswith(".pdf") or msg.file.mime_type=="application/pdf"))
                study_file=bool(msg.file and (is_pdf or (msg.file.mime_type or "").startswith("image/")
                    or name.lower().endswith((".docx",".zip",".txt",".xlsx",".pptx"))))
                if study_file and (msg.file.size or 0)>200*1024*1024:
                    text+="\n[Attachment needs review: over 200 MB]"
                elif study_file:
                    if not name:name=str(msg.id)+(msg.file.ext or ".bin")
                    safe=re.sub(r"[^\w .()\-]","_",name or f"{msg.id}.pdf")[:160]
                    if is_pdf and not safe.lower().endswith(".pdf"):safe+=".pdf"
                    folder=HOME/"Incoming"/str(chat)
                    folder.mkdir(parents=True,exist_ok=True)
                    dest=folder/f"{msg.id}-{safe}"
                    if not dest.exists():
                        with tempfile.TemporaryDirectory(dir=folder) as tmp:
                            downloaded=await asyncio.wait_for(msg.download_media(file=str(Path(tmp)/safe)),120)
                            if not downloaded or not Path(downloaded).is_file():
                                raise RuntimeError(f"Download failed for message {msg.id}")
                            os.replace(downloaded,dest)
                    if is_pdf:
                        subject=subject_match(name+" "+text)
                        kind=kind_match(name,str(dest))
                        register(db,dest,subject,kind,name,sent,topic_match(name,subject or ""))
                        # Check every PDF for a timetable even when its name is vague.
                        import pymupdf
                        with pymupdf.open(dest) as pdf:
                            preview=" ".join(pdf[i].get_text()[:5000] for i in range(min(2,len(pdf))))
                        if kind=="timetable" or re.search(r"\b(time\s*table|schedule)\b",name+" "+preview,re.I):
                            if timetable(db,dest,f"{chat}:{msg.id}",sent):
                                db.execute("UPDATE documents SET kind='timetable' WHERE path=?",(str(dest),))
                    else:text+="\n[Attachment saved for manual indexing]"
                db.execute("INSERT OR REPLACE INTO messages VALUES(?,?,?,?,?,?)",
                           (chat,msg.id,sent,text,name,str(dest) if dest else None))
                ingest_notice(db,f"{chat}:{msg.id}",sent,text)
                from .notices import apply
                apply(db,f"{chat}:{msg.id}",sent,text)
                db.execute("INSERT OR REPLACE INTO checkpoints VALUES(?,?)",(chat,msg.id))
                db.commit()
                total+=1
    finally:await client.disconnect()
    return total

def collect():
    with lock("collect"):
        db=connect()
        try:
            n=asyncio.run(asyncio.wait_for(collect_async(db),240))
            db.execute("DELETE FROM jobs WHERE name='collect'")
            job(db,"collector","ok",f"Checked Telegram, {n} new messages")
            return n
        except Exception as exc:
            job(db,"collector","attention",f"{type(exc).__name__}: {exc}"[:300])
            raise
        finally:db.close()
