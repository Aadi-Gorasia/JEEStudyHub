"""Stage existing student packets and separate answer PDFs for private D1 import."""
import hashlib
import json
import os
import sqlite3
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from jeehub.store import DB,HOME,sha

def quote(s):
    return "'"+str(s).replace("'","''")+"'"

def main():
    target=Path(sys.argv[1])
    fd=os.open(target,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    db=sqlite3.connect(f"file:{DB}?mode=ro",uri=True)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as out:
            count=0
            for day,path,manifest in db.execute("SELECT day,path,manifest FROM packets ORDER BY day"):
                m=json.loads(Path(manifest).read_text())
                if sha(path)!=m["pdf_sha256"]:raise ValueError("Packet hash mismatch: "+day)
                questions=[]
                for q in m["questions"]:
                    questions.append({k:q.get(k) for k in ("id","subject","chapter","kind","reason")})
                body=json.dumps({"day":day,"state":"published","created":m["created"],
                                 "questions":questions},ensure_ascii=True)
                out.write("INSERT OR REPLACE INTO packets VALUES("+",".join(map(quote,(day,body,m["created"])))+");\n")
                files=[("packet",Path(path)),("answers",HOME/"Answer Keys"/(day+".pdf"))]
                for kind,source in files:
                    if not source.is_file():
                        print("Missing separate file",day,kind)
                        continue
                    if source.read_bytes()[:5]!=b"%PDF-":raise ValueError("Invalid PDF: "+day)
                    key=f"packets/{day}/{kind}.pdf"
                    out.write("DELETE FROM file_chunks WHERE key="+quote(key)+";\n")
                    out.write("INSERT OR REPLACE INTO files VALUES("+quote(key)+",X'',"+str(source.stat().st_size)+");\n")
                    with source.open("rb") as f:
                        for i,chunk in enumerate(iter(lambda:f.read(30000),b"")):
                            out.write("INSERT INTO file_chunks VALUES("+quote(key)+","+str(i)+",X'"+chunk.hex()+"');\n")
                    count+=1
            print("Staged PDF files:",count)
    finally:db.close()

if __name__=="__main__":main()
