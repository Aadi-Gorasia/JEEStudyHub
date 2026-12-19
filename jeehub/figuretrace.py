"""Create source-traced vector figure drafts on the Mac. Never auto-approve."""
import base64
import json
import subprocess
import re
from datetime import timedelta
from pathlib import Path
import pymupdf as pdf
from . import typeset
from .store import HOME,connect,job,lock,now
from .ocr import tesseract_path

def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS figure_traces(
      key TEXT PRIMARY KEY,state TEXT,error TEXT,revision TEXT,updated TEXT)""")

def trace(row,scale=2):
    python=HOME/"bin/pix2text-env/bin/python"
    tess=tesseract_path()
    if not python.is_file() or not tess:raise RuntimeError("Local tracing tools missing")
    doc,page,rect=typeset.source_page(row)
    try:
        png=page.get_pixmap(matrix=pdf.Matrix(scale,scale),clip=rect,alpha=False,
                            annots=False).tobytes("png")
    finally:doc.close()
    script=Path(__file__).resolve().parent.parent/"scripts/trace_figure.py"
    payload=json.dumps({"png":base64.b64encode(png).decode(),"tesseract":tess})
    result=subprocess.run([str(python),str(script)],input=payload,capture_output=True,
                          text=True,timeout=70)
    if result.returncode:raise RuntimeError("Local figure tracing failed")
    obj=json.loads(result.stdout)
    if "error" in obj:raise ValueError(obj["error"])
    return obj["trace"]

def tick():
    with lock("figure-trace"):
        db=connect()
        try:
            typeset.schema(db);schema(db)
            day=now().date()
            rows=db.execute("""SELECT j.*,q.text source_text,a.day
               FROM typeset_jobs j JOIN questions q ON q.id=j.question
               LEFT JOIN assigned a ON a.question=j.question
               LEFT JOIN figure_traces f ON f.key=j.key
               WHERE f.key IS NULL AND j.state IN ('original','pending')
                 AND EXISTS (SELECT 1 FROM typeset_drafts d WHERE d.key=j.key AND d.state='pending')
                 AND (lower(q.text) LIKE '%figure%' OR lower(q.text) LIKE '%shown%'
                   OR lower(q.text) LIKE '%diagram%' OR lower(q.text) LIKE '%picture%'
                   OR lower(q.text) LIKE '%graph%')
               ORDER BY CASE WHEN a.day=? THEN 0 WHEN a.day=? THEN 1 ELSE 2 END,j.updated
               LIMIT 6""",(str(day+timedelta(days=1)),str(day))).fetchall()
            done=failed=0
            for r in rows:
                try:
                    # Preserve the most recent transcribed body, replacing only the figure.
                    draft=db.execute("""SELECT spec FROM typeset_drafts WHERE key=? AND state='pending'
                       ORDER BY created DESC LIMIT 1""",(r["key"],)).fetchone()
                    body=json.loads(draft[0])["body"]
                    spec=typeset.validate_spec({"body":body,"diagram":[trace(dict(r))]})
                    typeset.figure_check(spec)
                    rev=typeset.revision(r["key"],spec)
                    db.execute("INSERT OR IGNORE INTO typeset_drafts VALUES(?,?,?,'pending',?,NULL)",
                      (rev,r["key"],json.dumps(spec,ensure_ascii=False),now().isoformat()))
                    state="pending";error=None;done+=1
                except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as exc:
                    state="failed";error=str(exc)[:160];rev=None;failed+=1
                db.execute("INSERT INTO figure_traces VALUES(?,?,?,?,?)",
                  (r["key"],state,error,rev,now().isoformat()))
                db.commit()
            job(db,"figure-trace","attention" if failed else "ok",
                f"Source traces: {done} drafts, {failed} failed")
            return done
        finally:db.close()
