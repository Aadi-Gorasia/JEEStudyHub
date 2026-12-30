"""Stage whole source pages so cloud OCR can follow columns and continuations."""
import json
import os
import sqlite3
import sys
from pathlib import Path
import pymupdf as pdf

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from jeehub.store import DB

def quote(s):return "'"+str(s).replace("'","''")+"'"

def main():
    target=Path(sys.argv[1])
    db=sqlite3.connect(f"file:{DB}?mode=ro",uri=True)
    fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    size=0;pages=0;refs=0;errors=[]
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as out:
            rows=db.execute("""SELECT q.id,q.doc,q.page,q.number,q.box,d.path FROM questions q
             JOIN documents d ON d.hash=q.doc JOIN verified_pages v ON v.doc=q.doc AND v.page=q.page
             WHERE d.subject IN ('Physics','Chemistry','Mathematics') AND q.chapter IS NOT NULL
             ORDER BY d.path,q.page""")
            doc=None;last=None;seen=set()
            try:
                for ident,hash_,page,number,box,path in rows:
                    try:
                        if path!=last:
                            if doc:doc.close()
                            doc=pdf.open(path);last=path
                        out.write("INSERT OR REPLACE INTO question_refs VALUES("+",".join(
                          [quote(ident),quote(hash_),str(page),str(number),quote(box)])+");\n")
                        refs+=1
                        for n in (page,page+1):
                            if n>len(doc) or (hash_,n) in seen:continue
                            pix=doc[n-1].get_pixmap(matrix=pdf.Matrix(1.65,1.65),colorspace=pdf.csGRAY,alpha=False)
                            image=pix.tobytes("jpeg",jpg_quality=86)
                            size+=len(image)
                            if size>260*1024*1024:raise RuntimeError("Page storage budget exceeded")
                            for i in range(0,len(image),30000):
                                out.write("INSERT OR REPLACE INTO source_pages VALUES("+quote(hash_)+","+str(n)+","+
                                  str(i//30000)+",X'"+image[i:i+30000].hex()+"');\n")
                            seen.add((hash_,n));pages+=1
                    except Exception as exc:errors.append((ident,type(exc).__name__,str(exc)[:80]))
            finally:
                if doc:doc.close()
    finally:db.close()
    print(json.dumps({"references":refs,"pages":pages,"image_MiB":round(size/2**20,1),
                      "errors":errors[:10],"error_count":len(errors)}))
    if errors:raise SystemExit(1)

if __name__=="__main__":main()
