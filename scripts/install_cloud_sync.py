"""Install the private web inbox consumer on the Mac."""
import os
import plistlib
import subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
LABEL="com.aadigorasia.jeestudyhub.cloud-sync"
LOG=Path.home()/"Study/JEE Prep/StudyHub/Logs"
LOG.mkdir(parents=True,exist_ok=True)
AGENTS=Path.home()/"Library/LaunchAgents";AGENTS.mkdir(parents=True,exist_ok=True)
domain=f"gui/{os.getuid()}"
subprocess.run(["launchctl","bootout",domain+"/"+LABEL],capture_output=True)
cfg={"Label":LABEL,"ProgramArguments":[str(ROOT/".venv/bin/python"),str(ROOT/"scripts/cloud_sync.py")],
     "WorkingDirectory":str(ROOT),"RunAtLoad":True,"StartInterval":600,
     "EnvironmentVariables":{"PATH":"/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"},
     "StandardOutPath":str(LOG/"cloud-sync.log"),"StandardErrorPath":str(LOG/"cloud-sync.error.log")}
path=AGENTS/(LABEL+".plist");path.write_bytes(plistlib.dumps(cfg))
subprocess.run(["launchctl","bootstrap",domain,str(path)],check=True)
print("Web inbox sync installed")
