"""Relocate a copied hub database and JSON metadata. Run before starting services."""
import json
import os
import sqlite3
import sys
from pathlib import Path

base = Path(sys.argv[1]).resolve()
meta = json.loads((base/"migration.json").read_text())
old = meta["study"]
new = str(base/"study")
home = base/"study/StudyHub"
database = home/"hub.sqlite3"
if not database.is_file():
    raise SystemExit("Copied hub database missing")
with sqlite3.connect(database) as db:
    tables = db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()
    quote = lambda s: '"' + s.replace('"','""') + '"'
    for (table,) in tables:
        for col in db.execute("PRAGMA table_info("+quote(table)+")").fetchall():
            if col[2].upper() not in ("TEXT",""):
                continue
            t,c=quote(table),quote(col[1])
            db.execute(f"UPDATE {t} SET {c}=replace({c},?,?) WHERE typeof({c})='text' AND instr({c},?)>0",
                       (old,new,old))
    if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise SystemExit("Database integrity check failed")
# Only metadata is rewritten. Source PDFs and packet PDFs stay byte-identical.
for folder in ("Daily","Superseded","Draft Packets","Diagnostics"):
    root=home/folder
    if not root.exists():continue
    for path in root.rglob("*.json"):
        raw=path.read_text()
        if old in raw:
            tmp=path.with_suffix(path.suffix+".tmp")
            tmp.write_text(raw.replace(old,new))
            os.replace(tmp,path)
print("Paths relocated. Review readiness before enabling workers.")
