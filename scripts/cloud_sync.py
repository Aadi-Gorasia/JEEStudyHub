"""Apply encrypted web requests to the local hub and return Ollama results."""
import base64
import hashlib
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
from jeehub.store import PRIVATE,connect,lock,now,setting,put_setting
from jeehub import agent

URL="https://study-desk-private-aadi.vercel.app/api/desk"
key=(PRIVATE/"vercel-vault-key").read_text().strip()
salt=base64.b64encode((PRIVATE/"vercel-vault-salt").read_bytes()).decode()
token=hashlib.sha256((key+"|study-hub-api-v1").encode()).hexdigest()
env={**os.environ,"JEEHUB_VAULT_KEY":key,"JEEHUB_VAULT_SALT":salt}
node="/usr/local/bin/node" if Path("/usr/local/bin/node").is_file() else "node"

def api(query="",body=None):
    req=urllib.request.Request(URL+query,data=json.dumps(body).encode() if body else None,
        headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=60) as response:return json.load(response)

def codec(obj):
    p=subprocess.run([node,str(ROOT/"deploy/vercel/vault-codec.cjs")],input=json.dumps(obj),
                     capture_output=True,text=True,env=env,check=True,timeout=30)
    return p.stdout

def read(kind,ident):
    return json.loads(codec({"op":"decrypt","body":api("?"+urllib.parse.urlencode({"kind":kind,"id":ident}))["body"]}))

def write(ident,value):
    value={**value,"created":now().isoformat()}
    body=codec({"op":"encrypt","value":value})
    api(body={"kind":"result","id":ident,"body":body})

def chunk_request(ident,method="GET"):
    import re
    if not re.fullmatch(r"[a-f0-9]{32}",ident):raise ValueError("Invalid chunk")
    req=urllib.request.Request(URL.replace("/desk","/chunk")+"?id="+ident,method=method,
        headers={"Authorization":"Bearer "+token})
    with urllib.request.urlopen(req,timeout=60) as response:return response.read()

def receive_upload(value):
    from jeehub.review import inspect_upload
    day=date.fromisoformat(value["day"]).isoformat()
    size=value["size"];chunks=value["chunks"]
    if not isinstance(size,int) or not 0<size<=100*1024*1024 or not isinstance(chunks,list) or not 1<=len(chunks)<=100 or len(set(chunks))!=len(chunks):
        raise ValueError("Invalid upload")
    data=bytearray()
    for ident in chunks:
        encrypted=chunk_request(ident)
        plain=base64.b64decode(codec({"op":"decrypt_bytes","body":base64.b64encode(encrypted).decode()}))
        data.extend(plain)
        if len(data)>size:raise ValueError("Upload size mismatch")
    if len(data)!=size or not data.startswith(b"%PDF-"):raise ValueError("Invalid PDF upload")
    result=inspect_upload(day,bytes(data))
    for ident in chunks:
        try:chunk_request(ident,"DELETE")
        except OSError:pass
    return result

def publish_reviews(db):
    from jeehub.workcheck import listing
    for row in db.execute("SELECT day FROM submissions ORDER BY day DESC LIMIT 3").fetchall():
        day=row["day"];items=listing(day)["items"]
        compact=[]
        for item in items:
            d=item["detail"]
            compact.append({**item,"detail":{k:(str(v)[:180] if isinstance(v,str) else v)
              for k,v in d.items() if k in ("selected","predicted","reason","evidence","uncertain","error","provider","cloud_fallback")}})
        value={"state":"review","items":compact}
        digest=hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()
        marker="cloud-review-hash:"+day
        if setting(db,marker)!=digest:
            ident=hashlib.sha256(("work-review:"+day).encode()).hexdigest()[:32]
            write(ident,value);put_setting(db,marker,digest)

def main():
    with lock("cloud-sync"):
        db=connect()
        try:
            publish_reviews(db)
            signal=api("?signal=1")["signal"]
            if signal==setting(db,"cloud-signal","") and not setting(db,"cloud-pending",False):
                return
        finally:db.close()
        records=[];cursor=""
        while True:
            r=api("?"+urllib.parse.urlencode({"cursor":cursor}) if cursor else "")
            records.extend(r["records"])
            if not r["hasMore"]:break
            cursor=r["cursor"]
        db=connect()
        pending=False
        try:
            for row in sorted(records,key=lambda r:r["uploadedAt"]):
                path=row["path"].split("/")
                if len(path)!=3 or path[0]!="desk":continue
                _,kind,file=path;ident=file.removesuffix(".bin")
                if kind not in ("change","ask") or len(ident)!=32:continue
                marker="cloud-"+kind+":"+ident
                saved=setting(db,marker)
                if kind=="change":
                    if saved:continue
                    value=read(kind,ident)
                    try:
                        typ=value.get("type")
                        if typ=="focus":
                            day=date.fromisoformat(value["day"])
                            if not now().date()<=day<=now().date()+timedelta(days=60) or value["subject"] not in (*agent.SUBJECTS,"All subjects"):
                                raise ValueError("Invalid packet focus")
                            put_setting(db,"focus:"+str(day),value["subject"])
                        elif typ=="event":
                            from jeehub.schedule import update
                            event=value["event"]
                            date.fromisoformat(event["day"])
                            update(event)
                        elif typ=="upload":
                            result=receive_upload(value)
                            pending=True
                        elif typ=="work-label":
                            from jeehub.workcheck import feedback
                            feedback(value["day"],value["question"],value["selected"],value["answer"])
                        elif typ=="approve":
                            run=setting(db,"cloud-ask:"+value["requestId"])
                            if not run or not isinstance(value.get("accept"),bool):
                                raise ValueError("Unknown approval")
                            agent.approve(run,value["accept"])
                            pending=True
                        else:raise ValueError("Unknown change")
                        put_setting(db,marker,True)
                        if typ!="approve":write(ident,{"state":"applied"})
                    except Exception as exc:
                        write(ident,{"state":"error","answer":str(exc)[:300]})
                        put_setting(db,marker,True)
                else:
                    if not saved:
                        value=read(kind,ident)
                        run=agent.start(value["question"])["id"]
                        put_setting(db,marker,run);saved=run
                    result=agent.get(saved)
                    if result["state"] in ("queued","running"):pending=True
                    summary={k:result.get(k) for k in ("state","answer","proposal")}
                    digest=hashlib.sha256(json.dumps(summary,sort_keys=True).encode()).hexdigest()
                    if setting(db,"cloud-result-hash:"+ident)!=digest:
                        write(ident,summary);put_setting(db,"cloud-result-hash:"+ident,digest)
            put_setting(db,"cloud-signal",signal)
            put_setting(db,"cloud-pending",pending)
        finally:db.close()
if __name__=="__main__":main()
