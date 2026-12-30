"""Hosted Telegram collector. Secrets are supplied only by the workflow runner.

No credentials or source files are written to the repository. Every message
cursor advances only after its events and document queue entry are saved.
"""
import base64,asyncio,hashlib,json,os,re,sqlite3,sys,tempfile,urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def api(path,data=None):
    url=os.environ["JEEHUB_EDGE_URL"].rstrip("/")
    if not url.startswith("https://"):raise ValueError("HTTPS required")
    headers={"Authorization":"Bearer "+os.environ["JEEHUB_EDGE_TOKEN"],"User-Agent":"JEEStudyHub-Collector/1.0"}
    if data is not None:headers["Content-Type"]="application/json"
    req=urllib.request.Request(url+path,data=json.dumps(data).encode() if data is not None else None,headers=headers)
    with urllib.request.urlopen(req,timeout=120) as r:return json.load(r)

def archive_request(path,method="GET",data=None,headers=None):
    url=os.environ["JEEHUB_EDGE_URL"].rstrip("/")+path
    h={"Authorization":"Bearer "+os.environ["JEEHUB_EDGE_TOKEN"],
       "User-Agent":"JEEStudyHub-Collector/1.0",**(headers or {})}
    req=urllib.request.Request(url,data=data,headers=h,method=method)
    with urllib.request.urlopen(req,timeout=180) as r:return r.headers,r.read()

def archive_file(path,name):
    import hashlib
    total=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):total.update(chunk)
    digest=total.hexdigest();parts=[]
    with path.open("rb") as f:
        for i,chunk in enumerate(iter(lambda:f.read(16*1024*1024),b"")):
            sha=hashlib.sha256(chunk).hexdigest()
            route="/v1/archive/"+digest+"/part/"+str(i)
            try:h,_=archive_request(route,"HEAD")
            except urllib.error.HTTPError as e:
                if e.code!=404:raise
                h={}
            if h.get("X-Part-SHA256")!=sha or h.get("X-Part-Size")!=str(len(chunk)):
                archive_request(route,"PUT",chunk,{"X-Part-SHA256":sha,"Content-Length":str(len(chunk))})
            parts.append({"sha256":sha,"size":len(chunk)})
    archive_request("/v1/archive/"+digest+"/commit","POST",
      json.dumps({"size":path.stat().st_size,"parts":parts,"names":[name]}).encode(),
      {"Content-Type":"application/json"})
    return digest

def event_row(row):
    return {"id":row["id"],"day":row["day"],"kind":row["kind"],"subject":row["subject"] or "",
            "topic":row["topic"] or "","start":row["start"],"end":row["end"]}

def picture(doc,n):
    import pymupdf as pdf
    p=doc[n-1]
    for scale in (1.65,1.4,1.2):
        pix=p.get_pixmap(matrix=pdf.Matrix(scale,scale),colorspace=pdf.csGRAY,alpha=False)
        data=pix.tobytes("jpeg",jpg_quality=86)
        if len(data)<=770000:return data
    raise ValueError("Source page too large")

