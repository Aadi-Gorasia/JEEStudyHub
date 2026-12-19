"""Optional offline mathematical OCR. All output requires source review."""
import base64
import json
import os
import re
import subprocess
from pathlib import Path
import pymupdf as pdf
from .store import HOME, connect, job, lock, now
from . import typeset

def python_path():
    p=HOME/"bin/pix2text-env/bin/python"
    return str(p) if p.is_file() else None

def environment():
    return {**os.environ,"PIX2TEXT_HOME":str(HOME/"Models/Pix2Text"),
        "HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1","WANDB_MODE":"disabled",
        "OMP_NUM_THREADS":"2","OPENBLAS_NUM_THREADS":"2"}

def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS math_reads(
      key TEXT PRIMARY KEY,state TEXT,raw TEXT,error TEXT,updated TEXT,
      attempts INTEGER DEFAULT 1)""")
    if "attempts" not in {r[1] for r in db.execute("PRAGMA table_info(math_reads)")}:
        db.execute("ALTER TABLE math_reads ADD COLUMN attempts INTEGER DEFAULT 1")

def draft_spec(raw):
    """Translate only the supported subset of LaTeX. Never infer missing symbols."""
    if not isinstance(raw,str) or len(raw)>4000:return None
    raw=raw.strip().replace(r"\&","&")
    if not raw or re.search(r"!?\[|\\(?:begin|end|include|text|texttt|phantom|bar|big|Big)",raw):
        return None
    # Strip presentation-only LaTeX wrappers. The result is a draft requiring review.
    raw=re.sub(r"\\(?:mathrm|mathbf|operatorname)(?=\{)","",raw)
    raw=re.sub(r"\\(?:left|right)\b","",raw)
    raw=re.sub(r"\\[,;! ]|~","",raw)
    raw=raw.replace("$$","$")
    if raw.count("$")%2:return None
    def convert(m):
        expr=m[1].strip()
        expr=re.sub(r"(?<=\d)\s+(?=\d)", "",expr)
        return " [["+expr+"]] "
    body=re.sub(r"\$([^$]+)\$",convert,raw)
    body=typeset.canonical(body)
    try:
        spec=typeset.validate_spec({"body":body,"diagram":None})
        typeset.figure_check(spec)
        return spec
    except (ValueError,RuntimeError):return None

def tick(limit=6):
    limit=max(1,min(100,int(limit)))
    with lock("math-reader"):
        db=connect()
        try:
            typeset.schema(db);schema(db)
            python=python_path()
            if not python:
                job(db,"math-reader","attention","Pix2Text environment missing");return 0
            rows=db.execute("""SELECT j.* FROM typeset_jobs j
              LEFT JOIN math_reads m ON m.key=j.key
              WHERE j.state='original' AND (m.key IS NULL OR
                (m.state='failed' AND m.attempts<3 AND
                 julianday(m.updated)<julianday('now','-1 hour')))
              ORDER BY CASE WHEN EXISTS (SELECT 1 FROM assigned a WHERE a.question=j.question
                AND a.day=?) THEN 0 ELSE 1 END,j.updated DESC LIMIT ?""",
              (str(now().date()+__import__("datetime").timedelta(days=1)),limit)).fetchall()
            if not rows:
                job(db,"math-reader","ok","No new mathematical drafts waiting");return 0
            payload=[];errors={}
            for row in rows:
                try:
                    src,page,rect=typeset.source_page(dict(row))
                    try:
                        png=page.get_pixmap(matrix=pdf.Matrix(2.5,2.5),clip=rect,
                            colorspace=pdf.csRGB,alpha=False,annots=False).tobytes("png")
                    finally:src.close()
                    payload.append(json.dumps({"key":row["key"],"png":base64.b64encode(png).decode()}))
                except Exception as exc:errors[row["key"]]=str(exc)[:160]
            results={}
            if payload:
                script=Path(__file__).resolve().parent.parent/"scripts/pix2text_worker.py"
                try:
                    p=subprocess.run([python,str(script)],input="\n".join(payload)+"\n",
                        capture_output=True,text=True,timeout=max(240,limit*15),env=environment())
                    if p.returncode:raise RuntimeError(p.stderr[-250:])
                    for line in p.stdout.splitlines():
                        try:
                            item=json.loads(line);results[item["key"]]=item
                        except (ValueError,KeyError):continue
                except (OSError,RuntimeError,subprocess.TimeoutExpired) as exc:
                    for row in rows:errors[row["key"]]=str(exc)[:160]
            pending=unsupported=failed=0
            for row in rows:
                key=row["key"];item=results.get(key,{})
                raw=item.get("raw","");error=errors.get(key) or item.get("error")
                if error or not raw:
                    state="failed";failed+=1;error=error or "No reader output"
                else:
                    spec=draft_spec(raw)
                    if spec:
                        rev=typeset.revision(key,spec)
                        db.execute("INSERT OR IGNORE INTO typeset_drafts VALUES(?,?,?,'pending',?,NULL)",
                            (rev,key,json.dumps(spec,ensure_ascii=False),now().isoformat()))
                        state="pending";pending+=1
                    else:
                        state="unsupported";unsupported+=1;error="Notation outside supported renderer"
                db.execute("""INSERT OR REPLACE INTO math_reads(key,state,raw,error,updated,attempts)
                    VALUES(?,?,?,?,?,COALESCE((SELECT attempts+1 FROM math_reads WHERE key=?),1))""",
                           (key,state,raw,error,now().isoformat(),key))
            db.commit()
            job(db,"math-reader","attention" if failed else "ok",
                f"Pix2Text: {pending} review drafts, {unsupported} unsupported, {failed} failed")
            return len(rows)
        finally:db.close()
