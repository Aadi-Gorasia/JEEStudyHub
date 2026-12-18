"""Consistent local SQLite snapshots for recovery."""
import os
import sqlite3
import tempfile
from .store import HOME, DB, now

def snapshot():
    dest=HOME/"Recovery";dest.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=dest,suffix=".sqlite3")
    os.close(fd)
    try:
        with sqlite3.connect(DB,timeout=30) as source, sqlite3.connect(tmp) as target:
            source.backup(target)
        path=dest/("Hub-"+str(now().date())+".sqlite3")
        os.replace(tmp,path)
        return path
    finally:
        from pathlib import Path
        Path(tmp).unlink(missing_ok=True)