async def collect(tmp):
    from telethon import TelegramClient
    from telethon.sessions import StringSession
    from jeehub.store import connect,sha
    from jeehub.topics import subject_match,kind_match,topic_match
    from jeehub.importer import ingest_notice
    from jeehub.notices import apply
    from jeehub.collector import timetable
    from jeehub.indexer import pdf_lines,image_lines,regions,running_header
    import pymupdf as pdf
    cfg=json.loads(os.environ["TELEGRAM_CONFIG"])
    client=TelegramClient(StringSession(os.environ["TELEGRAM_SESSION"]),cfg["api_id"],cfg["api_hash"],
                          connection_retries=2,request_retries=2,timeout=20,flood_sleep_threshold=0)
    await client.connect()
    if not await client.is_user_authorized():raise RuntimeError("Telegram sign-in required")
    db=connect()
    try:
        remote=api("/v1/collect/events")
        for e in remote:
            db.execute("INSERT OR REPLACE INTO events VALUES(?,?,?,?,?,?,?,?,?,?)",
             (e["id"],e["day"],e["kind"],e["subject"] or None,e["topic"] or None,e["start"],e["end"],
              "Cloud timetable","cloud",e["updated"]))
        db.commit()
        cursors={r["chat"]:r["last_id"] for r in api("/v1/collect/state")["cursors"]}
        sent_count=0;processed=0;issues=0
        for entry in cfg["import_chats"].values():
            chat=str(entry["id"])
            if chat not in cursors:raise RuntimeError("A Telegram cursor needs initial setup")
            async for msg in client.iter_messages(int(chat),min_id=cursors[chat],reverse=True,limit=100):
                sent=msg.date.isoformat();key=chat+":"+str(msg.id);text=msg.message or ""
                name=msg.file.name if msg.file and msg.file.name else ""
                doc=None
                if msg.file:
                    is_pdf=name.lower().endswith(".pdf") or msg.file.mime_type=="application/pdf"
                    kind=kind_match(name)
                    if kind=="other" and re.search(r"\bmodule\b",name,re.I):kind="module"
                    if kind in ("key","notes"):kind="other"
                    if kind not in ("module","dpp","practice","timetable"):kind="other"
                    doc={"name":(name or ("attachment-"+str(msg.id)))[:180],"kind":kind,
                         "subject":subject_match(name+" "+text),"chapter":None,"sent":sent}
                    if doc["subject"]:doc["chapter"]=topic_match(name,doc["subject"])
                    if not is_pdf:doc["kind"]="other"
                db.execute("SAVEPOINT notice")
                ingest_notice(db,key,sent,text);apply(db,key,sent,text)
                if re.search(r"\b(hw|homework|assignment)\b",text,re.I):
                    subject=subject_match(text.splitlines()[0] if text else "")
                    chapter=topic_match(text,subject or "")
                    if subject and chapter:
                        db.execute("INSERT OR REPLACE INTO events VALUES(?,?,?,?,?,?,?,?,?,?)",
                         ("hw:"+key,sent[:10],"homework",subject,chapter,None,None,"Homework notice",key,sent))
                db.execute("RELEASE notice");db.commit()
                events=[];removed=[]
                old={e["id"]:e for e in remote}
                for row in db.execute("SELECT * FROM events"):
                    e=event_row(row)
                    if e["id"] not in old or any(e[k]!=old[e["id"]].get(k) for k in e):
                        events.append(e)
                current={r[0] for r in db.execute("SELECT id FROM events")}
                removed=[i for i in old if i not in current]
                if len(events)>12 or len(removed)>12:raise RuntimeError("Too many notice changes")
                api("/v1/collect/message",{"chat":chat,"message":msg.id,"document":doc,
                                          "events":events,"removed":removed})
                remote=[event_row(row) for row in db.execute("SELECT * FROM events")]
                sent_count+=1
        pending=api("/v1/collect/state")["documents"]
        page_budget=25
        for item in pending:
            if item["state"]!="pending" or page_budget<=0:continue
            key=item["key"];cursor=item["cursor"];chapter=item["chapter"]
            def progress(state,detail=None):
                api("/v1/collect/progress",{"key":key,"cursor":cursor,"chapter":chapter,
                                           "state":state,"detail":detail})
            if item["kind"]=="other" or (item["kind"]!="timetable" and not item["subject"]):
                progress("attention","Attachment type or subject requires review");issues+=1;continue
            msg=await client.get_messages(int(item["chat"]),ids=item["message"])
            if not msg or not msg.file:
                progress("attention","Telegram attachment unavailable");issues+=1;continue
            with tempfile.TemporaryDirectory(dir=tmp) as directory:
                path=Path(directory)/"source.pdf"
                await msg.download_media(file=str(path))
                if not path.exists():
                    progress("attention","Download failed");issues+=1;continue
                try:
                    with pdf.open(path) as doc:
                        preview=" ".join(doc[i].get_text()[:5000] for i in range(min(2,len(doc))))
                        if item["kind"]=="timetable" or re.search(r"\b(time\s*table|schedule)\b",item["name"]+" "+preview,re.I):
                            before={r["id"]:event_row(r) for r in db.execute("SELECT * FROM events")}
                            timetable(db,path,item["key"],item["sent"]);db.commit()
                            changes=[event_row(r) for r in db.execute("SELECT * FROM events") if before.get(r["id"])!=event_row(r)]
                            # Timetable changes are upserted without advancing the message cursor.
                            if not changes:
                                progress("attention","Timetable could not be confirmed");issues+=1;continue
                            for i in range(0,len(changes),40):api("/v1/events",changes[i:i+40])
                            progress("done");processed+=1;continue
                        kind=item["kind"]
                        if kind not in ("module","dpp","practice","book"):
                            progress("attention","Unsupported document type");issues+=1;continue
                        digest=sha(path);subject=item["subject"]
                        chapter=chapter or topic_match(item["name"],subject)
                        uploaded=set()
                        found_count=int((item.get("detail") or "found:0").split(":")[-1]) if (item.get("detail") or "").startswith("found:") else 0
                        def upload_page(n,refs):
                            image=base64.b64encode(picture(doc,n)).decode()
                            batches=[refs[i:i+5] for i in range(0,len(refs),5)] or [[]]
                            for group in batches:api("/v1/collect/page",{"doc":digest,"page":n,"image":image,"refs":group})
                        while cursor<=len(doc) and page_budget>0:
                            page=doc[cursor-1];lines=pdf_lines(page)
                            if sum(len(l["text"]) for l in lines)<120 or page.get_images():
                                lines=image_lines(page,force_columns=(kind=="module"))
                            chapter=running_header(lines,subject) or chapter or topic_match(item["name"],subject)
                            found=regions(lines)
                            if len({n for n,_,_ in found})!=len(found):
                                progress("attention","Repeated question numbers on page");issues+=1;break
                            if found and chapter:
                                found_count+=len(found)
                                if cursor+1<=len(doc) and cursor+1 not in uploaded:
                                    upload_page(cursor+1,[]);uploaded.add(cursor+1)
                                refs=[{"number":n,"box":box,"subject":subject,"kind":kind,"chapter":chapter}
                                      for n,box,_ in found]
                                upload_page(cursor,refs);uploaded.add(cursor)
                            elif found and not chapter:
                                progress("attention","Chapter could not be confirmed");issues+=1;break
                            cursor+=1;page_budget-=1;progress("pending","found:"+str(found_count))
                        else:
                            if cursor>len(doc):
                                if found_count:progress("done","found:"+str(found_count));processed+=1
                                else:progress("attention","No question regions confirmed");issues+=1
                except (ValueError,RuntimeError) as exc:
                    progress("attention",type(exc).__name__+": document processing needs review");issues+=1
        try:
            api("/v1/archive/status")
        except urllib.error.HTTPError as e:
            if e.code!=503:raise
        else:
            for item in api("/v1/collect/unarchived"):
                msg=await client.get_messages(int(item["chat"]),ids=item["message"])
                if not msg or not msg.file:raise RuntimeError("Archived Telegram file unavailable")
                with tempfile.TemporaryDirectory(dir=tmp) as directory:
                    path=Path(directory)/"attachment"
                    await msg.download_media(file=str(path))
                    if not path.is_file():raise RuntimeError("Archive download failed")
                    digest=archive_file(path,"Telegram/"+item["key"]+"/"+item["name"])
                    api("/v1/collect/archived",{"key":item["key"],"sha256":digest})
        print("Collection finished. Messages:",sent_count,"documents:",processed,"attention:",issues)
    finally:
        db.close();await client.disconnect()

def main():
    with tempfile.TemporaryDirectory(prefix="jee-cloud-") as tmp:
        os.environ["JEEHUB_HOME"]=str(Path(tmp)/"hub")
        os.environ["JEEHUB_PRIVATE"]=str(Path(tmp)/"private")
        asyncio.run(collect(tmp))
if __name__=="__main__":
    try:main()
    except Exception as exc:
        # Exceptions can contain paths, message IDs or credentials.
        print("Collector stopped:",type(exc).__name__,file=sys.stderr)
        sys.exit(1)
