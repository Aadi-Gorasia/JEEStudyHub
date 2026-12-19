import test_env
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from jeehub import mathreader, typeset
from jeehub.store import connect
import test_typeset

class MathReaderTests(unittest.TestCase):
    def test_bounded_translation(self):
        self.assertIsNotNone(mathreader.draft_spec(r"Find $\frac{x}{2}$ for positive x."))
        for raw in (r"Find $\begin{matrix} x \end{matrix}$", "Find $x", "[image] Find x"):
            self.assertIsNone(mathreader.draft_spec(raw))

    def test_reader_drafts_never_approve_themselves(self):
        helper=test_typeset.TypesetTests()
        helper.setUp()
        self.addCleanup(helper.doCleanups)
        q=helper.source(scan=True)
        typeset.prepare([q])
        db=connect()
        db.execute("DELETE FROM math_reads") if db.execute(
            "SELECT name FROM sqlite_master WHERE name='math_reads'").fetchone() else None
        db.execute("UPDATE typeset_jobs SET state='original' WHERE key=?",(typeset.source_key(q),))
        db.commit();db.close()
        result=SimpleNamespace(returncode=0,stdout=json.dumps({
            "key":typeset.source_key(q),"raw":r"Find $\frac{x}{2}$ for positive x."}),stderr="")
        with patch.object(mathreader,"python_path",return_value="/fake/python"), \
             patch.object(mathreader.subprocess,"run",return_value=result):
            self.assertEqual(mathreader.tick(),1)
        self.assertEqual(typeset.prepare([q])[0]["typeset"]["mode"],"original")
        self.assertTrue(any(d["key"]==typeset.source_key(q) and d["state"]=="pending"
                            for d in typeset.listing()))
