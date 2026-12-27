from __future__ import annotations
import contextlib
import hashlib
import json
import os
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
HOME = Path(os.environ.get("JEEHUB_HOME", str(Path.home() / "Study/JEE Prep/StudyHub"))).expanduser()
STUDY = HOME.parent
ARCHIVE = STUDY / "BT Telegram Import"
MODULES = STUDY / "Modules"
PRIVATE = Path(os.environ.get("JEEHUB_PRIVATE", str(Path.home() / "Library/Application Support/JEEStudyHub"))).expanduser()
DB = HOME / "hub.sqlite3"

def now():
    return datetime.now(IST)

def connect():
    HOME.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS documents(
      hash TEXT PRIMARY KEY, path TEXT NOT NULL, subject TEXT, kind TEXT NOT NULL,
      title TEXT NOT NULL, sent TEXT, chapter TEXT, pages INTEGER DEFAULT 0,
      cursor INTEGER DEFAULT 0, state TEXT DEFAULT 'new', error TEXT);
    CREATE TABLE IF NOT EXISTS page_hints(
      doc TEXT NOT NULL, page INTEGER NOT NULL, chapter TEXT NOT NULL,
      PRIMARY KEY(doc,page));
    CREATE TABLE IF NOT EXISTS questions(
      id TEXT PRIMARY KEY, doc TEXT NOT NULL REFERENCES documents(hash),
      page INTEGER NOT NULL, number INTEGER NOT NULL, box TEXT NOT NULL,
      text TEXT NOT NULL, fingerprint TEXT NOT NULL, chapter TEXT, evidence TEXT);
    CREATE INDEX IF NOT EXISTS q_doc ON questions(doc);
    CREATE INDEX IF NOT EXISTS q_fp ON questions(fingerprint);
    CREATE TABLE IF NOT EXISTS verified_pages(
      doc TEXT, page INTEGER, regions TEXT NOT NULL, PRIMARY KEY(doc,page));
    CREATE TABLE IF NOT EXISTS messages(
      chat INTEGER, id INTEGER, sent TEXT, text TEXT, name TEXT, path TEXT,
      PRIMARY KEY(chat,id));
    CREATE TABLE IF NOT EXISTS checkpoints(chat INTEGER PRIMARY KEY, last_id INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS events(
      id TEXT PRIMARY KEY, day TEXT, kind TEXT, subject TEXT, topic TEXT,
      start TEXT, end TEXT, evidence TEXT, source TEXT, updated TEXT);
    CREATE TABLE IF NOT EXISTS packets(
      day TEXT PRIMARY KEY, path TEXT NOT NULL, manifest TEXT NOT NULL, created TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS assigned(
      question TEXT PRIMARY KEY REFERENCES questions(id), fingerprint TEXT, day TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS assigned_fp ON assigned(fingerprint);
    CREATE TABLE IF NOT EXISTS submissions(
      day TEXT PRIMARY KEY, path TEXT, state TEXT, attempts TEXT, updated TEXT);
    CREATE TABLE IF NOT EXISTS performance(
      question TEXT PRIMARY KEY, day TEXT NOT NULL, subject TEXT NOT NULL,
      chapter TEXT, result TEXT NOT NULL, due TEXT, updated TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS reports(
      period TEXT PRIMARY KEY, path TEXT, updated TEXT);
    CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS jobs(name TEXT PRIMARY KEY, state TEXT, detail TEXT, updated TEXT);
    """)
    return db

def job(db, name, state, detail):
    db.execute("INSERT OR REPLACE INTO jobs VALUES(?,?,?,?)",
               (name, state, detail, now().isoformat()))
    db.commit()

def setting(db, key, default=None):
    row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default

def put_setting(db, key, value):
    db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (key,json.dumps(value)))
    db.commit()

def sha(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""): h.update(chunk)
    return h.hexdigest()

def atomic(path, data):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        Path(tmp).unlink(missing_ok=True)

@contextlib.contextmanager
def lock(name):
    import fcntl
    HOME.mkdir(parents=True,exist_ok=True)
    with (HOME/(name+".lock")).open("a") as f:
        try: fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: raise RuntimeError(name+" is already running")
        try: yield
        finally: fcntl.flock(f,fcntl.LOCK_UN)

def fingerprint(text):
    import re
    normalized=" ".join(re.findall(r"[a-z0-9]+", (text or "").lower()))
    return hashlib.sha256(normalized.encode()).hexdigest() if len(normalized)>35 else ""

def qid(doc, page, number):
    return f"{doc}:p{page}:q{number}"
