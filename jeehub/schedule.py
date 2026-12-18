"""Fit the packet into the available morning window."""
from datetime import date
from pathlib import Path
import json
import uuid
from .store import connect, now, put_setting

def blocks(questions):
    minute=180
    result=[]
    for subject in ("Physics","Chemistry","Mathematics"):
        count=sum(q["subject"]==subject for q in questions)
        if not count:continue
        if result:minute+=5
        duration=count*2.5
        end=minute+duration
        a,b=round(minute),round(end)
        result.append({"subject":subject,"count":count,"start":f"{a//60:02d}:{a%60:02d}",
                       "end":f"{b//60:02d}:{b%60:02d}","minutes":duration})
        minute=end
    return {"blocks":result,"fits":minute<=360,"estimate_end":f"{round(minute)//60:02d}:{round(minute)%60:02d}"}

def update(data):
    day=date.fromisoformat(data["day"]).isoformat()
    kind=data.get("kind")
    if kind not in ("class","test","no_class"):raise ValueError("Invalid event type")
    subject=data.get("subject") or None
    if subject not in (None,"Physics","Chemistry","Mathematics"):raise ValueError("Invalid subject")
    start=data.get("start") or None;end=data.get("end") or None
    import re
    for t in (start,end):
        if t and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",t):raise ValueError("Use 24-hour time")
    if start and end and start>=end:raise ValueError("End must follow start")
    topic=str(data.get("topic") or "")[:250] or None
    db=connect()
    try:
        ident=data.get("id") or "manual:"+str(uuid.uuid4())
        existing=db.execute("SELECT * FROM events WHERE id=?",(ident,)).fetchone()
        if data.get("id") and not existing:raise ValueError("Event not found")
        if existing:put_setting(db,"original:"+ident,dict(existing))
        db.execute("INSERT OR REPLACE INTO events VALUES(?,?,?,?,?,?,?,?,?,?)",
                   (ident,day,kind,subject,topic,start,end,"Edited in dashboard","manual",now().isoformat()))
        db.commit()
    finally:db.close()
