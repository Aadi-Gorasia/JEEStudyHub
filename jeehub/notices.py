"""Apply explicit Telegram timetable changes with an audit trail."""
import re
from datetime import datetime,timedelta,date
from .store import IST,now
from .topics import subject_match

CHANGE=re.compile(r"\b(reschedul(?:ed|ing)|postpon(?:ed|ement)|cancel(?:led|ed|lation)|moved|shifted)\b",re.I)
WEEKDAYS="monday tuesday wednesday thursday friday saturday sunday".split()
MONTHS="january february march april may june july august september october november december".split()

def dates(text,sent):
    base=datetime.fromisoformat(sent).astimezone(IST).date()
    found=[]
    for m in re.finditer(r"\b(today|tomorrow|(?:this|next)\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday))\b",text,re.I):
        word=m[1].lower()
        if word=="today":d=base
        elif word=="tomorrow":d=base+timedelta(days=1)
        else:
            wd=WEEKDAYS.index(word.split()[-1]);delta=(wd-base.weekday())%7
            if word.startswith("next") and delta==0:delta=7
            d=base+timedelta(days=delta)
        found.append((m.start(),d))
    pat=r"\b(\d{1,2})(?:st|nd|rd|th)?\s+("+"|".join(MONTHS+[m[:3] for m in MONTHS])+r")(?:\s+(20\d{2}))?\b"
    for m in re.finditer(pat,text,re.I):
        for fmt in ("%B","%b"):
            try:
                month=datetime.strptime(m[2],fmt).month
                year=int(m[3] or base.year)
                d=date(year,month,int(m[1]));found.append((m.start(),d));break
            except ValueError:pass
    month_pattern="|".join(MONTHS+[m[:3] for m in MONTHS])
    for m in re.finditer(r"\b("+month_pattern+r")\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(20\d{2}))?\b",text,re.I):
        for fmt in ("%B","%b"):
            try:
                d=date(int(m[3] or base.year),datetime.strptime(m[1],fmt).month,int(m[2]))
                found.append((m.start(),d));break
            except ValueError:pass
    # A weekday without this/next is meaningful when explicitly named as the destination.
    for m in re.finditer(r"\b(?:to|for|on|until)\s+("+ "|".join(WEEKDAYS)+r")\b",text,re.I):
        if re.match(r"\s*,\s*(?:"+"|".join(MONTHS)+r")\b",text[m.end():],re.I):continue
        delta=(WEEKDAYS.index(m[1].lower())-base.weekday())%7
        found.append((m.start(1),base+timedelta(days=delta)))
    unique=[];seen=set()
    for pos,day in sorted(set(found)):
        if day not in seen:unique.append((pos,day));seen.add(day)
    return unique

def clock_time(hour,minute,period):
    hour=int(hour);minute=int(minute or 0)
    if not 1<=hour<=12 or minute>59:return None
    return f"{hour%12+(12 if period.lower()=='pm' else 0):02d}:{minute:02d}"

def destination_times(text):
    span=re.search(r"\bfrom\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)\s+to\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b",text,re.I)
    if span:return clock_time(*span.groups()[:3]),clock_time(*span.groups()[3:])
    matches=list(re.finditer(r"\b(?:to|at|until)\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b",text,re.I))
    return (clock_time(*matches[-1].groups()),None) if matches else (None,None)

