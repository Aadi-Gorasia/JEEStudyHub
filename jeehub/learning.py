"""Self-marked results and spaced revision."""
import json
from datetime import date, timedelta
from pathlib import Path
from .store import connect, now

def save(day,results):
    day=date.fromisoformat(day)
    db=connect()
    try:
        row=db.execute("SELECT manifest FROM packets WHERE day=?",(str(day),)).fetchone()
        if not row:raise ValueError("Packet not found")
        qs=json.loads(Path(row[0]).read_text())["questions"]
        if not isinstance(results,dict):raise ValueError("Invalid results")
        for q in qs:
            value=results.get(q["id"])
            if value is None:continue
            if value not in ("right","wrong","skip"):raise ValueError("Invalid result")
            previous=db.execute("""SELECT count(*) FROM performance WHERE subject=? AND chapter=?
              AND result='right' AND day<?""",(q["subject"],q.get("chapter"),str(day))).fetchone()[0]
            interval=1 if value!="right" else (3 if previous<3 else 7 if previous<8 else 14)
            due=str(day+timedelta(days=interval))
            db.execute("INSERT OR REPLACE INTO performance VALUES(?,?,?,?,?,?,?)",
                       (q["id"],str(day),q["subject"],q.get("chapter"),value,due,now().isoformat()))
        db.commit()
    finally:db.close()
    from .review import reconcile
    reconcile(str(day))

def due_chapter(db,day,subject):
    r=db.execute("""SELECT chapter,count(*) n,sum(result='wrong') wrong FROM performance
       WHERE subject=? AND due<=? AND chapter IS NOT NULL GROUP BY chapter
       ORDER BY wrong DESC,min(due) LIMIT 1""",(subject,str(day))).fetchone()
    return r[0] if r else None

def packet_questions(day):
    db=connect()
    try:
        row=db.execute("SELECT manifest FROM packets WHERE day=?",(day,)).fetchone()
        if not row:raise ValueError("Packet not found")
        qs=json.loads(Path(row[0]).read_text())["questions"]
        previous={r["question"]:r["result"] for r in db.execute("SELECT question,result FROM performance WHERE day=?",(day,))}
        return [{"id":q["id"],"subject":q["subject"],"chapter":q.get("chapter"),"result":previous.get(q["id"])} for q in qs]
    finally:db.close()
