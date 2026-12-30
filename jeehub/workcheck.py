"""Local, incremental visual review. Model suggestions require student confirmation."""
import base64
import hashlib
import json
import os
import urllib.request
import urllib.error
from pathlib import Path
import pymupdf as pdf
from .store import connect, lock, job, now, setting

SOLVE_PROMPT="""Solve this printed JEE question independently. First identify every
given quantity, equation and condition. Write the governing equations and substitute
the given values. If displacement depends on time, check velocity and acceleration
and whether the reference frame changes. Verify the result against the options.
Return JSON with answer (A, B, C, D or null), reason (at most three concise
sentences with the calculation and final option), and
uncertain (boolean). Use null when unreadable, numerical or multiple-correct.
Never invent a matching option."""

def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS work_checks(
      day TEXT, question TEXT, submission_hash TEXT, state TEXT, detail TEXT,
      attempts INTEGER, updated TEXT, PRIMARY KEY(day,question,submission_hash))""")

def crop(doc, place):
    x,y,w,h=(place[k] for k in ("x","y","width","height"))
    rect=pdf.Rect(x+3,y+28,x+w-3,y+h-4)
    return base64.b64encode(doc[place["page"]].get_pixmap(
        matrix=pdf.Matrix(1.6,1.6),clip=rect,alpha=False,annots=True).tobytes("png")).decode()

def ask(model, prompt, images):
    fields=({"answer":{"enum":["A","B","C","D",None]},"reason":{"type":"string"},
             "uncertain":{"type":"boolean"}} if prompt.startswith("Solve this") else
            {"selected":{"enum":["A","B","C","D",None]},"evidence":{"type":"string"}})
    schema={"type":"object","properties":fields,"required":list(fields)}
    payload={"model":model,"prompt":prompt,"images":images,"stream":False,"think":False,
             "format":schema,"options":{"temperature":0,"num_predict":500}}
    req=urllib.request.Request("http://127.0.0.1:11434/api/generate",
        data=json.dumps(payload).encode(),headers={"Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=420) as response:
            return json.loads(json.load(response)["response"])
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"{model}: HTTP {exc.code}: {exc.read().decode(errors='replace')[:200]}") from exc

class CloudDeferred(RuntimeError):
    """Cloud-only checking is unavailable; retry without using local inference."""

def check(original, submitted, example=None):
    from . import cloud_ai
    config=cloud_ai.config()
    cloud=bool(config)
    fallback=None
    if cloud:example=None  # Keep cloud requests small and omit unrelated student work.
    reader=os.environ.get("JEEHUB_READ_MODEL","qwen2.5vl:3b")
    solver=os.environ.get("JEEHUB_SOLVE_MODEL","qwen2.5vl:3b")
    prefix=""
    images=[original,submitted]
    if example:
        a,b,label=example
        images=[a,b,original,submitted]
        prefix=f"Images 1 and 2 are a verified example with final selection {label}. Images 3 and 4 are the new blank and marked question. Read only the new question. "
    def request(model,prompt,images):
        nonlocal cloud,fallback
        if cloud:
            try:return cloud_ai.ask(prompt,images)
            except (OSError,ValueError,KeyError,IndexError,RuntimeError) as exc:
                if config.get("cloud_only"):
                    raise CloudDeferred("Cloud checking unavailable; waiting for the next retry") from exc
                fallback=type(exc).__name__
                cloud=False
        return ask(model,prompt,images)
    read=request(reader, prefix+"""Compare the blank printed question and the student's marked copy.
Read ONLY the student's final selected option. Ignore printed text and intermediate workings.
If no clear single final selection, multiple selections, numerical answer or ambiguous marks,
return selected null. Return JSON {"selected": "A" or "B" or "C" or "D" or null,
"evidence": "brief description of the actual handwritten mark"}. Never solve the question.""",
             images)
    selected=read.get("selected")
    if selected not in ("A","B","C","D"):
        return {"selected":None,"evidence":str(read.get("evidence",""))[:400],"reason":"No clear single option",
                "provider":"cloudflare" if cloud else "ollama"}
    answer=request(solver,SOLVE_PROMPT,[original])
    predicted=answer.get("answer")
    if predicted not in ("A","B","C","D"):predicted=None
    import re
    mentioned=set(re.findall(r"\b(?:option|answer)\s*[:(]?\s*([ABCD])\b",
                             str(answer.get("reason","")),re.I))
    if predicted and any(letter.upper()!=predicted for letter in mentioned):
        answer["uncertain"]=True
    return {"selected":selected,"predicted":predicted,"evidence":str(read.get("evidence",""))[:400],
            "reason":str(answer.get("reason",""))[:1600],
            "provider":"cloudflare" if cloud else "ollama","cloud_fallback":fallback,
            "uncertain":answer.get("uncertain") is not False or predicted is None}

def feedback(day, question, selected, answer):
    if selected not in ("A","B","C","D") or answer not in ("A","B","C","D"):
        raise ValueError("Choose both options")
    db=connect()
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS work_labels(
          day TEXT, question TEXT, digest TEXT, selected TEXT, answer TEXT, updated TEXT,
          PRIMARY KEY(day,question,digest))""")
        sub=db.execute("SELECT * FROM submissions WHERE day=?",(day,)).fetchone()
        if not sub or question not in json.loads(sub["attempts"]):raise ValueError("Marked question not found")
        digest=hashlib.sha256(Path(sub["path"]).read_bytes()).hexdigest()
        db.execute("INSERT OR REPLACE INTO work_labels VALUES(?,?,?,?,?,?)",
            (day,question,digest,selected,answer,now().isoformat()))
        db.commit()
    finally:db.close()
    from .learning import save
    save(day,{question:"right" if selected==answer else "wrong"})

