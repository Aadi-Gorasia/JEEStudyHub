import test_env
import unittest
from unittest.mock import patch
from datetime import date
import pymupdf
from jeehub.solutions import sections
from jeehub.indexer import regions
from jeehub.keys import make

class SolutionTests(unittest.TestCase):
    def test_sections(self):
        self.assertEqual([s for _,s in sections("EXERCISE # S-I\nEXERCISE # J-MAIN")],["S-I","J-MAIN"])
    def test_answers_never_question_regions(self):
        lines=[{"text":"ANSWER KEY","box":[.1,.05,.4,.08]},
               {"text":"1. Which of these values is correct?","box":[.1,.15,.6,.18]}]
        self.assertEqual(regions(lines),[])
    def test_separate_answer_pdf(self):
        from jeehub.store import HOME
        q={"path":"test.pdf","title":"test.pdf","doc":"abc","page":2,"number":1,"subject":"Physics"}
        with patch("jeehub.solutions.locate",return_value=None):
            path=make(date(2000,1,1),[q])
        with pymupdf.open(path) as pdf:
            self.assertIn("Answer unverified",pdf[0].get_text())
