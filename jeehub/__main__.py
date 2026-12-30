import argparse
import json
import traceback
from datetime import timedelta
from .store import connect, job, lock, now

def main():
    p=argparse.ArgumentParser()
    p.add_argument("command",choices=["init","index","collect","plan","review","cycle","serve","status","rebuild","transfer","notes","refresh-layout","typeset","typeset-ai","math-reader","vision-drafts","figure-trace","vision-preview","typeset-queue","answer-refs","doctor","work-check","cloud-setup","cloud-status","cloud-benchmark"])
    p.add_argument("--manual",action="store_true")
    p.add_argument("--day")
    p.add_argument("--host",default="127.0.0.1")
    p.add_argument("--port",type=int,default=8765)
    a=p.parse_args()
    if a.command=="cloud-status":
        from .cloud_ai import status
        return print(json.dumps(status(),indent=2))
    if a.command=="cloud-benchmark":
        from .cloud_ai import benchmark
        if not a.day:p.error("--day is required")
        return print(json.dumps(benchmark(a.day),indent=2))
    if a.command=="cloud-setup":
        from .cloud_ai import setup
        return setup()
    if a.command=="doctor":
        from .doctor import run
        return print(json.dumps(run(),indent=2))
    if a.command=="serve":
        from .dashboard import serve
        return serve(a.host,a.port)
    if a.command=="status":
        from .dashboard import status
        return print(json.dumps(status(),indent=2))
    if a.command=="init":
        from .importer import import_local
        from .collector import seed_credentials
        db=connect();import_local(db);db.close();seed_credentials()
        return print("Initialized")
    if a.command=="cycle":
        # The independent workers can also be scheduled separately.
        import subprocess,sys
        for c in ("collect","index","plan","review","transfer"):
            subprocess.run([sys.executable,"-m","jeehub",c,"--manual"],check=False,timeout=3600)
        return
    try:
        if a.command=="index":
            from .indexer import run_index, discover
            with lock("index"):
                db=connect()
                try:
                    job(db,"index","running","Checking local sources")
                    from .notices import backfill
                    backfill(db)
                    from .library import discover_library, resolve_unclassified, repair_title_metadata
                    added=discover(db)
                    library_added=discover_library(db)
                    repair_title_metadata(db)
                    resolved=resolve_unclassified(db)
                    from .volumes import discover as discover_volumes, scan
                    volumes=discover_volumes(db)
                    scanned=scan(db,12)
                    n=run_index(db,12)
                    from .planner import prepare_targets
                    prepare_targets(db)
                    job(db,"index","ok",f"Indexed {n} pages, {library_added} sheets, {volumes} volumes; scanned {scanned} volume pages")
                    print(n)
                finally:db.close()
        elif a.command=="collect":
            from .collector import collect
            print(collect())
        elif a.command=="plan":
            from .planner import tick
            print(json.dumps(tick()))
        elif a.command=="refresh-layout":
            from .planner import refresh_layout
            print(refresh_layout(a.day or str(now().date()+timedelta(days=1))))
        elif a.command=="typeset":
            from .typeset import tick
            print(tick())
        elif a.command=="math-reader":
            from .mathreader import tick
            print(tick())
        elif a.command=="figure-trace":
            from .figuretrace import tick
            print(tick())
        elif a.command=="vision-drafts":
            from .visiondraft import tick
            print(tick())
        elif a.command=="vision-preview":
            from .visiondraft import preview_packet
            print(json.dumps(preview_packet(a.day or str(now().date()+timedelta(days=1)))))
        elif a.command=="typeset-ai":
            from .typeset import ai_tick
            print(ai_tick())
        elif a.command=="typeset-queue":
            from .typeset import enqueue_existing
            print(enqueue_existing())
        elif a.command=="notes":
            from .notes import tick
            print(tick())
        elif a.command=="transfer":
            from .transfer import tick
            print(tick())
        elif a.command=="answer-refs":
            from .answerrefs import tick
            tick()
        elif a.command=="rebuild":
            from .planner import rebuild
            print(rebuild(now().date()+timedelta(days=1)))
        elif a.command=="work-check":
            from .workcheck import tick
            from .cloud_ai import config
            print(tick(day=a.day,limit=60 if config() else 3))
        elif a.command=="review":
            from .review import tick
            print(tick(force=a.manual))
    except Exception as exc:
        if isinstance(exc,RuntimeError) and "already running" in str(exc):
            print(str(exc));return
        name={"collect":"collector","plan":"planner","rebuild":"planner","refresh-layout":"planner"}.get(a.command,a.command)
        db=connect();job(db,name,"attention",f"{type(exc).__name__}: {exc}"[:400]);db.close()
        traceback.print_exc()
        raise SystemExit(1)
if __name__=="__main__":main()
