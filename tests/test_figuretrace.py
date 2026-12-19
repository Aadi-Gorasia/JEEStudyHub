import test_env
import unittest
import pymupdf as pdf
from jeehub import typeset


class FigureTraceTests(unittest.TestCase):
    def test_trace_renders_vector_paths(self):
        trace={"kind":"trace","aspect":1,"paths":[
            [[0,0],[1,0],[1,1],[0,1]],
            [[.25,.25],[.75,.25],[.75,.75],[.25,.75]]
        ]}
        spec=typeset.validate_spec({"body":"Find the marked area.","diagram":[trace]})
        typeset.figure_check(spec)
        with pdf.open() as doc:
            page=doc.new_page(width=400,height=500)
            typeset.draw_spec(page,pdf.Rect(20,20,380,480),spec)
            self.assertTrue(page.get_drawings())
            self.assertFalse(page.get_images())

    def test_trace_rejects_invalid_coordinates_and_complexity(self):
        for trace in [
            {"kind":"trace","aspect":float("nan"),"paths":[[[0,0],[1,0],[1,1]]]},
            {"kind":"trace","aspect":1,"paths":[[[0,0],[1,0],[2,1]]]},
            {"kind":"trace","aspect":1,"paths":[[[0,0]]*18001]},
        ]:
            with self.assertRaises(typeset.Unsafe):
                typeset.validate_spec({"body":"Find the marked area.","diagram":[trace]})
