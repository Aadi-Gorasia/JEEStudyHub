"""Copy a study hub to a NEW SSH destination. Never disables the Mac installation."""
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from jeehub.store import STUDY, HOME, PRIVATE
ROOT=Path(__file__).resolve().parent.parent

def run(*args):
    subprocess.run(args,check=True)

def backup(src,dst):
    with sqlite3.connect(src.as_uri()+"?mode=ro",uri=True) as a:
        with sqlite3.connect(dst) as b:a.backup(b)
    os.chmod(dst,0o600)

if len(sys.argv)!=2 or not re.fullmatch(r"[a-zA-Z0-9_-]+@[a-zA-Z0-9.-]+",sys.argv[1]):
    raise SystemExit("Usage: python scripts/cloud_copy.py user@server")
host=sys.argv[1]
# Refuse to overwrite an earlier migration or an active deployment.
run("ssh",host,"test ! -e jeehub-migration && mkdir -m 700 jeehub-migration")
run("ssh",host,"mkdir -m 700 jeehub-migration/app jeehub-migration/study jeehub-migration/private")
dest=host+":jeehub-migration/"
with tempfile.TemporaryDirectory() as tmp:
    tmp=Path(tmp)
    (tmp/"migration.json").write_text(json.dumps({"study":str(STUDY)}))
    backup(HOME/"hub.sqlite3",tmp/"hub.sqlite3")
    backup(PRIVATE/"telegram.session",tmp/"telegram.session")
    run("rsync","-a","--chmod=F600",str(tmp/"telegram.session"),dest+"private/telegram.session")
    run("rsync","-a","--chmod=F600",str(PRIVATE/"telegram.json"),dest+"private/telegram.json")
    run("rsync","-a","--exclude=.git","--exclude=.venv","--exclude=__pycache__",
        "--exclude=.DS_Store",str(ROOT)+"/",dest+"app/")
    roots=[STUDY/name for name in ("StudyHub","Modules","BT Telegram Import","Physics",
            "Chemistry","Math","Test Series") if (STUDY/name).exists()]
    run("rsync","-a","--exclude=/StudyHub/hub.sqlite3*","--exclude=/StudyHub/bin/",
        "--exclude=/StudyHub/Logs/","--exclude=.DS_Store",*(str(p) for p in roots),dest+"study/")
    run("rsync","-a",str(tmp/"hub.sqlite3"),dest+"study/StudyHub/hub.sqlite3")
    run("rsync","-a",str(tmp/"migration.json"),dest+"migration.json")
run("ssh",host,"cd jeehub-migration && python3 app/scripts/cloud_restore_paths.py \"$PWD\"")
print("Copy complete. Follow deploy/cloud/README.md to install and verify. Mac remains active.")
