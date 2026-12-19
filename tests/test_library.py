import test_env
import unittest
from pathlib import Path
from jeehub.library import classify_path
from jeehub.history import words, similar, repeated
from jeehub.topics import topic_match

class LibraryTests(unittest.TestCase):
    def test_sources_and_keys_are_separate(self):
        self.assertEqual(classify_path(Path("Physics/Star 01 GR Fluid Statics and Surface Tension Answer Key_cleaned.pdf"),"Physics"),
                         ("key","Surface Tension"))
        self.assertEqual(classify_path(Path("Math/ALLEN Maths Assignments (2024)/Assignment #B/Binomial.pdf"),"Mathematics"),
                         ("practice","Binomial Theorem"))
    def test_module_abbreviation(self):
        self.assertEqual(classify_path(Path("Chemistry/Chemistry Modules Allen/Physical/Ionic eqb.pdf"),"Chemistry"),
                         ("module","Ionic Equilibrium"))
    def test_unrelated_book_not_assigned(self):
        self.assertEqual(classify_path(Path("Physics/Fundamentals of Physics.pdf"),"Physics")[0],"other")
    def test_cross_copy_duplicate(self):
        a="1. A liquid rises in a capillary tube to a height of 10 cm. Find the radius of the tube when surface tension is given."
        b="7. A liquid rises in a capillary tube to a height of 10 cm. Find the radius of the tube when surface tension is given."
        self.assertTrue(repeated(b,[words(a)]))
        self.assertFalse(similar(words("Find x"),words("Find x")))
    def test_aliases(self):
        self.assertEqual(topic_match("COM DPP 02","Physics"),"Centre of Mass")
        self.assertEqual(topic_match("St line DPP","Mathematics"),"Straight Lines")
