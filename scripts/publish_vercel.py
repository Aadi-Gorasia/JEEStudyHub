"""Publish only an encrypted, read-only study snapshot to Vercel."""
import argparse
import base64
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
from jeehub.store import PRIVATE, HOME, connect, now, sha
from jeehub.dashboard import status

p=argparse.ArgumentParser()
p.add_argument("--force",action="store_true")
a=p.parse_args()
PRIVATE.mkdir(parents=True,exist_ok=True,mode=0o700)
keyfile=PRIVATE/"vercel-vault-key"
if not keyfile.exists():
    fd=os.open(keyfile,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w") as f:f.write(secrets.token_urlsafe(24))
key=keyfile.read_text().strip()
saltfile=PRIVATE/"vercel-vault-salt"
if not saltfile.exists():
    fd=os.open(saltfile,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"wb") as f:f.write(secrets.token_bytes(16))
salt=base64.b64encode(saltfile.read_bytes()).decode()
s=status()
today=now().date()
dates={str(today+timedelta(days=i)) for i in range(-2,2)}
db=connect()
try:
    rows=[dict(r) for r in db.execute("SELECT day,path FROM packets ORDER BY day DESC") if r["day"] in dates]
finally:db.close()
packets=[]
files={}
for row in rows:
    path=Path(row["path"])
    if not path.is_file():continue
    meta=next((p for p in s["packets"] if p["day"]==row["day"]),None)
    if not meta:continue
    files[row["day"]]=path
    packets.append({k:meta.get(k) for k in ("day","count","subjects","warnings","submission")}|
                   {"sha256":sha(path)})
def fields(rows,keys):
    return [{k:r.get(k) for k in keys} for r in rows]
snapshot={"packets":packets,"focus":s["focus"],
  "events":fields(s["events"],("id","day","kind","subject","topic","start","end")),
  "tests":fields(s["tests"],("day","subject","topic")),
  "homework":fields(s["homework_summary"],("subject","chapter","items","sent"))}
cloud=None
if (PRIVATE/"edge-desk-token").exists() and (PRIVATE/"edge-url").exists():
    cloud={"url":(PRIVATE/"edge-url").read_text().strip(),
           "token":(PRIVATE/"edge-desk-token").read_text().strip()}
serialized=json.dumps(snapshot,sort_keys=True,ensure_ascii=False).encode()
asset_hash=hashlib.sha256()
for asset in sorted((ROOT/"deploy/vercel").rglob("*")):
    if asset.is_file():asset_hash.update(asset.read_bytes())
fingerprint=hashlib.sha256(serialized+hashlib.sha256(key.encode()).digest()+
                           salt.encode()+hashlib.sha256(json.dumps(cloud,sort_keys=True).encode()).digest()+asset_hash.digest()).hexdigest()
stamp=PRIVATE/"vercel-published.json"
if stamp.exists() and not a.force:
    try:
        if json.loads(stamp.read_text())["fingerprint"]==fingerprint:
            print("Snapshot unchanged");sys.exit(0)
    except (ValueError,KeyError):pass
npx=shutil.which("npx")
if not npx:raise SystemExit("npx is required")
with tempfile.TemporaryDirectory(prefix="study-hub-publish-") as tmp:
    tmp=Path(tmp);raw=tmp/"raw";raw.mkdir(mode=0o700)
    site=tmp/"site";shutil.copytree(ROOT/"deploy/vercel/site",site)
    (raw/"status.bin").write_text(json.dumps({**snapshot,"generated":now().isoformat()},ensure_ascii=False))
    if cloud:(raw/"cloud.bin").write_text(json.dumps(cloud))
    for day,path in files.items():shutil.copyfile(path,raw/(day+".bin"))
    subprocess.run([shutil.which("node") or "node",str(ROOT/"deploy/vercel/encrypt.cjs"),
                    str(raw),str(site/"vault")],env={**os.environ,"JEEHUB_VAULT_KEY":key,"JEEHUB_VAULT_SALT":salt},check=True)
    project=os.environ.get("JEEHUB_VERCEL_PROJECT","study-desk-private-aadi")
    cmd=[npx,"--yes","vercel@latest","deploy",str(site),"--prod","--yes",
         "--project",project,"--create-if-missing"]
    result=subprocess.run(cmd,cwd=site,capture_output=True,text=True,timeout=900)
    if result.returncode:
        raise SystemExit("Vercel deployment failed: "+result.stderr[-1500:])
    url="https://"+project+".vercel.app"
    data={"fingerprint":fingerprint,"url":url,"published":now().isoformat()}
    stamp.write_text(json.dumps(data));os.chmod(stamp,0o600)
    print("Published",url)
