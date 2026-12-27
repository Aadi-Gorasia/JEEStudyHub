"""Create an immutable daily packet from indexed local questions."""
from __future__ import annotations
import json
import os
import shutil
import tempfile
from datetime import date, timedelta
from pathlib import Path
import pymupdf
from .store import HOME, atomic, connect, job, lock, now, sha, setting
from .topics import SUBJECTS, topic_match

DAILY=HOME/"Daily"

def context(db, day):
    events=[dict(r) for r in db.execute("""SELECT * FROM events WHERE day BETWEEN ? AND ?
                 ORDER BY day,start""",(day.isoformat(),(day+timedelta(days=7)).isoformat()))]
    tests=[e for e in events if e["kind"]=="test" and e["subject"] and e["topic"]]
    homework={}
    for row in db.execute("SELECT * FROM messages WHERE sent<? ORDER BY sent DESC LIMIT 1000",
                          ((day+timedelta(days=1)).isoformat(),)):
        import re
        text=(row["text"] or "")+" "+(row["name"] or "")
        if not re.search(r"\b(hw|homework|dpp|module|assignment)\b",text,re.I):continue
        from .topics import subject_match
        subject=subject_match(text)
        chapter=topic_match(text,subject or "")
        if subject and chapter and subject not in homework:
            homework[subject]=chapter
    return events,tests,homework

def input_signature(db,day):
    import hashlib
    events,tests,homework=context(db,day)
    from .homework import references
    refs=references(db,day)
    docs=[tuple(r) for r in db.execute("""SELECT hash,kind,subject,sent FROM documents
       WHERE kind IN ('dpp','practice','module') AND subject IS NOT NULL
       ORDER BY hash""")]
    from .store import setting
    payload=[events,homework,refs,docs,setting(db,"focus:"+str(day),"All subjects")]
    return hashlib.sha256(json.dumps(payload,sort_keys=True,default=str).encode()).hexdigest()

def prepare_targets(db):
    """Incrementally prepare upcoming chapters in the background index worker."""
    from .library import index_target
    from .volumes import index_primary_volumes
    from .indexer import hydrate_chapter
    _,tests,homework=context(db,now().date()+timedelta(days=1))
    targets=list(homework.items())
    for event in tests:
        subject=event["subject"]
        chapter=topic_match(event["topic"],subject) or event["topic"]
        if (subject,chapter) not in targets:targets.append((subject,chapter))
    for subject,chapter in targets[:6]:
        index_target(db,chapter,subject,max_pages=2)
        index_primary_volumes(db,chapter,subject,budget=2)
        hydrate_chapter(db,chapter,subject,goal=35,max_pages=2)

def recover(db):
    if not DAILY.exists():return
    for manifest in DAILY.glob("*/manifest.json"):
        try:
            m=json.loads(manifest.read_text())
            pdf=manifest.parent/"Packet.pdf"
            if not pdf.is_file() or sha(pdf)!=m["pdf_sha256"]:continue
            db.execute("INSERT OR IGNORE INTO packets VALUES(?,?,?,?)",
                       (m["day"],str(pdf),str(manifest),m["created"]))
            for q in m["questions"]:
                if q.get("text"):
                    db.execute("UPDATE questions SET text=? WHERE id=?",
                               (q["text"],q["id"]))
                db.execute("INSERT OR IGNORE INTO assigned VALUES(?,?,?)",
                           (q["id"],q.get("fingerprint",""),m["day"]))
        except (OSError,ValueError,KeyError):continue
    db.commit()

