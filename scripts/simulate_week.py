"""Run an isolated synthetic week through the real planner, PDF checker and reports.

Only source discovery/OCR and answer-key lookup are replaced by fixture data.
No live database, Telegram, launch jobs or external services are accessed.
"""
import argparse
import json
import os
import tempfile
import sys
from contextlib import ExitStack
from datetime import date, datetime, time, timedelta
from pathlib import Path
from unittest.mock import patch

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    parent=Path.home()/"Study/JEE Prep/StudyHub Simulations"
    parent.mkdir(parents=True,exist_ok=True)
    root=args.output.expanduser().resolve() if args.output else Path(tempfile.mkdtemp(prefix="week-",dir=parent))
    if args.output:
        root.mkdir(parents=True,exist_ok=False)
    # Set before importing any application modules.
    os.environ["JEEHUB_HOME"]=str(root/"Hub")
    sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
    import pymupdf as pdf
    from jeehub.store import connect, HOME, fingerprint, sha, IST
    from jeehub import planner, review, learning, indexer, sources, library, volumes, keys
    from jeehub.topics import SUBJECTS
    from jeehub.schedule import blocks

    start=date(2030,1,7)  # Monday
    chapters=dict(zip(SUBJECTS,("Kinematics","Mole Concept","Quadratic Equations")))
    fixture=root/"Fixtures";fixture.mkdir()
    db=connect()
    # Each source page has one synthetic, native-text question. The verified-page
    # cache represents the fixture's known ground truth, bypassing OCR only.
    for si,subject in enumerate(SUBJECTS):
        chapter=chapters[subject]
        for kind in ("module","dpp"):
            path=fixture/(subject+" "+kind+".pdf")
            doc=pdf.open();entries=[]
            for n in range(70):
                a=11+si*100+n*3+(0 if kind=="module" else 700)
                b=3+n%9
                if subject=="Physics":
                    text=f"Find the speed after {b} seconds at {a} m/s per second."
                elif subject=="Chemistry":
                    text=f"Find the moles in {a} grams at {b} grams per mole."
                else:
                    text=f"Solve x squared minus {a} x plus {b} equals zero."
                p=doc.new_page(width=400,height=300)
                p.insert_text((25,55),text,fontsize=11)
                box=[.05,.12,.98,.25]
                entries.append((n+1,text,box))
            doc.save(path);doc.close();h=sha(path)
            db.execute("""INSERT INTO documents(hash,path,subject,kind,title,chapter,pages,state)
              VALUES(?,?,?,?,?,?,?,'ready')""",(h,str(path),subject,kind,path.name,chapter,70))
            for page,text,box in entries:
                ident=f"{h}:p{page}:q1"
                db.execute("INSERT INTO questions VALUES(?,?,?,?,?,?,?,?,?)",
                  (ident,h,page,1,json.dumps(box),text,fingerprint(text),chapter,"synthetic"))
                db.execute("INSERT INTO verified_pages VALUES(?,?,?)",
                  (h,page,json.dumps([[1,box,text]])))
    for i,subject in enumerate(SUBJECTS):
        db.execute("INSERT INTO messages VALUES(?,?,?,?,?,?)",
            (1,i+1,"2030-01-06T18:00:00",f"{subject} HW {chapters[subject]} module and DPP",None,None))
    db.commit();db.close()

    results=[]
    with ExitStack() as stack:
        # Avoid scanning the user's real library or running external OCR. All
        # selection, rendering, upload checking and reports below are production code.
        for obj,name in ((library,"index_target"),(volumes,"index_primary_volumes"),
                         (indexer,"hydrate_chapter")):
            stack.enter_context(patch.object(obj,name,return_value=0))
        stack.enter_context(patch.object(indexer,"visible_chapter",side_effect=lambda db,r:r["chapter"]))
        stack.enter_context(patch.object(sources,"annotate",side_effect=lambda qs:[
            {**q,"source_label":q["kind"].upper(),**sources.estimate(q)} for q in qs]))
        stack.enter_context(patch.object(keys,"make",return_value=None))
        for offset in range(7):
            day=start+timedelta(days=offset)
            built=planner.build(day)
            manifest=json.loads((HOME/"Daily"/str(day)/"manifest.json").read_text())
            qs=manifest["questions"]
            assert len(qs)==60 and all(sum(q["subject"]==s for q in qs)==20 for s in SUBJECTS)
            assert all(sum(q["subject"]==s and q["kind"]=="dpp" for q in qs)==10 for s in SUBJECTS)
            # Simulate handwriting inside each work area of the actual packet.
            amount={2:30,4:59}.get(offset,60)
            with pdf.open(built["path"]) as doc:
                for place in manifest["layout"][:amount]:
                    p=doc[place["page"]]
                    x,y=place["x"],place["y"]
                    p.insert_text((x+16,y+85),"Work: 2 + 3 = 5",fontsize=12,color=(0,0,0.8))
                    p.draw_line((x+16,y+90),(x+100,y+90),color=(0,0,0.8),width=2)
                data=doc.tobytes(garbage=3,deflate=True)
            expected="done" if amount==60 else "working"
            checked=review.inspect_upload(str(day),data)
            assert checked=={"state":"working","marked":amount,"total":60},checked
            # Self-marked correctness is a separate input, as in the dashboard.
            learning.save(str(day),{q["id"]:("wrong" if i%7==0 else "right")
                                    for i,q in enumerate(qs[:amount])})
            db=connect()
            assert db.execute("SELECT state FROM submissions WHERE day=?",(str(day),)).fetchone()[0]==expected
            db.close()
            with patch.object(review,"now",return_value=datetime.combine(day,time(23),tzinfo=IST)):
                review.tick()
            folder=HOME/("Done" if expected=="done" else "Working")/str(day)/"Submission.pdf"
            assert folder.is_file()
            assert (HOME/"Reports"/("day-"+str(day)+".pdf")).is_file()
            db=connect()
            due={s:learning.due_chapter(db,day+timedelta(days=1),s) for s in SUBJECTS}
            db.close()
            results.append({"day":str(day),"questions":len(qs),"marked":amount,"state":expected,
              "estimated_minutes":blocks(qs)["total_minutes"],
              "fits_morning":blocks(qs)["fits"],"overflow_minutes":blocks(qs)["overflow_minutes"],"next_day_due":due})
        weekly=HOME/"Reports"/("week-"+str(start+timedelta(days=6))+".pdf")
        assert weekly.is_file()
        # An unchanged packet must stay in Working and an unrelated PDF must fail.
        first=str(start)
        with pdf.open(HOME/"Daily"/first/"Packet.pdf") as doc:blank=doc.tobytes()
        # Test on the already partial day to avoid overwriting a completed submission.
        partial=str(start+timedelta(days=2))
        with pdf.open(HOME/"Daily"/partial/"Packet.pdf") as doc:unchanged=doc.tobytes()
        assert review.inspect_upload(partial,unchanged)["marked"]==0
        # Scribbles alone must never promote an unscored packet.
        m=json.loads((HOME/"Daily"/partial/"manifest.json").read_text())
        with pdf.open(HOME/"Daily"/partial/"Packet.pdf") as doc:
            for place in m["layout"]:
                p=doc[place["page"]];x,y=place["x"],place["y"]
                p.draw_line((x+16,y+85),(x+100,y+93),color=(0,0,1),width=2)
            result=review.inspect_upload(partial,doc.tobytes(garbage=3,deflate=True))
            assert result["marked"]==60 and result["state"]=="working",result
        # Restore the partial submission; the scores remain as before.
        with pdf.open(HOME/"Daily"/partial/"Packet.pdf") as doc:
            m=json.loads((HOME/"Daily"/partial/"manifest.json").read_text())
            for place in m["layout"][:30]:
                p=doc[place["page"]];x,y=place["x"],place["y"]
                p.insert_text((x+16,y+85),"Work: 2 + 3 = 5",fontsize=12,color=(0,0,0.8))
                p.draw_line((x+16,y+90),(x+100,y+90),color=(0,0,0.8),width=2)
            review.inspect_upload(partial,doc.tobytes(garbage=3,deflate=True))
        with pdf.open() as doc:
            doc.new_page()
            try:review.inspect_upload(first,doc.tobytes())
            except ValueError:pass
            else:raise AssertionError("Unrelated upload accepted")
    summary={"scope":"Synthetic indexed fixtures; real planning, rendering, upload review, reports and spaced revision. OCR and source discovery bypassed.",
             "days":results,"weekly_report":str(weekly),"checks":"passed"}
    (root/"Results.json").write_text(json.dumps(summary,indent=2))
    print(json.dumps({"output":str(root),"summary":summary},indent=2))

if __name__=="__main__":main()
