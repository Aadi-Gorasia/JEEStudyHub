"""Export a bounded, private snapshot to the edge service. Dry run by default.

No Telegram sessions, API keys, original PDFs, or local paths are exported.
Question text is unapproved by default. Supply a separately reviewed JSON list
of question IDs via --approved to publish those text-only questions.
"""
import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
import urllib.request
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from jeehub.store import DB, now
from jeehub.homework import references

SUBJECTS = ("Physics", "Chemistry", "Mathematics")

def send(base, token, route, rows):
    req = urllib.request.Request(base + route, data=json.dumps(rows).encode(),
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json", "User-Agent": "JEEStudyHub/1.0"})
    with urllib.request.urlopen(req, timeout=90) as response:
        return json.load(response)

def main():
    parser = argparse.ArgumentParser()
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--upload", action="store_true")
    mode.add_argument("--sql", type=Path, help="Write a private SQL import for Wrangler")
    parser.add_argument("--approved", type=Path, help="JSON array of reviewed text-only question IDs")
    args = parser.parse_args()
    approved = set(json.loads(args.approved.read_text())) if args.approved else set()
    base = os.environ.get("JEEHUB_EDGE_URL", "").rstrip("/")
    token = os.environ.get("JEEHUB_EDGE_TOKEN", "")
    if args.upload and (not base.startswith("https://") or len(token)<32):
        parser.error("Set an HTTPS JEEHUB_EDGE_URL and a private JEEHUB_EDGE_TOKEN of at least 32 characters")
    db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    sqlfile = None
    if args.sql:
        fd=os.open(args.sql,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        sqlfile=os.fdopen(fd,"w",encoding="utf-8")
    def sqlquote(value):
        if value is None:return "NULL"
        if isinstance(value,int):return str(value)
        if "\x00" in value:raise ValueError("NUL in export")
        return "'" + value.replace("'","''") + "'"
    counts = {"questions": 0, "ready": 0, "events": 0, "history": 0}
    buffers = {"questions": [], "events": [], "history": []}
    def flush(kind):
        rows = buffers[kind]
        if rows and args.upload:
            send(base, token, "/v1/" + kind, rows)
        if sqlfile:
            columns={"questions":("id","fingerprint","subject","chapter","kind","text","source","answer","seconds","ready"),
                     "events":("id","day","kind","subject","topic","start","end"),
                     "history":("fingerprint","question","day")}[kind]
            table="issued" if kind=="history" else kind
            for row in rows:
                values=",".join(sqlquote(row.get(k)) for k in columns)
                names=",".join(columns)
                if kind=="events":
                    values+=",'1970-01-01T00:00:00Z'";names+=",updated"
                sqlfile.write(f"INSERT OR REPLACE INTO {table} ({names}) VALUES ({values});\n")
        buffers[kind] = []
    def add(kind, value):
        counts[kind] += 1
        buffers[kind].append(value)
        if len(buffers[kind]) == 50:
            flush(kind)
    try:
        for row in db.execute("""SELECT q.*,d.subject,d.kind FROM questions q
          JOIN documents d ON d.hash=q.doc JOIN verified_pages v ON v.doc=q.doc AND v.page=q.page
          WHERE d.kind IN ('module','dpp','practice','book') AND q.chapter IS NOT NULL"""):
            if row["subject"] not in SUBJECTS: continue
            text = (row["text"] or "").strip()
            if not text or len(text)>10000: continue
            fp = row["fingerprint"] or hashlib.sha256(text.encode()).hexdigest()
            safe = not re.search(r"[^\x20-\x7e\n]", text)
            ready = int(row["id"] in approved and safe)
            counts["ready"] += ready
            # Opaque document hash plus page and number identifies the source exactly.
            source = f'Doc {row["doc"]} p{row["page"]} Q{row["number"]}'
            add("questions", {"id":row["id"],"fingerprint":fp,"subject":row["subject"],
                "chapter":row["chapter"],"kind":row["kind"],"text":text,"source":source,
                "seconds":300,"ready":ready,"answer":None})
        for row in db.execute("SELECT * FROM events WHERE kind IN ('class','test','revision','homework')"):
            if row["subject"] not in SUBJECTS or not row["topic"] or not row["day"]:continue
            def timepart(v):
                m=re.search(r"(?:^|T)([0-2]\d:[0-5]\d)",v or "")
                return m[1] if m else None
            add("events", {"id":row["id"],"day":row["day"],"kind":row["kind"],
                "subject":row["subject"],"topic":row["topic"],
                "start":timepart(row["start"]),"end":timepart(row["end"])})
        today=now().date()
        for offset in range(30,-1,-1):
            d=today-timedelta(days=offset)
            for subject,hw in references(db,d).items():
                if not hw["chapter"]:continue
                ident="hw:"+hw["message"].replace("-","n")
                add("events", {"id":ident,"day":hw["sent"][:10],"kind":"homework",
                    "subject":subject,"topic":hw["chapter"],"start":None,"end":None})
        for row in db.execute("SELECT * FROM assigned WHERE fingerprint IS NOT NULL AND fingerprint<>''"):
            add("history", {"fingerprint":row["fingerprint"],"question":row["question"],"day":row["day"]})
        for kind in buffers:flush(kind)
    finally:
        db.close()
        if sqlfile:sqlfile.close()
    print(json.dumps({"mode":"uploaded" if args.upload else "sql" if args.sql else "dry-run",**counts},indent=2))

if __name__=="__main__":
    main()
