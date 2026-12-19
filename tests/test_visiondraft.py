import test_env
import unittest
from unittest.mock import patch
from jeehub import visiondraft, typeset
from jeehub.store import connect

class VisionDraftTests(unittest.TestCase):
    def test_primitives_are_bounded(self):
        shapes=visiondraft.normalize_diagram([{"kind":"line","a":[0,0],"b":[1,1],"extra":None}])
        spec=typeset.validate_spec({"body":"Find the marked length.","diagram":shapes})
        self.assertEqual(spec["diagram"][0]["kind"],"line")
        with self.assertRaises(typeset.Unsafe):
            typeset.validate_spec({"body":"Find the marked length.","diagram":[
                {"kind":"line","a":[0,0],"b":[5,1]}]})
        with self.assertRaises(typeset.Unsafe):
            visiondraft.normalize_diagram([{"kind":"arbitrary code"}])

    def test_missing_model_waits(self):
        with patch.object(visiondraft,"model_ready",return_value=False):
            self.assertEqual(visiondraft.tick(),0)
        db=connect()
        self.assertEqual(db.execute("SELECT state FROM jobs WHERE name='vision-drafts'").fetchone()[0],"waiting")
        db.close()
