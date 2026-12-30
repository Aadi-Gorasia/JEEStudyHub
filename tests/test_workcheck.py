import test_env
import unittest
from unittest.mock import patch
from jeehub import workcheck

class WorkCheckTests(unittest.TestCase):
    @patch("jeehub.workcheck.ask")
    def test_ambiguous_mark_never_solved(self, ask):
        ask.return_value={"selected":None,"evidence":"Several marks"}
        result=workcheck.check("blank","marked")
        self.assertIsNone(result["selected"])
        self.assertEqual(ask.call_count,1)

    @patch("jeehub.workcheck.ask")
    def test_solver_does_not_receive_student_work(self, ask):
        ask.side_effect=[{"selected":"A","evidence":"Tick"},
                         {"answer":"C","reason":"Calculation","uncertain":False}]
        result=workcheck.check("blank","marked")
        self.assertEqual(ask.call_args_list[1].args[2],["blank"])
        self.assertEqual(result["predicted"],"C")
        self.assertFalse(result["uncertain"])

    @patch("jeehub.workcheck.ask")
    def test_uncertain_solver_not_confident(self, ask):
        ask.side_effect=[{"selected":"A"},{"answer":"C","uncertain":True}]
        self.assertTrue(workcheck.check("blank","marked")["uncertain"])

if __name__=="__main__":unittest.main()
