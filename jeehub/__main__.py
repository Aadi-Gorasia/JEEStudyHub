import argparse
import json
import traceback
from datetime import timedelta
from .store import connect, job, lock, now

def main():
    p=argparse.ArgumentParser()
    p.add_argument("command",choices=["init","index","collect","plan","review","cycle","serve","status","rebuild","transfer"])
    p.add_argument("--manual",action="store_true")
    p.add_argument("--host",default="127.0.0.1")
    p.add_argument("--port",type=int,default=8765)
    a=p.parse_args()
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
                    from .library import discover_library, resolve_unclassified, repair_title_metadata
                    added=discover(db)
                    library_added=discover_library(db)
                    repair_title_metadata(db)
                    resolved=resolve_unclassified(db)
                    n=run_index(db,30)
                    job(db,"index","ok",f"Indexed {n} pages, {added} modules and {library_added} library files")
                    print(n)
                finally:db.close()
        elif a.command=="collect":
            from .collector import collect
            print(collect())
        elif a.command=="plan":
            from .planner import tick
            print(json.dumps(tick()))
        elif a.command=="transfer":
            from .transfer import tick
            print(tick())
        elif a.command=="rebuild":
            from .planner import rebuild
            print(rebuild(now().date()+timedelta(days=1)))
        elif a.command=="review":
            from .review import tick
            print(tick(force=a.manual))
    except Exception as exc:
        db=connect();job(db,"collector" if a.command=="collect" else a.command,"attention",f"{type(exc).__name__}: {exc}"[:400]);db.close()
        traceback.print_exc()
        raise SystemExit(1)
if __name__=="__main__":main()