def select(db, day, subject, tests, homework, needed=20, override=None, allow_books=True):
    exam=[topic_match(e["topic"],subject) or e["topic"] for e in tests if e["subject"]==subject]
    # A test within two days takes the main chapter. Otherwise use current homework.
    close=any(e["subject"]==subject and e["day"]<=str(day+timedelta(days=2)) for e in tests)
    from .learning import due_chapter
    exam_selected=bool(exam and (close or day.weekday()%2==0))
    revision=due_chapter(db,day,subject)
    chapter=override or (exam[0] if exam_selected else None) or (revision if day.weekday()%3==1 else None) or homework.get(subject) or revision or (exam[0] if exam else None)
    related={"Surface Tension":{"Fluids"},"Viscosity":{"Fluids"}}
    # Publication uses the independently indexed, visually verified question pool.
    # OCR and volume discovery belong to the index worker, outside the deadline.
    rows=db.execute("""SELECT q.*,d.path,d.kind,d.title,d.subject FROM questions q
        JOIN documents d ON d.hash=q.doc JOIN verified_pages vp ON vp.doc=q.doc AND vp.page=q.page
        LEFT JOIN assigned a ON a.question=q.id
        WHERE d.subject=? AND d.state IN ('ready','indexing','catalogued') AND a.question IS NULL
        AND NOT EXISTS (SELECT 1 FROM assigned f WHERE f.fingerprint=q.fingerprint AND q.fingerprint<>'')
        ORDER BY d.sent DESC,q.page,q.number""",(subject,)).fetchall()
    from .history import issued_texts, repeated, words
    previous=issued_texts(db,subject)
    picked=[]; ids=set(); fps=set()
    def add(r,reason):
        if r["id"] in ids or (r["fingerprint"] and r["fingerprint"] in fps):return False
        if not Path(r["path"]).is_file():return False
        if repeated(r["text"],previous):return False
        from .indexer import verify_question, visible_chapter
        header=visible_chapter(db,r) if r["kind"]=="module" else None
        if header and chapter and header!=chapter and header not in related.get(chapter,set()):return False
        verified=verify_question(db,r)
        if not verified:return False
        from .topics import question_topic
        detected=question_topic(verified["text"],subject)
        if detected and chapter and detected!=chapter and detected not in related.get(chapter,set()):return False
        if detected:
            verified["chapter"]=detected
            if detected!=chapter:reason="Related chapter practice"
        fp=verified["fingerprint"]
        if repeated(verified["text"],previous):return False
        if fp and (fp in fps or db.execute("SELECT 1 FROM assigned WHERE fingerprint=?",(fp,)).fetchone()):return False
        ids.add(r["id"])
        if fp:fps.add(fp)
        previous.append(words(verified["text"]))
        picked.append({**verified,"reason":reason})
        return True
    exact=[r for r in rows if chapter and (r["chapter"] or "").casefold()==chapter.casefold()]
    from .homework import references, matches
    hw=references(db,day).get(subject)
    if hw and hw["chapter"]==chapter:
        for r in exact:
            if len(picked)>=needed//2:break
            if matches(r,hw):add(r,"Referenced homework")
    # Prefer actual DPPs, while retaining explicitly referenced homework.
    for r in exact:
        if sum(q["kind"]=="dpp" for q in picked)>=needed//2:break
        if r["kind"]=="dpp":add(r,"Chapter DPP")
    for r in rows:
        if sum(q["kind"]=="dpp" for q in picked)>=needed//2:break
        if r["kind"]=="dpp" and r["chapter"] in related.get(chapter,set()):
            add(r,"Related chapter DPP")
    for r in exact:
        if len(picked)>=needed//2:break
        if r["kind"]=="practice":add(r,"Chapter practice")
    for r in rows:
        if len(picked)>=needed//2:break
        if r["kind"]=="practice" and r["chapter"] in related.get(chapter,set()):
            add(r,"Related chapter practice")
    for r in exact:
        if len(picked)>=needed:break
        if r["kind"]=="module":add(r,"Upcoming test chapter" if exam_selected else "Current homework chapter")
    for r in exact:
        if len(picked)>=needed:break
        if r["kind"]=="dpp":add(r,"Chapter DPP")
    # Related practice is labeled explicitly and never presented as the exact homework.
    for r in rows:
        if len(picked)>=needed:break
        if r["chapter"] in related.get(chapter,set()):
            add(r,"Related chapter practice")
    if chapter and len(picked)<needed and allow_books and not picked:
        # Only use already checked books after the primary-material gate.
        from .volumes import primary_ready, outstanding_primary
        if primary_ready(db,chapter,subject) and not outstanding_primary(db,chapter,subject):
            books=db.execute("""SELECT q.*,d.path,d.kind,d.title,d.subject FROM questions q
              JOIN documents d ON d.hash=q.doc LEFT JOIN assigned a ON a.question=q.id
              JOIN volume_checked vc ON vc.doc=q.doc AND vc.page=q.page AND vc.chapter=q.chapter
              JOIN volume_roles vr ON vr.doc=q.doc AND vr.page=q.page AND vr.role='questions'
              WHERE d.subject=? AND d.kind='book' AND q.chapter=? AND a.question IS NULL
              ORDER BY d.title,q.page,q.number""",(subject,chapter)).fetchall()
            for r in books:
                if len(picked)>=needed:break
                add(r,"Supplementary book after primary completion")
    if chapter and len(picked)<needed:
        return picked  # Avoid silently publishing unrelated chapters.
    if not chapter:
        for r in rows:
            if len(picked)>=needed:break
            if r["kind"]=="module":add(r,"General revision")
    return picked

