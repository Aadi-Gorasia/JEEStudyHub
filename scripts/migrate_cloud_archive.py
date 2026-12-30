"""Copy the private study archive to the Worker R2 binding, resumably.

Requires an activated R2 subscription and a deployed ARCHIVE binding.
The inventory is private and must never be committed. No source is deleted.
"""
import argparse,hashlib,json,os,sys,time,urllib.error,urllib.request
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from jeehub.store import PRIVATE
CHUNK=16*1024*1024

def request(path,method="GET",data=None,headers=None):
    url=(PRIVATE/"edge-url").read_text().strip()+path
    token=(PRIVATE/"edge-private-token").read_text().strip()
    h={"Authorization":"Bearer "+token,"User-Agent":"JEEStudyHub-Archive/1.0",**(headers or {})}
    for attempt in range(6):
        try:
            req=urllib.request.Request(url,data=data,headers=h,method=method)
            with urllib.request.urlopen(req,timeout=180) as r:
                return r.headers,r.read()
        except urllib.error.HTTPError as e:
            if e.code==404 and method=="HEAD":return None,None
            if e.code not in (429,500,502,503,504) or attempt==5:raise
        except (TimeoutError,urllib.error.URLError):
            if attempt==5:raise
        time.sleep(min(30,2**attempt))

def copy_file(digest,rows):
    names=sorted({r["name"] for r in rows})
    path=Path(rows[0]["path"]);size=rows[0]["size"]
    if path.stat().st_size!=size:raise ValueError("Source size changed")
    headers,_=request("/v1/archive/"+digest+"/meta","HEAD")
    # Always verify the local bytes while building the part manifest.
    total=hashlib.sha256();parts=[]
    with path.open("rb") as f:
        for i,data in enumerate(iter(lambda:f.read(CHUNK),b"")):
            total.update(data);sha=hashlib.sha256(data).hexdigest()
            part="/v1/archive/"+digest+"/part/"+str(i)
            h,_=request(part,"HEAD")
            if not h or h.get("X-Part-SHA256")!=sha or h.get("X-Part-Size")!=str(len(data)):
                request(part,"PUT",data,{"X-Part-SHA256":sha,"Content-Length":str(len(data))})
            parts.append({"size":len(data),"sha256":sha})
    if total.hexdigest()!=digest:raise ValueError("Source checksum changed")
    request("/v1/archive/"+digest+"/commit","POST",
            json.dumps({"size":size,"parts":parts,"names":names}).encode(),{"Content-Type":"application/json"})
    _,raw=request("/v1/archive/"+digest+"/meta")
    meta=json.loads(raw)
    if meta["sha256"]!=digest or meta["size"]!=size or not set(names)<=set(meta["names"]):
        raise ValueError("Remote manifest mismatch")
    return size

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--upload",action="store_true")
    p.add_argument("--max-gib",type=float,required=True)
    a=p.parse_args()
    rows=json.loads((PRIVATE/"archive-inventory.json").read_text())
    groups={}
    for r in rows:groups.setdefault(r["sha256"],[]).append(r)
    size=sum(v[0]["size"] for v in groups.values())
    print(len(groups),"unique files,",round(size/2**30,2),"GiB",flush=True)
    if size>a.max_gib*2**30:raise SystemExit("Archive exceeds approved budget")
    if not a.upload:return
    request("/v1/archive/status")
    done=0;errors=0;copied=0
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures=[pool.submit(copy_file,k,v) for k,v in groups.items()]
        for f in as_completed(futures):
            try:copied+=f.result();done+=1
            except Exception as e:
                errors+=1;print("File failed:",type(e).__name__,flush=True)
            if (done+errors)%25==0:print("Verified",done,"failed",errors,"GiB",round(copied/2**30,2),flush=True)
    print("Verified",done,"failed",errors,flush=True)
    if errors:raise SystemExit(1)
if __name__=="__main__":main()
