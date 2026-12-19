import test_env
import unittest
from contextlib import ExitStack
from pathlib import Path
from datetime import date
from unittest.mock import patch
from jeehub.store import connect, HOME
from jeehub.volumes import volume_kind, outstanding_primary
from jeehub.planner import select

class VolumeTests(unittest.TestCase):
    def setUp(self):
        self.db=connect()
        for t in ("assigned","performance","submissions","packets","questions","documents"):
            self.db.execute("DELETE FROM "+t)
        self.db.commit()
        self.source=HOME/"fixture.txt"
        self.source.write_text("fixture")
    def tearDown(self):self.db.close()
    def add_source(self,kind,n):
        doc=kind
        self.db.execute("""INSERT INTO documents(hash,path,subject,kind,title,chapter,state)
          VALUES(?,?,?,?,?,?,?)""",(doc,str(self.source),"Physics",kind,kind,"Kinematics","catalogued"))
        for i in range(n):
            self.db.execute("INSERT INTO questions VALUES(?,?,?,?,?,?,?,?,?)",
              (f"{doc}:{i}",doc,1,i+1,"[0,0,1,1]",f"Question {i}","",
               "Kinematics","test"))
        if kind=="book":
            from jeehub.volumes import schema
            schema(self.db)
            self.db.execute("INSERT OR IGNORE INTO volume_checked VALUES(?,?,?)",(doc,1,"Kinematics"))
            self.db.execute("INSERT OR IGNORE INTO volume_roles VALUES(?,?,?)",(doc,1,"questions"))
        self.db.commit()
    def test_book_types(self):
        self.assertEqual(volume_kind(Path("Physics Galaxy/Mechanics.pdf")),"book")
        self.assertIsNone(volume_kind(Path("Physics Galaxy/Mechanics Solutions.pdf")))
        self.assertEqual(volume_kind(Path("Physics Module 1.pdf")),"module")
        self.assertEqual(volume_kind(Path("Cengage Algebra DPP.pdf")),"dpp")
    def choose(self):
        with ExitStack() as stack:
            for name in ("jeehub.library.index_target","jeehub.volumes.index_primary_volumes",
                         "jeehub.indexer.hydrate_chapter","jeehub.volumes.index_books"):
                stack.enter_context(patch(name,return_value=0))
            stack.enter_context(patch("jeehub.volumes.book_candidates",return_value=[("book",)]))
            stack.enter_context(patch("jeehub.volumes.audit_primary",return_value=True))
            ready=stack.enter_context(patch("jeehub.volumes.ready_for_books",return_value=True))
            stack.enter_context(patch("jeehub.indexer.verify_question",side_effect=lambda db,r:dict(r)))
            result=select(self.db,date(2030,1,1),"Physics",[],{"Physics":"Kinematics"},needed=5)
            return result,ready.called
    def test_no_books_with_primary_remainder(self):
        self.add_source("module",2);self.add_source("book",5)
        result,called=self.choose()
        self.assertEqual([q["kind"] for q in result],["module","module"])
        self.assertFalse(called)
    def test_books_after_primary_gate(self):
        self.add_source("book",5)
        result,called=self.choose()
        self.assertTrue(called)
        self.assertEqual([q["kind"] for q in result],["book"]*5)
