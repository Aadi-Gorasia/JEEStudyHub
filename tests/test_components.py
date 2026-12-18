import test_env
import unittest
from unittest.mock import patch
from datetime import date
from jeehub.indexer import regions
from jeehub.schedule import blocks
from jeehub.topics import kind_match,subject_match,topic_match
from jeehub.homework import NUMBERS,SECTION

class ComponentTests(unittest.TestCase):
    def test_column_boundaries(self):
        lines=[
          {"text":"1. What is the force? (a) 1 (b) 2","box":[.05,.2,.43,.25],"column":0},
          {"text":"2. Find the value of x? (a) 3 (b) 4","box":[.05,.4,.43,.45],"column":0},
          {"text":"3. Calculate the mass? (a) 5 (b) 6","box":[.55,.2,.93,.25],"column":1}]
        rs=regions(lines)
        self.assertEqual(len(rs),3)
        self.assertLessEqual(rs[0][1][2],.49)
        self.assertGreaterEqual(rs[2][1][0],.49)
    def test_answer_bar_is_outside_question(self):
        lines=[{"text":"1. Which value is correct?","box":[.05,.1,.4,.13]},
               {"text":"(a) 1 (b) 2","box":[.06,.15,.4,.17]},
               {"text":"(c) 3 (d) 4","box":[.06,.18,.4,.20]},
               {"text":"Key","box":[.06,.23,.2,.25]},
               {"text":"2. (a)","box":[.06,.26,.2,.28]}]
        result=regions(lines)
        self.assertEqual(len(result),1)
        self.assertLess(result[0][1][3],.23)
        self.assertNotIn("Key",result[0][2])
    def test_schedule_fits_standard_window(self):
        q=[{"subject":s} for s,n in [("Physics",23),("Chemistry",23),("Mathematics",22)] for _ in range(n)]
        b=blocks(q)
        self.assertTrue(b["fits"])
        self.assertEqual(b["estimate_end"],"06:00")
        self.assertFalse(blocks(q+q)["fits"])
    def test_source_classification(self):
        self.assertEqual(kind_match("Ionic Equilibrium DPP.pdf"),"dpp")
        self.assertEqual(kind_match("DPP solutions.pdf"),"key")
        self.assertEqual(subject_match("Physics Homework"),"Physics")
        self.assertEqual(topic_match("Fluids - surface tension","Physics"),"Surface Tension")
    def test_reference_ranges(self):
        self.assertEqual(SECTION.search("Exercise-1 (39 to 44)")[2],"1")
        self.assertEqual(NUMBERS.findall("39 to 44, 47, 50-52"),[("39","44"),("47",""),("50","52")])

if __name__=="__main__":unittest.main()
