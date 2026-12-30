"""Fit the packet into the available morning window."""
from datetime import date
from pathlib import Path
import json
import uuid
from .store import connect, now, put_setting

def blocks(questions):
    """Allocate a fair share of the morning to each subject without using blocked time."""
    from .sources import estimate
    subjects=[]
    for subject in ("Physics","Chemistry","Mathematics"):
        times=[q.get("minutes",estimate(q)["minutes"]) for q in questions if q["subject"]==subject]
        if times:subjects.append((subject,times))
    if not subjects:return {"blocks":[],"fits":True,"overflow_minutes":0,"total_minutes":0,"unscheduled":[]}
    breaks=5*(len(subjects)-1);budget=180-breaks
    # Start with equal time shares, then use any remaining time for the next question.
    counts=[0]*len(subjects);used=[0.0]*len(subjects)
    for i,(_,times) in enumerate(subjects):
        while counts[i]<len(times) and used[i]+times[counts[i]]<=budget/len(subjects):
            used[i]+=times[counts[i]];counts[i]+=1
    remaining=budget-sum(used)
    while True:
        eligible=[i for i,(_,ts) in enumerate(subjects)
                  if counts[i]<len(ts) and ts[counts[i]]<=remaining]
        if not eligible:break
        i=min(eligible,key=lambda n:used[n])
        duration=subjects[i][1][counts[i]]
        used[i]+=duration;counts[i]+=1;remaining-=duration
    minute=180;result=[];unscheduled=[]
    for i,(subject,times) in enumerate(subjects):
        if i:minute+=5
        if used[i]:
            a,b=round(minute),round(minute+used[i])
            result.append({"subject":subject,"count":counts[i],"start":f"{a//60:02d}:{a%60:02d}",
                           "end":f"{b//60:02d}:{b%60:02d}","minutes":used[i]})
            minute+=used[i]
        if counts[i]<len(times):
            unscheduled.append({"subject":subject,"count":len(times)-counts[i],
                                "minutes":sum(times[counts[i]:])})
    return {"blocks":result,"fits":not unscheduled,"total_minutes":sum(sum(ts) for _,ts in subjects),
            "estimate_end":f"{round(minute)//60:02d}:{round(minute)%60:02d}",
            "overflow_minutes":round(sum(x["minutes"] for x in unscheduled)),"unscheduled":unscheduled}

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
        if data.get("id") and not existing and not re.fullmatch(r"web:[a-f0-9]{32}",ident):
            raise ValueError("Event not found")
        if existing:put_setting(db,"original:"+ident,dict(existing))
        db.execute("INSERT OR REPLACE INTO events VALUES(?,?,?,?,?,?,?,?,?,?)",
                   (ident,day,kind,subject,topic,start,end,"Edited in dashboard","manual",now().isoformat()))
        db.commit()
    finally:db.close()
