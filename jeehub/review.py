"""Review uploaded annotations and produce evidence-based local reports."""
import json
import os
import shutil
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
import pymupdf
from .store import HOME, atomic, connect, job, lock, now, put_setting
from .planner import DAILY

def inspect_upload(day, data):
    day=date.fromisoformat(day).isoformat()
    base=DAILY/day
    manifest=json.loads((base/"manifest.json").read_text())
    # Retain compatibility with a packet downloaded before a layout refresh.
    candidates=[base]
    current_ids=[q["id"] for q in manifest["questions"]]
    for old in (HOME/"Superseded").glob("repack-"+day+"-*"):
        try:
            m=json.loads((old/"manifest.json").read_text())
            if [q["id"] for q in m["questions"]]==current_ids:candidates.append(old)
        except (OSError,ValueError,KeyError):pass
    def score(folder,edited):
        with pymupdf.open(folder/"Packet.pdf") as src:
            if len(src)!=len(edited):return float("inf")
            total=0;size=0
            for i in range(len(src)):
                a=src[i].get_pixmap(matrix=pymupdf.Matrix(.2,.2),alpha=False).samples
                b=edited[i].get_pixmap(matrix=pymupdf.Matrix(.2,.2),alpha=False).samples
                if len(a)!=len(b):return float("inf")
                total+=sum(abs(x-y) for x,y in zip(a,b));size+=len(a)
            return total/max(1,size)
    with pymupdf.open(stream=data,filetype="pdf") as edited:
        ranked=sorted((score(folder,edited),str(folder),folder) for folder in candidates)
        if not ranked or ranked[0][0]>30:
            raise ValueError("Upload does not match a known packet version")
        base=ranked[0][2]
        if base!=DAILY/day:manifest=json.loads((base/"manifest.json").read_text())
    with pymupdf.open(stream=data,filetype="pdf") as edited, pymupdf.open(base/"Packet.pdf") as original:
        if len(edited)!=len(original):raise ValueError("Page count differs from the original packet")
        changed=[]
        placements=manifest.get("layout") or [
            {"page":i//4+1,"x":18+(i%4%2)*281,"y":28+(i%4//2)*399,"width":270}
            for i in range(len(manifest["questions"]))]
        for i in range(len(original)):
            a,b=original[i],edited[i]
            if abs(a.rect.width-b.rect.width)>2 or abs(a.rect.height-b.rect.height)>2:
                raise ValueError("Page size differs from the original packet")
        for qi,place in enumerate(placements):
            a,b=original[place["page"]],edited[place["page"]]
            x,y,w=place["x"],place["y"],place["width"]
            rect=pymupdf.Rect(x+6,y+35,x+w-6,y+place.get("height",385)-7)
            pa=a.get_pixmap(clip=rect,alpha=False,annots=True)
            pb=b.get_pixmap(clip=rect,alpha=False,annots=True)
            if len(pa.samples)!=len(pb.samples):raise ValueError("Inconsistent page rendering")
            diff=sum(abs(x-y)>45 for x,y in zip(pa.samples,pb.samples))
            if diff>120:changed.append(manifest["questions"][qi]["id"])
    db=connect()
    try:
        scored={r[0] for r in db.execute(
            "SELECT question FROM performance WHERE day=? AND result IN ('right','wrong')",(day,))}
        ids={q["id"] for q in manifest["questions"]}
        state="done" if ids and ids.issubset(set(changed)&scored) else "working"
        folder=HOME/("Done" if state=="done" else "Working")/day
        folder.mkdir(parents=True,exist_ok=True)
        dest=folder/"Submission.pdf"
        previous=db.execute("SELECT path FROM submissions WHERE day=?",(day,)).fetchone()
        old=Path(previous[0]) if previous else None
        if old and old.is_file():
            history=HOME/"Submission History"/day
            history.mkdir(parents=True,exist_ok=True)
            shutil.copy2(old,history/(now().strftime("%H%M%S%f")+".pdf"))
        atomic(dest,data)
        db.execute("INSERT OR REPLACE INTO submissions VALUES(?,?,?,?,?)",
                   (day,str(dest),state,json.dumps(changed),now().isoformat()))
        db.commit()
        put_setting(db,"submission-layout:"+day,str(base))
        if old and old.resolve()!=dest.resolve() and old.is_file() and HOME.resolve() in old.resolve().parents:
            old.unlink()
    finally:db.close()
    return {"state":state,"marked":len(changed),"total":len(manifest["questions"])}

def reconcile(day):
    """Promote only when every question has both visible work and a score."""
    day=date.fromisoformat(day).isoformat()
    db=connect()
    try:
        row=db.execute("SELECT state,attempts FROM submissions WHERE day=?",(day,)).fetchone()
        packet=db.execute("SELECT manifest FROM packets WHERE day=?",(day,)).fetchone()
        if not row or row["state"]!="working" or not packet:return False
        ids={q["id"] for q in json.loads(Path(packet["manifest"]).read_text())["questions"]}
        scored={r[0] for r in db.execute(
            "SELECT question FROM performance WHERE day=? AND result IN ('right','wrong')",(day,))}
        if not ids or not ids.issubset(set(json.loads(row["attempts"])) & scored):return False
    finally:db.close()
    confirm(day)
    return True

def confirm(day):
    day=date.fromisoformat(day).isoformat()
    db=connect()
    try:
        row=db.execute("SELECT * FROM submissions WHERE day=?",(day,)).fetchone()
        if not row:raise ValueError("Upload a submission first")
        dest=HOME/"Done"/day/"Submission.pdf"
        dest.parent.mkdir(parents=True,exist_ok=True)
        source=Path(row["path"])
        if source.resolve()!=dest.resolve():
            if dest.exists():
                history=HOME/"Submission History"/day
                history.mkdir(parents=True,exist_ok=True)
                shutil.copy2(dest,history/(now().strftime("%H%M%S%f")+".pdf"))
            os.replace(source,dest)
        db.execute("UPDATE submissions SET path=?,state='done',updated=? WHERE day=?",
                   (str(dest),now().isoformat(),day))
        db.commit()
    finally:db.close()

def report(db,start,end,period):
    packets=db.execute("SELECT day,manifest FROM packets WHERE day BETWEEN ? AND ? ORDER BY day",
                       (str(start),str(end))).fetchall()
    subs={r["day"]:r for r in db.execute("SELECT * FROM submissions WHERE day BETWEEN ? AND ?",
                                        (str(start),str(end)))}
    counts=Counter(); marked=Counter(); lines=[]
    for p in packets:
        m=json.loads(Path(p["manifest"]).read_text())
        s=subs.get(p["day"]); ids=set(json.loads(s["attempts"])) if s else set()
        for q in m["questions"]:
            counts[q["subject"]]+=1
            if q["id"] in ids:marked[q["subject"]]+=1
        lines.append(f'{p["day"]}  |  {s["state"] if s else "No submission"}  |  {len(ids)}/{len(m["questions"])} marked')
    out=pymupdf.open()
    page=out.new_page(width=595,height=842)
    def write(y,t,size=11,color=(.13,.19,.23)):
        from .typography import pdf_text
        pdf_text(page,(42,y),t,fontsize=size,color=color)
    page.draw_rect(pymupdf.Rect(0,0,595,105),fill=(.07,.13,.20),color=(.07,.13,.20))
    write(40,"JEE STUDY HUB  /  REVIEW",11,(.65,.90,.84))
    write(76,"Weekly report" if period.startswith("week") else "Daily report",22,(1,1,1))
    write(140,f"{start} to {end}",13)
    y=180
    def add_line(t,size=11):
        nonlocal y,page
        if y>765:
            page=out.new_page(width=595,height=842)
            write(40,"JEE STUDY HUB  /  REVIEW CONTINUED",11)
            y=75
        write(y,t,size);y+=20
    for subject in ("Physics","Chemistry","Mathematics"):
        add_line(f"{subject}  |  {marked[subject]} of {counts[subject]} questions show edits")
    y+=15
    add_line("SELF-MARKED PERFORMANCE",10)
    results=db.execute("""SELECT subject,chapter,result,count(*) n FROM performance
       WHERE day BETWEEN ? AND ? GROUP BY subject,chapter,result ORDER BY subject,chapter""",
       (str(start),str(end))).fetchall()
    grouped={}
    for r in results:
        key=(r["subject"],r["chapter"] or "Unclassified")
        grouped.setdefault(key,{})[r["result"]]=r["n"]
    if not grouped:add_line("No self-marked results recorded yet.",10)
    for (subject,chapter),counts_by_result in grouped.items():
        right=counts_by_result.get("right",0);wrong=counts_by_result.get("wrong",0)
        skipped=counts_by_result.get("skip",0)
        accuracy=f"{100*right/(right+wrong):.0f}% accuracy" if right+wrong else "No scored answers"
        add_line(f"{subject} / {chapter}: {right} right, {wrong} wrong, {skipped} skipped | {accuracy}"[:94],10)
    y+=15
    add_line("PACKET ACTIVITY",10)
    for line in lines:add_line(line,10)
    y+=12
    add_line("Visible edits indicate changes only. Accuracy uses self-marked results.",9)
    path=HOME/"Reports"/(period+".pdf")
    atomic(path,out.tobytes(garbage=3,deflate=True));out.close()
    db.execute("INSERT OR REPLACE INTO reports VALUES(?,?,?)",(period,str(path),now().isoformat()))
    db.commit()
    return str(path)

def tick(force=False):
    with lock("review"):
        db=connect()
        try:
            today=now().date()
            yesterday=today-timedelta(days=1)
            if db.execute("SELECT 1 FROM packets WHERE day=?",(str(yesterday),)).fetchone():
                if not db.execute("SELECT 1 FROM reports WHERE period=?",("day-"+str(yesterday),)).fetchone():
                    report(db,yesterday,yesterday,"day-"+str(yesterday))
                if yesterday.weekday()==6:
                    period="week-"+str(yesterday)
                    if not db.execute("SELECT 1 FROM reports WHERE period=?",(period,)).fetchone():
                        report(db,yesterday-timedelta(days=6),yesterday,period)
            if not force and now().hour<23:return "Waiting until 23:00"
            if not force and not db.execute("SELECT 1 FROM packets WHERE day=?",(str(today),)).fetchone():
                job(db,"review","waiting","Next scheduled review at 23:00 IST after a packet day")
                return "No packet for today"
            report(db,today,today,"day-"+str(today))
            if today.weekday()==6:
                report(db,today-timedelta(days=6),today,"week-"+str(today))
            from .backup import snapshot
            snapshot()
            job(db,"review","ok","Report updated for "+str(today))
            return "Report updated"
        finally:db.close()
