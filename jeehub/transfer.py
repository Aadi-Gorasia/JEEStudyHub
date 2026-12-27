"""Taildrop delivery and intake for the configured personal iPad."""
import json
import os
import re
import shutil
import subprocess
import tempfile
from datetime import date, timedelta
from pathlib import Path
from .store import HOME, connect, job, lock, now, setting
from .review import inspect_upload

TS=shutil.which("tailscale") or next((p for p in ("/usr/local/bin/tailscale","/opt/homebrew/bin/tailscale",
                      "/Applications/Tailscale.app/Contents/MacOS/Tailscale") if Path(p).is_file()),None)

def command(args,timeout=60):
    if not TS:raise RuntimeError("Tailscale CLI is unavailable")
    return subprocess.run([TS,*args],capture_output=True,text=True,timeout=timeout)

def tick():
    with lock("transfer"):
        db=connect()
        try:
            inbox=HOME/"Taildrop Inbox";inbox.mkdir(parents=True,exist_ok=True)
            p=command(["file","get","--conflict=rename",str(inbox)])
            if p.returncode:raise RuntimeError(p.stderr.strip()[:200] or "Taildrop receive failed")
            for f in inbox.iterdir():
                if not f.is_file():continue
                m=re.search(r"\b(\d{4}-\d{2}-\d{2})\b",f.name)
                try:
                    if f.suffix.lower()!=".pdf" or not m:raise ValueError("Unrecognized filename")
                    inspect_upload(m[1],f.read_bytes())
                    dest=HOME/"Taildrop Imported"
                except Exception:
                    dest=HOME/"Needs Review"
                dest.mkdir(parents=True,exist_ok=True)
                target=dest/f.name
                if target.exists():target=dest/(now().strftime("%H%M%S%f")+"-"+f.name)
                shutil.move(str(f),str(target))
            peer=setting(db,"taildrop_peer",None)
            if not peer:raise RuntimeError("Configure the personal iPad with the installer")
            p=command(["status","--json"])
            if p.returncode:raise RuntimeError("Tailscale status unavailable")
            peers=json.loads(p.stdout).get("Peer") or {}
            matches=[v for v in peers.values() if v.get("HostName")==peer and v.get("OS")=="iOS" and v.get("Online")]
            if len(matches)!=1:raise RuntimeError("Configured iPad is offline or unavailable")
            sent=0
            for row in db.execute("SELECT * FROM packets WHERE day BETWEEN ? AND ?",
                                  (str(now().date()),str(now().date()+timedelta(days=1)))).fetchall():
                from .store import sha,put_setting
                day=row["day"]
                files=[("taildrop:"+day,Path(row["path"]),"JEE-"+day+".pdf"),
                       ("taildrop-sources:"+day,HOME/"Sources"/day/"Sources.pdf","JEE-Sources-"+day+".pdf"),
                       ("taildrop-answers:"+day,HOME/"Answer Keys"/(day+".pdf"),"JEE-Answers-"+day+".pdf")]
                for key,source,name in files:
                    if not source.is_file():continue
                    h=sha(source)
                    if setting(db,key)==h:continue
                    if key.startswith("taildrop:") and setting(db,key):
                        name=name[:-4]+"-"+h[:6]+".pdf"
                    with tempfile.TemporaryDirectory(dir=HOME) as tmp:
                        file=Path(tmp)/name
                        shutil.copyfile(source,file)
                        target=matches[0]["TailscaleIPs"][0]
                        result=command(["file","cp",str(file),target+":"],120)
                        if result.returncode:raise RuntimeError(result.stderr.strip()[:200] or "Taildrop delivery failed")
                    put_setting(db,key,h);sent+=1
            job(db,"transfer","ok",f"Taildrop checked, {sent} packets sent")
            return sent
        except Exception as exc:
            job(db,"transfer","attention",str(exc)[:300]);raise
        finally:db.close()
