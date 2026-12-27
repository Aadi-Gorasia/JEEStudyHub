"""Install disabled-by-default systemd units on the copied Linux VM."""
import os
import pwd
import subprocess
import sys
from pathlib import Path

if os.geteuid()!=0 or not os.environ.get("SUDO_USER"):
    raise SystemExit("Run with sudo from the VM's normal SSH user.")
user=os.environ["SUDO_USER"]
account=pwd.getpwnam(user)
base=Path(__file__).resolve().parents[2]
app=base/"app"
if not str(base).startswith(account.pw_dir+"/") or any(c.isspace() for c in str(base)):
    raise SystemExit("Install from the normal user's jeehub-migration directory.")
if not (base/"study/StudyHub/hub.sqlite3").is_file():
    raise SystemExit("Restore the study database first.")
def run(*args):
    subprocess.run(args,check=True)
run("runuser","-u",user,"--","python3","-m","venv",str(app/".venv"))
run("runuser","-u",user,"--",str(app/".venv/bin/pip"),"install","-r",str(app/"requirements.txt"))
env=base/"hub.env"
env.write_text("JEEHUB_HOME="+str(base/"study/StudyHub")+"\n"
    "JEEHUB_PRIVATE="+str(base/"private")+"\n"
    "JEEHUB_MODEL=qwen2.5:3b\nJEEHUB_VISION_MODEL=qwen2.5vl:3b\n"
    "JEEHUB_DIAGRAM_MODEL=qwen2.5vl:3b\n"
    "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin\n"
    "TZ=Asia/Kolkata\n")
os.chmod(env,0o600);os.chown(env,account.pw_uid,account.pw_gid)
units=Path("/etc/systemd/system")
for name in ("jeehub-worker@.service","jeehub-dashboard.service"):
    content=(app/"deploy/cloud"/name).read_text().replace("@BASE@",str(base)).replace("@USER@",user)
    (units/name).write_text(content)
intervals={"collect":900,"index":600,"plan":300,"review":300,"transfer":300,"notes":900,
           "typeset":300,"math-reader":300,"vision-drafts":300,"figure-trace":300,"answer-refs":900}
for i,(worker,seconds) in enumerate(intervals.items()):
    (units/("jeehub-"+worker+".timer")).write_text(
        "[Unit]\nDescription=JEE Study Hub "+worker+" timer\n\n[Timer]\n"
        f"OnBootSec={60+i*15}s\nOnUnitInactiveSec={seconds}s\n"
        f"Unit=jeehub-worker@{worker}.service\n\n[Install]\nWantedBy=timers.target\n")
run("systemctl","daemon-reload")
print("Units installed, currently disabled. Follow deploy/cloud/README.md before starting them.")
