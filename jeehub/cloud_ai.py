"""Optional Cloudflare Workers AI on the Free plan. Credentials stay on the Mac."""
import getpass
import json
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from .store import PRIVATE, atomic, connect, setting, put_setting

CONFIG=PRIVATE/"cloudflare-ai.json"
MODEL="@cf/google/gemma-4-26b-a4b-it"

MAX_CALLS=100

def token_kind(token):
    if re.fullmatch(r"cfut_[A-Za-z0-9]{40,64}",token):return "user"
    if re.fullmatch(r"cfat_[A-Za-z0-9]{40,64}",token):return "account"
    if re.fullmatch(r"[A-Za-z0-9]{40}",token):return "user"
    return None

def verify(account,token):
    kind=token_kind(token)
    if not kind:raise ValueError("This does not match a Cloudflare API token format.")
    path="/user/tokens/verify" if kind=="user" else "/accounts/"+account+"/tokens/verify"
    req=urllib.request.Request("https://api.cloudflare.com/client/v4"+path,
        headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=20) as r:result=json.load(r)
    except urllib.error.HTTPError as exc:
        raise ValueError("Cloudflare could not verify this token (HTTP "+str(exc.code)+").") from None
    if not result.get("success") or (result.get("result") or {}).get("status")!="active":
        raise ValueError("Cloudflare reports this token is not active.")
    return True

def config():
    try:
        c=json.loads(CONFIG.read_text())
        if c.get("free_plan_confirmed") is not True:return None
        if not re.fullmatch(r"[a-fA-F0-9]{32}",c.get("account","")):return None
        if not token_kind(c.get("token","")):return None
        return c
    except (OSError,ValueError,TypeError):return None

def status():
    c=config()
    db=connect()
    try:
        state=setting(db,"cloud-ai-usage",{})
        return {"enabled":bool(c),"model":MODEL,"usage":state.get("calls",0) if state.get("day")==utcday() else 0,
                "limit":MAX_CALLS,"blocked":state.get("blocked")==utcday()}
    finally:db.close()

def utcday():
    return datetime.now(timezone.utc).date().isoformat()

def reserve():
    db=connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        state=setting(db,"cloud-ai-usage",{})
        day=utcday()
        if state.get("day")!=day:state={"day":day,"calls":0}
        if state.get("blocked")==day or state["calls"]>=MAX_CALLS:
            db.rollback();raise RuntimeError("Cloud daily limit reached")
        state["calls"]+=1
        put_setting(db,"cloud-ai-usage",state)
    finally:db.close()

def block():
    db=connect()
    try:
        state=setting(db,"cloud-ai-usage",{})
        state["blocked"]=utcday()
        put_setting(db,"cloud-ai-usage",state)
    finally:db.close()

def ask(prompt,images,transport=None):
    c=config()
    if not c:raise RuntimeError("Cloud AI is not configured")
    reserve()
    content=[{"type":"text","text":prompt+" Return only a JSON object."}]
    content.extend({"type":"image_url","image_url":{"url":"data:image/png;base64,"+im}} for im in images)
    body={"model":MODEL,"messages":[{"role":"user","content":content}],
          "temperature":0,"max_completion_tokens":1400,"response_format":{"type":"json_object"},
          "chat_template_kwargs":{"enable_thinking":False},
          "options":{"rejectIfBusy":True},"store":False,"stream":False}
    req=urllib.request.Request(
        "https://api.cloudflare.com/client/v4/accounts/"+c["account"]+"/ai/v1/chat/completions",
        data=json.dumps(body).encode(),headers={"Authorization":"Bearer "+c["token"],
        "Content-Type":"application/json"})
    try:
        with (transport or urllib.request.urlopen)(req,timeout=75) as r:result=json.load(r)
        text=(result["choices"][0]["message"].get("content") or "").strip()
        if not text:raise RuntimeError("Cloud AI returned no final answer")
        if text.startswith("```"):text=text.split("\n",1)[-1].rsplit("```",1)[0].strip()
        return json.loads(text)
    except urllib.error.HTTPError as exc:
        if exc.code in (400,401,403,429,402):block()
        raise RuntimeError("Cloud AI HTTP "+str(exc.code)) from exc

def setup():
    print("Cloudflare Workers AI sends question images to Cloudflare. Use an eligible Free-plan account only.")
    print("Create an API token with Workers AI permission in the Cloudflare dashboard.")
    account=input("Cloudflare account ID: ").strip()
    token=getpass.getpass("API token (hidden): ").strip()
    if not re.fullmatch(r"[a-fA-F0-9]{32}",account):
        raise ValueError("Invalid account ID")
    try:verify(account,token)
    except (ValueError,OSError) as exc:
        print(str(exc))
        print("No settings changed. Copy the API token secret from Cloudflare’s token creation page.")
        return
    if input("Type FREE to confirm this account uses the Free plan and enable cloud image processing: ").strip()!="FREE":
        print("No changes made.");return
    atomic(CONFIG,json.dumps({"account":account,"token":token,"free_plan_confirmed":True}).encode())
    db=connect()
    try:
        state=setting(db,"cloud-ai-usage",{})
        state.pop("blocked",None)
        put_setting(db,"cloud-ai-usage",state)
    finally:db.close()
    print("Saved privately on this Mac. Cloud checking will run on the next review.")
    try:
        result=ask('Return JSON with a field ok set to true.',[])
        print("Connection test:", "passed" if result.get("ok") is True else "unexpected response")
    except Exception as exc:
        print("Connection test failed:",type(exc).__name__,str(exc)[:100])
        print("Local fallback remains available.")


def benchmark(day):
    """Compare a real marked question using the explicitly enabled cloud route."""
    if not config():raise ValueError("Configure cloud-setup first")
    import time
    import pymupdf
    from pathlib import Path
    from .workcheck import crop
    db=connect()
    try:
        sub=db.execute("SELECT * FROM submissions WHERE day=?",(day,)).fetchone()
        packet=db.execute("SELECT manifest FROM packets WHERE day=?",(day,)).fetchone()
        if not sub or not packet:raise ValueError("No submitted packet for this day")
        folder=Path(setting(db,"submission-layout:"+day,str(Path(packet[0]).parent)))
        manifest=json.loads((folder/"manifest.json").read_text())
        marked=set(json.loads(sub["attempts"]))
        index=next((i for i,q in enumerate(manifest["questions"]) if q["id"] in marked),None)
        if index is None:raise ValueError("No marked questions")
        with pymupdf.open(folder/"Packet.pdf") as a,pymupdf.open(sub["path"]) as b:
            original=crop(a,manifest["layout"][index]);marked_image=crop(b,manifest["layout"][index])
        start=time.monotonic()
        read=ask("Read only the student's final selected option by comparing blank and marked images. Return JSON with selected (A, B, C, D or null) and evidence.",[original,marked_image])
        from .workcheck import SOLVE_PROMPT
        solved=ask(SOLVE_PROMPT,[original])
        return {"question":index+1,"seconds":round(time.monotonic()-start,1),
                "reading":read,"solution":solved,"note":"Provisional; compare with a verified answer."}
    finally:db.close()