def apply(db,key,sent,text):
    if not text or not CHANGE.search(text):return False
    db.execute("""CREATE TABLE IF NOT EXISTS schedule_notices(
      id TEXT PRIMARY KEY,sent TEXT,text TEXT,state TEXT,detail TEXT)""")
    if db.execute("SELECT 1 FROM schedule_notices WHERE id=?",(key,)).fetchone():return False
    batches=re.findall(r"\bC\d{2}\b",text,re.I)
    if batches and "C28" not in [b.upper() for b in batches]:return False
    subject=subject_match(text)
    # Restrict changes to messages identifying a single subject and event type.
    kind="test" if re.search(r"\b(test|exam)\b",text,re.I) else "class" if re.search(r"\b(class|lecture|session)\b",text,re.I) else None
    ds=dates(text,sent)
    cancel=bool(re.search(r"\bcancel(?:led|ed|lation)\b",text,re.I))
    move=bool(re.search(r"\b(to|for|until)\b",text,re.I))
    state="needs review";detail="Original date, new date or matching entry is unclear"
    new_time,new_end=destination_times(text)
    time_only=bool(new_time and ds and len(ds)==1 and re.search(r"\b(reschedul|shift|mov|postpon)",text,re.I))
    if subject and kind and ds and (cancel or (move and len(ds)>=2) or time_only):
        old=ds[0][1];new=ds[-1][1] if not cancel else old
        rows=db.execute("SELECT * FROM events WHERE day=? AND subject=? AND kind=?",
                        (str(old),subject,kind)).fetchall()
        rows=[r for r in rows if r["source"]!="manual"]
        target_only=False
        if not rows and not cancel and new!=old:
            targets=db.execute("SELECT * FROM events WHERE day=? AND subject=? AND kind=?",
                              (str(new),subject,kind)).fetchall()
            # A previously entered destination can be reconciled with the explicit notice.
            if len(targets)==1:rows=targets;target_only=True
        if len(rows)==1 and (cancel or new!=old or time_only):
            row=rows[0]
            db.execute("""CREATE TABLE IF NOT EXISTS schedule_audit(
              notice TEXT PRIMARY KEY,previous TEXT,updated TEXT)""")
            import json
            db.execute("INSERT OR IGNORE INTO schedule_audit VALUES(?,?,?)",
                       (key,json.dumps(dict(row)),now().isoformat()))
            unchanged=bool(re.search(r"\b(?:timing|time|slot)(?:s)?\s+(?:will\s+)?(?:remains?|is|are)\s+(?:the\s+)?same\b",text,re.I))
            start=row["start"] if unchanged else None
            end=row["end"] if unchanged else None
            if new_time:
                start=new_time
                if new_end:end=new_end
                elif row["start"] and row["end"]:
                    try:
                        old_start=datetime.strptime(row["start"],"%H:%M")
                        old_end=datetime.strptime(row["end"],"%H:%M")
                        end=(datetime.strptime(new_time,"%H:%M")+(old_end-old_start)).strftime("%H:%M")
                    except ValueError:end=None
                else:end=None
            newkind="no_class" if cancel and kind=="class" else kind
            if cancel and kind=="test":
                db.execute("DELETE FROM events WHERE id=?",(row["id"],))
            else:
                db.execute("""UPDATE events SET day=?,kind=?,start=?,end=?,evidence=?,source=?,updated=?
                  WHERE id=?""",(str(new),newkind,start,end,
                  f"{'Cancelled' if cancel else 'Rescheduled'} from {old} · {key}",key,now().isoformat(),row["id"]))
            state="applied";detail=f"{subject} {kind}: {old}"+(" cancelled" if cancel else f" → {new}"+(f" {new_time}" if new_time else ""))
    db.execute("INSERT INTO schedule_notices VALUES(?,?,?,?,?)",(key,sent,text,state,detail))
    return state=="applied"

def backfill(db):
    from .store import setting,put_setting
    if setting(db,"schedule_notices_v2",False):return
    db.execute("CREATE TABLE IF NOT EXISTS schedule_notices(id TEXT PRIMARY KEY,sent TEXT,text TEXT,state TEXT,detail TEXT)")
    db.execute("DELETE FROM schedule_notices WHERE state='needs review'")
    for r in db.execute("SELECT chat,id,sent,text FROM messages ORDER BY sent,id").fetchall():
        if r["sent"] and r["text"] and CHANGE.search(r["text"]):
            try:apply(db,f'{r["chat"]}:{r["id"]}',r["sent"],r["text"])
            except ValueError:continue
    db.commit();put_setting(db,"schedule_notices_v2",True)

def recent(db):
    db.execute("""CREATE TABLE IF NOT EXISTS schedule_notices(
      id TEXT PRIMARY KEY,sent TEXT,text TEXT,state TEXT,detail TEXT)""")
    return [dict(r) for r in db.execute("""SELECT sent,state,detail FROM schedule_notices
      WHERE sent>=? ORDER BY sent DESC LIMIT 6""",(str(now().date()-timedelta(days=14)),))]
