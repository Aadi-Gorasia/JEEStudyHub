"""Resolve printed answer references independently of packet publication."""
import json
from datetime import timedelta
from pathlib import Path
from .store import connect,job,lock,now,setting,put_setting,sha
from .planner import DAILY

def tick():
    with lock("answer-refs"):
        db=connect()
        try:
            for day in (now().date(),now().date()+timedelta(days=1)):
                manifest=DAILY/str(day)/"manifest.json"
                if not manifest.is_file():continue
                version=sha(manifest)
                if setting(db,"answer-refs:"+str(day))==version:continue
                from .keys import make
                make(day,json.loads(manifest.read_text())["questions"],resolve=True)
                put_setting(db,"answer-refs:"+str(day),version)
            job(db,"answer-refs","ok","Answer reference checks complete")
        finally:db.close()