def build(day=None):
    day=day or now().date()
    with lock("publish"):
        db=connect()
        try:
            existing=db.execute("SELECT path FROM packets WHERE day=?",(day.isoformat(),)).fetchone()
            if existing and Path(existing[0]).is_file():return {"state":"existing","path":existing[0]}
            recover(db)
            existing=db.execute("SELECT path FROM packets WHERE day=?",(day.isoformat(),)).fetchone()
            if existing and Path(existing[0]).is_file():return {"state":"existing","path":existing[0]}
            job(db,"planner","running","Planning "+str(day))
            events,tests,homework=context(db,day)
            signature=input_signature(db,day)
            questions=[]
            fallback_warnings=[]
            focus=setting(db,"focus:"+day.isoformat(),"All subjects")
            subjects=SUBJECTS if focus=="All subjects" else (focus,)
            for i,subject in enumerate(subjects):
                # Prepare the actual test/homework chapter before falling back.
                # The index worker may not have reached its scanned pages yet.
                from .indexer import hydrate_chapter
                exam=next((topic_match(e["topic"],subject) or e["topic"] for e in tests
                           if e["subject"]==subject),None)
                target=exam or homework.get(subject)
                if target:
                    available=db.execute("""SELECT count(*) FROM questions q
                      JOIN documents d ON d.hash=q.doc
                      JOIN verified_pages v ON v.doc=q.doc AND v.page=q.page
                      LEFT JOIN assigned a ON a.question=q.id
                      WHERE d.subject=? AND q.chapter=? AND a.question IS NULL
                      AND d.kind IN ('module','dpp','practice')""",(subject,target)).fetchone()[0]
                    if available<25:
                        hydrate_chapter(db,target,subject,goal=80,max_pages=20)
                urgent=any(e["subject"]==subject for e in tests)
                target=(23 if i<2 else 22) if len(subjects)==3 and urgent else (24 if len(subjects)==1 else 20)
                chosen=select(db,day,subject,tests,homework,needed=target)
                if len(chosen)<20:
                    candidates=db.execute("""SELECT q.chapter,d.kind,count(*) n FROM questions q
                      JOIN documents d ON d.hash=q.doc LEFT JOIN assigned a ON a.question=q.id
                      WHERE d.subject=? AND d.kind IN ('module','dpp','practice')
                      AND d.state IN ('ready','indexing','catalogued')
                      AND a.question IS NULL AND q.chapter IS NOT NULL
                      GROUP BY q.chapter,d.kind HAVING count(*)>=20
                      ORDER BY CASE WHEN d.kind='dpp' THEN 0 ELSE 1 END,n DESC""",(subject,)).fetchall()
                    tried=set()
                    for candidate in candidates:
                        chapter=candidate["chapter"]
                        if chapter in tried:continue
                        tried.add(chapter)
                        if chapter in {q.get("chapter") for q in chosen}:continue
                        # Candidate counts include scanned pages not yet verified.
                        # Check those pages before rejecting a viable chapter.
                        from .indexer import hydrate_chapter
                        hydrate_chapter(db,chapter,subject,goal=80,max_pages=30)
                        alternative=select(db,day,subject,[],{},target,override=chapter)
                        if len(alternative)>=20:
                            chosen=alternative
                            fallback_warnings.append(f"{subject}: insufficient verified target questions; using verified {chapter} questions")
                            break
                        if len(tried)>=5:break
                if len(chosen)<20:
                    raise RuntimeError(f"{subject} has only {len(chosen)} unused indexed questions")
                questions.extend({**q,"subject":subject} for q in chosen)
            # Verify source hashes once per packet before rendering.
            docs={q["doc"]:q["path"] for q in questions}
            for h,path in docs.items():
                if sha(path)!=h:raise RuntimeError("Source changed during planning: "+Path(path).name)
            from .sources import annotate, write as write_sources
            questions=annotate(questions,cached_only=True)
            from .typeset import prepare
            questions=prepare(questions)
            from .render import render, layout
            DAILY.mkdir(parents=True,exist_ok=True)
            dest=DAILY/day.isoformat()
            if dest.exists():raise RuntimeError("A packet folder already exists and needs inspection")
            with tempfile.TemporaryDirectory(dir=DAILY) as tmp:
                stage=Path(tmp)/"packet";stage.mkdir()
                from .typeset import render_verified
                questions,audit=render_verified(stage/"Packet.pdf",day,questions,events)
                atomic(stage/"Quality.json",json.dumps(audit,ensure_ascii=False,indent=2).encode())
                m={"day":day.isoformat(),"created":now().isoformat(),"focus":focus,"input_signature":signature,
                   "pdf_sha256":sha(stage/"Packet.pdf"),"questions":questions,"layout":layout(questions),
                   "warnings":fallback_warnings+[f'{s}: only {sum(q["subject"]==s and q["kind"]=="dpp" for q in questions)} verified DPP questions selected'
                     for s in subjects if sum(q["subject"]==s and q["kind"]=="dpp" for q in questions)<8]}
                atomic(stage/"manifest.json",json.dumps(m,ensure_ascii=False,indent=2).encode())
                os.rename(stage,dest)
            recover(db)
            try:write_sources(day,questions)
            except Exception as exc:job(db,"sources","attention",f"{type(exc).__name__}: {exc}"[:200])
            from .keys import make
            try:make(day,questions,resolve=False)
            except Exception as exc:job(db,"answer references","attention",str(exc)[:200])
            job(db,"planner","ok","Published "+day.isoformat())
            return {"state":"created","path":str(dest/"Packet.pdf"),"warnings":m["warnings"]}
        finally:db.close()