def example_for(db, exclude):
    try:
        row=db.execute("""SELECT * FROM work_labels WHERE question<>? ORDER BY updated DESC LIMIT 1""",(exclude,)).fetchone()
        if not row:return None
        sub=db.execute("SELECT * FROM submissions WHERE day=?",(row["day"],)).fetchone()
        packet=db.execute("SELECT manifest FROM packets WHERE day=?",(row["day"],)).fetchone()
        if not sub or not packet:return None
        data=Path(sub["path"]).read_bytes()
        if hashlib.sha256(data).hexdigest()!=row["digest"]:return None
        folder=Path(setting(db,"submission-layout:"+row["day"],str(Path(packet[0]).parent)))
        m=json.loads((folder/"manifest.json").read_text())
        i=next(i for i,q in enumerate(m["questions"]) if q["id"]==row["question"])
        with pdf.open(folder/"Packet.pdf") as a,pdf.open(stream=data,filetype="pdf") as b:
            return crop(a,m["layout"][i]),crop(b,m["layout"][i]),row["selected"]
    except (ValueError,OSError,KeyError,StopIteration, __import__("sqlite3").OperationalError):
        return None

def listing(day):
    db=connect()
    try:
        schema(db)
        sub=db.execute("SELECT * FROM submissions WHERE day=?",(day,)).fetchone()
        if not sub:return {"items":[],"message":"No submission uploaded"}
        digest=hashlib.sha256(Path(sub["path"]).read_bytes()).hexdigest()
        packet=db.execute("SELECT manifest FROM packets WHERE day=?",(day,)).fetchone()
        if not packet:return {"items":[],"message":"Packet not found"}
        qs=json.loads(Path(packet[0]).read_text())["questions"]
        rows={r["question"]:dict(r) for r in db.execute(
            "SELECT * FROM work_checks WHERE day=? AND submission_hash=?",(day,digest))}
        scores={r["question"]:r["result"] for r in db.execute(
            "SELECT question,result FROM performance WHERE day=?",(day,))}
        marked=set(json.loads(sub["attempts"]))
        items=[]
        for i,q in enumerate(qs):
            if q["id"] not in marked:continue
            r=rows.get(q["id"],{})
            items.append({"id":q["id"],"number":i+1,"subject":q["subject"],
                "state":r.get("state","pending"),"detail":json.loads(r.get("detail") or "{}"),
                "result":scores.get(q["id"])})
        return {"items":items}
    finally:db.close()

def tick(day=None, limit=1):
    with lock("work-check"):
        db=connect()
        try:
            schema(db)
            subs=db.execute("SELECT * FROM submissions WHERE (? IS NULL OR day=?) ORDER BY day DESC",
                            (day,day)).fetchall()
            count=0
            local_count=0
            for sub in subs:
                packet=db.execute("SELECT path,manifest FROM packets WHERE day=?",(sub["day"],)).fetchone()
                if not packet:continue
                folder=Path(setting(db,"submission-layout:"+sub["day"],str(Path(packet["manifest"]).parent)))
                manifest=json.loads((folder/"manifest.json").read_text())
                if not manifest.get("layout"):continue
                data=Path(sub["path"]).read_bytes()
                digest=hashlib.sha256(data).hexdigest()
                marked=set(json.loads(sub["attempts"]))
                with pdf.open(folder/"Packet.pdf") as original,pdf.open(stream=data,filetype="pdf") as submitted:
                    for q,place in zip(manifest["questions"],manifest["layout"]):
                        if q["id"] not in marked:continue
                        key=(sub["day"],q["id"],digest)
                        prev=db.execute("SELECT state,attempts FROM work_checks WHERE day=? AND question=? AND submission_hash=?",key).fetchone()
                        if prev and (prev["state"]!="error" or prev["attempts"]>=3):continue
                        attempts=prev["attempts"]+1 if prev else 1
                        try:
                            detail=check(crop(original,place),crop(submitted,place),example_for(db,q["id"]))
                            state="suggested" if detail.get("predicted") and not detail.get("uncertain") else "needs_review"
                        except CloudDeferred as exc:
                            job(db,"work-check","waiting",str(exc))
                            return count
                        except Exception as exc:
                            detail={"error":f"{type(exc).__name__}: {exc}"[:350]};state="error"
                        db.execute("INSERT OR REPLACE INTO work_checks VALUES(?,?,?,?,?,?,?)",
                            (*key,state,json.dumps(detail),attempts,now().isoformat()))
                        db.commit()
                        count+=1
                        if detail.get("provider")!="cloudflare":local_count+=1
                        job(db,"work-check","attention" if state=="error" else "ok",
                            f'{sub["day"]}: {state}, question {q["number"]}')
                        if count>=limit or local_count>=3:return count
            job(db,"work-check","ok","No remaining eligible questions")
            return count
        finally:db.close()
