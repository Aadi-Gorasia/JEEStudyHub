"""Stage all dated timetable entries, including explicitly unconfirmed topics."""
import os,sqlite3,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from jeehub.store import DB
def quote(x):
    if x is None:return "NULL"
    return "'"+str(x).replace("'","''").replace("\x00","")+"'"
def main():
    db=sqlite3.connect(f"file:{DB}?mode=ro",uri=True)
    fd=os.open(sys.argv[1],os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    count=0;skipped=0
    try:
        with os.fdopen(fd,"w") as out:
            for ident,day,kind,subject,topic,start,end,evidence,source,updated in db.execute("SELECT * FROM events"):
                if not day or kind not in ("class","test","no_class","revision","homework"):
                    skipped+=1;continue
                def timepart(s):
                    if not s:return None
                    import re
                    m=re.search(r"(?:^|T)([0-2]\d:[0-5]\d)",s)
                    return m[1] if m else None
                values=(ident,day,kind,subject or "",topic or "",timepart(start),timepart(end),updated or "")
                out.write("INSERT OR REPLACE INTO events VALUES("+",".join(map(quote,values))+");\n")
                out.write("INSERT OR REPLACE INTO event_sources VALUES("+",".join(map(quote,(ident,evidence,source,updated)))+");\n")
                count+=1
    finally:db.close()
    print("Staged",count,"events; skipped",skipped)
if __name__=="__main__":main()
