"""Install or remove this project's macOS user jobs."""
import argparse
import os
import plistlib
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent
AGENTS=Path.home()/"Library/LaunchAgents"
LOGS=Path.home()/"Study/JEE Prep/StudyHub/Logs"
PREFIX="com.aadigorasia.jeestudyhub."
DOMAIN=f"gui/{os.getuid()}"

def launchctl(*args,check=True):
    return subprocess.run(["/bin/launchctl",*args],check=check,capture_output=True,text=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--host",default="127.0.0.1")
    p.add_argument("--remove",action="store_true")
    p.add_argument("--peer",help="Personal iPad Tailscale hostname")
    p.add_argument("--only",choices=("collector","index","planner","review","dashboard","awake","transfer","notes","typeset","math-reader","vision-drafts","figure-trace","answer-refs","work-check"))
    a=p.parse_args()
    AGENTS.mkdir(parents=True,exist_ok=True);LOGS.mkdir(parents=True,exist_ok=True)
    if a.peer:
        sys.path.insert(0,str(ROOT))
        from jeehub.store import connect,put_setting
        db=connect();put_setting(db,"taildrop_peer",a.peer);db.close()
    names=("collector","index","planner","review","dashboard","awake","transfer","notes","typeset","math-reader","vision-drafts","figure-trace","answer-refs","work-check")
    for name in names:
        if a.only and name!=a.only:continue
        label=PREFIX+name
        launchctl("bootout",DOMAIN+"/"+label,check=False)
        path=AGENTS/(label+".plist")
        if a.remove:
            path.unlink(missing_ok=True);continue
        python=str(ROOT/".venv/bin/python")
        if name=="dashboard":
            args=[python,"-m","jeehub","serve","--host",a.host,"--port","8765"]
        elif name=="awake":args=["/usr/bin/caffeinate","-s"]
        else:
            command={"collector":"collect","index":"index","planner":"plan","review":"review","transfer":"transfer","notes":"notes","typeset":"typeset","math-reader":"math-reader","vision-drafts":"vision-drafts","figure-trace":"figure-trace","answer-refs":"answer-refs","work-check":"work-check"}[name]
            if name in ("collector","index","planner","notes","answer-refs"):
                args=["/usr/bin/caffeinate","-i",python,str(ROOT/"scripts/run_job.py"),command]
            else:args=["/usr/bin/caffeinate","-i",python,"-m","jeehub",command]
        cfg={"Label":label,"ProgramArguments":args,"WorkingDirectory":str(ROOT),
             "RunAtLoad":True,"StandardOutPath":str(LOGS/(name+".log")),
             "StandardErrorPath":str(LOGS/(name+".error.log"))}
        if name in ("dashboard","awake"):
            cfg.update(KeepAlive=True,ThrottleInterval=15)
        else:
            cfg["StartInterval"]={"collector":900,"index":600,"planner":300,"review":300,"transfer":300,"notes":900,"typeset":300,"math-reader":300,"vision-drafts":300,"figure-trace":300,"answer-refs":900,"work-check":600}[name]
            if name=="review":cfg["StartCalendarInterval"]={"Hour":23,"Minute":0}
            if name=="planner":cfg["StartCalendarInterval"]=[{"Hour":20,"Minute":0},{"Hour":2,"Minute":0}]
        path.write_bytes(plistlib.dumps(cfg))
        result=launchctl("bootstrap",DOMAIN,str(path),check=False)
        if result.returncode:
            raise RuntimeError(f"Could not start {label}: {result.stderr.strip()}")
        print("Started",name)
if __name__=="__main__":main()