def repair_rebuild():
    journal=HOME/"rebuild-journal.json"
    if not journal.exists():return
    with lock("rebuild"):
        data=json.loads(journal.read_text())
        folder=DAILY/data["day"];archive=Path(data["archive"])
        if not folder.exists() and archive.exists():
            DAILY.mkdir(parents=True,exist_ok=True)
            os.rename(archive,folder)
        db=connect()
        try:recover(db)
        finally:db.close()
        journal.unlink(missing_ok=True)

def tick():
    try:
        repair_rebuild()
    except RuntimeError as exc:
        if "already running" not in str(exc):raise
        return [{"state":"pending","reason":str(exc)}]
    db=connect()
    try:
        clock=now();today=clock.date()
        start=setting(db,"start_day",str(today))
        days=[today] if str(today)>=start else []
        # Keep tomorrow staged whenever the Mac is awake. A sleeping or
        # discharged Mac cannot run the overnight calendar job.
        if str(today+timedelta(days=1))>=start:
            days.append(today+timedelta(days=1))
        results=[]
        for day in days:
            try:
                # Before the study window, refresh an unsubmitted packet when
                # its source notices or focus have changed.
                row=db.execute("SELECT manifest FROM packets WHERE day=?",(str(day),)).fetchone()
                early=(day>today or clock.hour<2)
                if row and early:
                    m=json.loads(Path(row[0]).read_text())
                    changed=m.get("input_signature")!=input_signature(db,day)
                    submitted=db.execute("SELECT 1 FROM submissions WHERE day=?",(str(day),)).fetchone()
                    if changed and not submitted:
                        results.append(rebuild(day));continue
                results.append(build(day))
            except Exception as exc:
                job(db,"planner","attention",f"{day}: {exc}")
                results.append({"state":"pending","day":str(day),"reason":str(exc)})
        readiness=[]
        for day in (today,today+timedelta(days=1)):
            row=db.execute("SELECT path FROM packets WHERE day=?",(str(day),)).fetchone()
            readiness.append(str(day)+(": ready" if row and Path(row[0]).is_file() else ": missing"))
        missing=any(x.endswith(": missing") for x in readiness)
        job(db,"readiness","attention" if missing else "ok"," · ".join(readiness))
        try:
            from .typeset import apply_nightly
            apply_nightly()
        except (OSError,ValueError,RuntimeError) as exc:
            job(db,"typeset","attention","Nightly layout retained: "+str(exc)[:150])
        return results
    finally:db.close()

