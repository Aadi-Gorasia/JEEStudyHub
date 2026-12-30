"""Copy verified source PDFs in resumable chunks to private edge storage.

Dry run by default. Requires explicit --upload and --max-gib. Never exports
Telegram sessions or local paths. A source manifest is written last.
"""
import argparse
import hashlib
import json
import os
import sqlite3
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from jeehub.store import DB

CHUNK=8*1024*1024

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--upload",action="store_true")
    p.add_argument("--max-gib",type=float)
    args=p.parse_args()
    base=os.environ.get("JEEHUB_EDGE_URL","").rstrip("/")
    token=os.environ.get("JEEHUB_EDGE_TOKEN","")
    if args.upload:
        raise SystemExit("Source upload requires an approved object-storage binding. The deployed D1 database is too small for the source archive.")
    if args.upload and (not base.startswith("https://") or len(token)<32 or not args.max_gib or args.max_gib<=0):
        p.error("Upload requires HTTPS URL, private token and an explicit --max-gib budget")
    db=sqlite3.connect(f"file:{DB}?mode=ro",uri=True)
    try:
        rows=db.execute("""SELECT DISTINCT d.hash,d.path FROM documents d
          JOIN questions q ON q.doc=d.hash JOIN verified_pages v ON v.doc=q.doc AND v.page=q.page
          WHERE d.kind IN ('module','dpp','practice','book')""").fetchall()
    finally:db.close()
    files=[(h,Path(path)) for h,path in rows if Path(path).is_file()]
    missing=len(rows)-len(files)
    total=sum(path.stat().st_size for _,path in files)
    print(json.dumps({"files":len(files),"missing":missing,"GiB":round(total/2**30,3),
                      "mode":"upload" if args.upload else "dry-run"}),flush=True)
    if not args.upload:return
    if total>args.max_gib*2**30:raise SystemExit("Storage budget exceeded; nothing uploaded.")
    if missing:raise SystemExit("Source files missing; nothing uploaded.")
    def request(key,method,data=None):
        headers={"Authorization":"Bearer "+token}
        if data is not None:headers["X-Content-SHA256"]=hashlib.sha256(data).hexdigest()
        req=urllib.request.Request(base+"/v1/files/"+key,data=data,headers=headers,method=method)
        try:
            with urllib.request.urlopen(req,timeout=120) as r:return r.read()
        except urllib.error.HTTPError as exc:
            if method=="HEAD" and exc.code==404:return None
            raise
    for digest,path in files:
        if len(digest)!=64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("Invalid source hash")
        # Verify the source before copying; the document may have changed since indexing.
        h=hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda:f.read(CHUNK),b""):h.update(chunk)
        if h.hexdigest()!=digest:raise ValueError("Source changed: "+digest)
        parts=[]
        with path.open("rb") as f:
            for i,chunk in enumerate(iter(lambda:f.read(CHUNK),b"")):
                key=f"{digest}.part{i:05d}"
                sha=hashlib.sha256(chunk).hexdigest()
                # Content is bound to the verified source hash and part number.
                if request(key,"HEAD") is None:request(key,"PUT",chunk)
                parts.append({"key":key,"sha256":sha,"size":len(chunk)})
        manifest=json.dumps({"sha256":digest,"size":path.stat().st_size,"parts":parts}).encode()
        request(digest+".json","PUT",manifest)
        print("Copied",digest[:12],flush=True)

if __name__=="__main__":main()
