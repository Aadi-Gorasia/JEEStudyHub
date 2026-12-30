"""Install the user's periodic private snapshot publisher on macOS."""
import os
import plistlib
import subprocess
from pathlib import Path
from jeehub.store import HOME

root=Path(__file__).resolve().parent.parent
label="com.aadigorasia.jeestudyhub.vercel-publisher"
agents=Path.home()/"Library/LaunchAgents";agents.mkdir(parents=True,exist_ok=True)
logs=HOME/"Logs";logs.mkdir(parents=True,exist_ok=True)
domain=f"gui/{os.getuid()}"
subprocess.run(["launchctl","bootout",domain+"/"+label],capture_output=True)
cfg={"Label":label,"ProgramArguments":[str(root/".venv/bin/python"),str(root/"scripts/publish_vercel.py")],
     "WorkingDirectory":str(root),"RunAtLoad":True,"StartInterval":900,
     "EnvironmentVariables":{"PATH":"/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"},
     "StandardOutPath":str(logs/"vercel-publisher.log"),
     "StandardErrorPath":str(logs/"vercel-publisher.error.log")}
path=agents/(label+".plist");path.write_bytes(plistlib.dumps(cfg))
subprocess.run(["launchctl","bootstrap",domain,str(path)],check=True)
print("Private snapshot publisher installed.")
