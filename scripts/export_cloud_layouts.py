"""Stage packet geometry only. The SQL contains private study metadata."""
import json,os,sqlite3,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from jeehub.store import DB
target=Path(sys.argv[1])
fd=os.open(target,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
db=sqlite3.connect(f"file:{DB}?mode=ro",uri=True)
try:
    with os.fdopen(fd,"w") as f:
        for day,manifest in db.execute("SELECT day,manifest FROM packets"):
            m=json.loads(Path(manifest).read_text())
            layout=m.get("layout",[])
            if len(layout)!=len(m["questions"]) or not layout:continue
            q=lambda s:"'"+str(s).replace("'","''")+"'"
            f.write("INSERT OR REPLACE INTO packet_layouts VALUES("+q(day)+","+q(json.dumps(layout))+");\n")
finally:db.close()