def rebuild(day):
    """Replace an unsubmitted packet, retaining the previous version for recovery."""
    day=str(day)
    with lock("rebuild"):
        db=connect()
        try:
            if db.execute("SELECT 1 FROM submissions WHERE day=?",(day,)).fetchone():
                raise ValueError("A submission exists for this day")
            row=db.execute("SELECT * FROM packets WHERE day=?",(day,)).fetchone()
            if not row:return build(date.fromisoformat(day))
            folder=DAILY/day
            manifest=json.loads((folder/"manifest.json").read_text())
            archived=HOME/"Superseded"/(day+"-"+now().strftime("%Y%m%d-%H%M%S-%f"))
            archived.parent.mkdir(parents=True,exist_ok=True)
            journal=HOME/"rebuild-journal.json"
            atomic(journal,json.dumps({"day":day,"archive":str(archived)}).encode())
            os.rename(folder,archived)
            for q in manifest["questions"]:
                db.execute("DELETE FROM assigned WHERE question=? AND day=?",(q["id"],day))
            db.execute("DELETE FROM packets WHERE day=?",(day,));db.commit()
            try:
                result=build(date.fromisoformat(day))
                journal.unlink(missing_ok=True)
                return result
            except BaseException:
                if folder.exists():shutil.rmtree(folder)
                os.rename(archived,folder)
                recover(db)
                journal.unlink(missing_ok=True)
                raise
        finally:db.close()

def refresh_layout(day):
    """Re-render an unsubmitted packet without changing its questions."""
    day=date.fromisoformat(str(day)).isoformat()
    from .sources import annotate,write as write_sources
    from .render import render,layout
    with lock("publish"):
        db=connect()
        try:
            if db.execute("SELECT 1 FROM submissions WHERE day=?",(day,)).fetchone():
                raise ValueError("A submission already exists")
            folder=DAILY/day
            manifest=json.loads((folder/"manifest.json").read_text())
            questions=manifest["questions"]
            from .typeset import prepare
            questions=prepare(questions)
            events,_,_=context(db,date.fromisoformat(day))
            archive=HOME/"Superseded"/("repack-"+day+"-"+now().strftime("%Y%m%d-%H%M%S-%f"))
            archive.parent.mkdir(parents=True,exist_ok=True)
            with tempfile.TemporaryDirectory(dir=DAILY) as tmp:
                stage=Path(tmp)/"packet";stage.mkdir()
                from .typeset import render_verified
                questions,audit=render_verified(stage/"Packet.pdf",date.fromisoformat(day),questions,events)
                atomic(stage/"Quality.json",json.dumps(audit,ensure_ascii=False,indent=2).encode())
                manifest.update(questions=questions,layout=layout(questions),pdf_sha256=sha(stage/"Packet.pdf"))
                atomic(stage/"manifest.json",json.dumps(manifest,ensure_ascii=False,indent=2).encode())
                os.rename(folder,archive)
                try:os.rename(stage,folder)
                except BaseException:
                    os.rename(archive,folder);raise
            write_sources(day,questions)
            return str(folder/"Packet.pdf")
        finally:db.close()
