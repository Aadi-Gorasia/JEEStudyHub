import json
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from test_env import TEMP
import pymupdf
from jeehub import store, planner, review, learning
from jeehub.indexer import regions, running_header
from jeehub.topics import SUBJECTS, topic_match

class HubTests(unittest.TestCase):
    def setUp(self):
        assert str(store.HOME).startswith(str(Path(TEMP.name))), "Tests require an isolated workspace"
        self.db=store.connect()
        for table in ("assigned","packets","questions","documents","events","messages","submissions","performance","reports","settings"):
            self.db.execute("DELETE FROM "+table)
        self.db.commit()
        import shutil
        for folder in ("Daily","Working","Done","Reports","Superseded"):
            p=store.HOME/folder
            if p.exists():shutil.rmtree(p)
    def tearDown(self):self.db.close()
    def fixture(self):
        path=Path(TEMP.name)/"source.pdf"
        pdf=pymupdf.open()
        for i in range(1):
            p=pdf.new_page();p.insert_text((40,50),"Sample source question")
        pdf.save(path);pdf.close()
        for s in SUBJECTS:
            h=s
            self.db.execute("INSERT INTO documents(hash,path,subject,kind,title,chapter,state) VALUES(?,?,?,?,?,?,?)",
                            (h,str(path),s,"module",s,"Chapter","ready"))
            for n in range(1,46):
                ident=f"{s}:{n}"
                self.db.execute("INSERT INTO questions VALUES(?,?,?,?,?,?,?,?,?)",
                    (ident,h,1,n,json.dumps([.05,.1,.9,.2]),f"Find value for question {n}",ident,"Chapter","fixture"))
        self.db.commit()
        return path
    def test_topic_and_header(self):
        self.assertEqual(topic_match("Physics SHM","Physics"),"Oscillations")
        self.assertEqual(running_header([{"text":"BinomiolTheorem 72.27","box":[.75,.04,.9,.06]}],"Mathematics"),"Binomial Theorem")
        self.assertIsNone(running_header([{"text":"12. Find complex numbers","box":[.07,.04,.6,.06]}],"Mathematics"))
    def test_reject_answer_key(self):
        lines=[{"text":"3. (b) 4. (a) 5. (c)","box":[.1,.1,.4,.12]}]
        self.assertEqual(regions(lines),[])
    def test_full_cycle(self):
        path=self.fixture()
        # Fixture hash is the source hash, with unique document identities.
        # Publication verifies source hashes, so substitute only that check here.
        def verified(db,r):return dict(r)
        # Separate source files with actual hashes for publication.
        self.db.execute("DELETE FROM questions");self.db.execute("DELETE FROM documents");self.db.commit()
        for s in SUBJECTS:
            dest=Path(TEMP.name)/(s+".pdf");dest.write_bytes(path.read_bytes()+b"\n%"+s.encode())
            h=store.sha(dest)
            self.db.execute("INSERT INTO documents(hash,path,subject,kind,title,chapter,state) VALUES(?,?,?,?,?,?,?)",
                            (h,str(dest),s,"module",s,"Chapter","ready"))
            self.db.execute("INSERT OR REPLACE INTO verified_pages VALUES(?,?,?)",(h,1,"[]"))
            for n in range(1,46):
                ident=f"{s}:{n}"
                self.db.execute("INSERT INTO questions VALUES(?,?,?,?,?,?,?,?,?)",
                    (ident,h,1,n,json.dumps([.05,.1,.9,.2]),f"Find value for question {n}",ident,"Chapter","fixture"))
        self.db.commit()
        with patch("jeehub.indexer.hydrate_chapter"),patch("jeehub.indexer.verify_question",side_effect=verified):
            one=planner.build(date(2030,1,1));two=planner.build(date(2030,1,2))
            self.assertEqual(one["state"],"created")
            self.assertEqual(planner.build(date(2030,1,1))["state"],"existing")
        a=json.loads((store.HOME/"Daily/2030-01-01/manifest.json").read_text())
        b=json.loads((store.HOME/"Daily/2030-01-02/manifest.json").read_text())
        self.assertEqual(len(a["questions"]),60)
        self.assertFalse({q["id"] for q in a["questions"]}&{q["id"] for q in b["questions"]})
        data=Path(one["path"]).read_bytes()
        with patch("jeehub.planner.build",side_effect=RuntimeError("simulated failure")):
            with self.assertRaises(RuntimeError):planner.rebuild(date(2030,1,1))
        self.assertTrue((store.HOME/"Daily/2030-01-01/Packet.pdf").exists())
        result=review.inspect_upload("2030-01-01",data)
        self.assertEqual(result["marked"],0)
        doc=pymupdf.open(stream=data,filetype="pdf")
        for i,place in enumerate(a["layout"]):
            page=doc[place["page"]];x=place["x"];y=place["y"];h=place["height"]
            page.add_line_annot((x+15,y+h-35),(x+65,y+h-26)).update()
            if i==0:
                self.assertEqual(review.inspect_upload("2030-01-01",doc.tobytes())["state"],"working")
        self.assertEqual(review.inspect_upload("2030-01-01",doc.tobytes())["state"],"working")
        learning.save("2030-01-01",{q["id"]:"right" for q in a["questions"]})
        self.assertTrue((store.HOME/"Done/2030-01-01/Submission.pdf").exists())
        doc.close()
        review.confirm("2030-01-01")
        learning.save("2030-01-01",{a["questions"][0]["id"]:"wrong"})
        self.assertEqual(learning.due_chapter(self.db,date(2030,1,2),"Physics"),"Chapter")
        report=review.report(self.db,date(2030,1,1),date(2030,1,1),"day-2030-01-01")
        self.assertTrue(Path(report).is_file())
        self.assertTrue((store.HOME/"Done/2030-01-01/Submission.pdf").exists())
    def test_insufficient_never_publishes(self):
        with self.assertRaises(RuntimeError):planner.build(date(2030,2,1))
        self.assertFalse((store.HOME/"Daily/2030-02-01").exists())

if __name__=="__main__":unittest.main()
