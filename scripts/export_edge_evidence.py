"""Stage source-question images for cloud transcription. Does not upload secrets."""
import json
import os
import sqlite3
import sys
from pathlib import Path

import pymupdf as pdf

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from jeehub.store import DB

def main():
    target=Path(sys.argv[1])
    db=sqlite3.connect(f"file:{DB}?mode=ro",uri=True)
    fd=os.open(target,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    count=0; errors=[]
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as out:
            rows=db.execute("""SELECT q.id,q.box,q.page,d.path FROM questions q
              JOIN documents d ON d.hash=q.doc JOIN verified_pages v ON v.doc=q.doc AND v.page=q.page
              WHERE d.subject IN ('Physics','Chemistry','Mathematics')
              AND d.kind IN ('module','dpp','practice','book') AND q.chapter IS NOT NULL
              ORDER BY d.path,q.page""")
            doc=None;last=None
            try:
                for ident,box,page,path in rows:
                    try:
                        if path!=last:
                            if doc:doc.close()
                            doc=pdf.open(path);last=path
                        p=doc[page-1];r=p.rect;b=json.loads(box)
                        if not (len(b)==4 and 0<=b[0]<b[2]<=1 and 0<=b[1]<b[3]<=1):
                            raise ValueError("Invalid crop")
                        clip=pdf.Rect(b[0]*r.width,b[1]*r.height,b[2]*r.width,b[3]*r.height)
                        if clip.width<20 or clip.height<10:raise ValueError("Crop too small")
                        pix=p.get_pixmap(matrix=pdf.Matrix(2,2),clip=clip,colorspace=pdf.csGRAY,alpha=False)
                        image=pix.tobytes("jpeg",jpg_quality=90)
                        if len(image)>800000:raise ValueError("Image too large")
                        # Each SQL statement stays below D1's statement size limit.
                        out.write("DELETE FROM question_images WHERE id='"+ident.replace("'","''")+"';\n")
                        for i in range(0,len(image),30000):
                            chunk=image[i:i+30000].hex()
                            out.write("INSERT INTO question_images VALUES('"+ident.replace("'","''")+"',"+str(i//30000)+",X'"+chunk+"');\n")
                        out.write("INSERT OR IGNORE INTO extraction(id,updated) VALUES('"+ident.replace("'","''")+"','2026-12-31T00:00:00Z');\n")
                        count+=1
                    except Exception as exc:errors.append((ident,type(exc).__name__,str(exc)[:80]))
            finally:
                if doc:doc.close()
    finally:db.close()
    print(json.dumps({"staged":count,"errors":errors[:20],"error_count":len(errors)}))
    if errors:raise SystemExit(1)

if __name__=="__main__":main()
