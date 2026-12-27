"""Bound scheduled worker runtimes and clean up child processes on timeout."""
import os
import signal
import subprocess
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))

LIMITS={"plan":1800,"index":900,"notes":600,"collect":600,"answer-refs":1800}

def main():
    command=sys.argv[1]
    proc=subprocess.Popen([sys.executable,"-m","jeehub",command],start_new_session=True)
    def stop_child(signum,frame):
        try:os.killpg(proc.pid,signal.SIGTERM)
        except ProcessLookupError:pass
        raise SystemExit(128+signum)
    signal.signal(signal.SIGTERM,stop_child)
    signal.signal(signal.SIGINT,stop_child)
    try:return proc.wait(timeout=LIMITS[command])
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid,signal.SIGTERM)
        try:proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid,signal.SIGKILL);proc.wait()
        from jeehub.store import connect,job
        db=connect()
        try:job(db,{"plan":"planner","collect":"collector"}.get(command,command),
                "attention","Worker exceeded its time limit; next scheduled run will retry")
        finally:db.close()
        return 1

if __name__=="__main__":sys.exit(main())
