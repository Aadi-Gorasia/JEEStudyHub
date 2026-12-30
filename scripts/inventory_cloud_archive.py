"""Build a private, deduplicable inventory of study materials for R2 migration."""
import collections,hashlib,json,os,sqlite3,sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from jeehub.store import PRIVATE,DB,atomic
root=Path.home()/"Study/JEE Prep"
entries=[]
for name in ("BT Telegram Import","Modules","Physics","Chemistry","Math","Test Series"):
    for p in (root/name).rglob("*"):
        if p.is_file() and not p.is_symlink() and not p.name.startswith("."):
            entries.append((name+"/"+str(p.relative_to(root/name)),p))
hub=root/"StudyHub"
for folder in ("Daily","Working","Answer Keys","Reports","Submission History","Sources",
               "Incoming","Superseded","Draft Packets","Taildrop Inbox"):
    for p in (hub/folder).rglob("*"):
        if p.is_file() and not p.is_symlink() and not p.name.startswith("."):
            entries.append(("StudyHub/"+str(p.relative_to(hub)),p))
db=sqlite3.connect(f"file:{DB}?mode=ro",uri=True)
try:
    seen={p for _,p in entries}
    for h,path in db.execute("""SELECT DISTINCT d.hash,d.path FROM documents d
      JOIN questions q ON q.doc=d.hash JOIN verified_pages v ON v.doc=q.doc AND v.page=q.page
      WHERE d.kind IN ('module','dpp','practice','book')"""):
        p=Path(path)
        if p.is_file() and p not in seen:entries.append(("Verified sources/"+h+p.suffix,p));seen.add(p)
    snapshot=PRIVATE/"study-state-cloud.sqlite3"
    temp=PRIVATE/"study-state-cloud.tmp.sqlite3"
    if temp.exists():temp.unlink()
    out=sqlite3.connect(temp)
    try:
        db.backup(out)
        # Runtime settings can contain credentials or local service state.
        for table in ("settings","jobs","agent_runs"):
            out.execute('DELETE FROM "'+table+'"')
        out.commit();out.execute("VACUUM")
    finally:out.close()
    temp.chmod(0o600);os.replace(temp,snapshot)
    entries.append(("StudyHub/State/study-state-cloud.sqlite3",snapshot))
finally:db.close()
def digest(entry):
    name,p=entry;h=hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    return {"name":name,"path":str(p),"size":p.stat().st_size,"sha256":h.hexdigest()}
with ThreadPoolExecutor(max_workers=4) as pool:rows=list(pool.map(digest,entries))
atomic(PRIVATE/"archive-inventory.json",json.dumps(rows).encode())
unique={r["sha256"]:r["size"] for r in rows}
print(len(rows),"files,",len(unique),"unique,",round(sum(unique.values())/2**30,2),"GiB")
