import test_env
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pymupdf as pdf
from jeehub.store import connect, sha
from jeehub import typeset

class TypesetTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        db=connect();typeset.schema(db)
        db.execute("DELETE FROM typeset_drafts");db.execute("DELETE FROM typeset_jobs")
        db.commit();db.close()

    def source(self,scan=False):
        path=self.root/("scan.pdf" if scan else "native.pdf")
        doc=pdf.open();p=doc.new_page(width=400,height=400)
        p.insert_text((35,60),"1. Which of these is a vector quantity?",fontsize=12)
        p.insert_text((35,82),"(A) Mass   (B) Velocity   (C) Time",fontsize=12)
        if scan:
            pix=p.get_pixmap(matrix=pdf.Matrix(2,2))
            out=pdf.open();pg=out.new_page(width=400,height=400)
            pg.insert_image(pg.rect,pixmap=pix);out.save(path);out.close()
        else:doc.save(path)
        doc.close()
        return {"id":str(path),"doc":sha(path),"path":str(path),"page":1,"number":1,
                "box":json.dumps([0,0,1,1]),"subject":"Physics","kind":"module",
                "chapter":"Vectors","source_label":"Exercise 1","minutes":2,"working":55}

    def test_native_roundtrip_and_packet(self):
        q=typeset.prepare([self.source()])[0]
        self.assertEqual(q["typeset"]["mode"],"native")
        target=self.root/"packet.pdf"
        qs,audit=typeset.render_verified(target,date(2030,1,1),[q],[])
        self.assertEqual(audit["counts"],{"native":1})
        with pdf.open(target) as d:
            self.assertIn("Which of these",d[1].get_text())
            self.assertTrue(any("Fira Sans Condensed Light" in f[3] for f in d[1].get_fonts()))
        self.assertEqual(audit["question_font"],"Fira Sans Condensed Light")

    def test_scanned_source_never_uses_unreviewed_draft(self):
        q=self.source(scan=True)
        self.assertEqual(typeset.prepare([q])[0]["typeset"]["mode"],"original")
        spec={"body":"1. Which of these is a vector quantity? (A) Mass (B) Velocity (C) Time",
              "diagram":None}
        with patch.object(typeset,"propose",return_value=spec),patch.object(typeset,"corroborate",return_value=False):
            typeset.ai_tick()
        draft=next(d for d in typeset.listing() if d["key"]==typeset.source_key(q))
        self.assertEqual(typeset.prepare([q])[0]["typeset"]["mode"],"original")
        with self.assertRaises(typeset.Unsafe):typeset.review(draft["revision"],"approved")
        with pdf.open(stream=typeset.preview(draft["revision"]),filetype="pdf") as d:self.assertEqual(len(d),2)
        typeset.review(draft["revision"],"approved",True)
        self.assertEqual(typeset.prepare([q])[0]["typeset"]["mode"],"reviewed")

    def test_changed_source_and_tampered_revision_fall_back(self):
        q=typeset.prepare([self.source()])[0]
        q["typeset"]["spec"]["body"]="A different question."
        self.assertIsNone(typeset.checked_spec(q))
        Path(q["path"]).write_bytes(b"changed")
        with self.assertRaises(RuntimeError):typeset.prepare([q])

    def test_diagrams_and_symbols(self):
        spec=typeset.validate_spec({"body":"Find α + β = 2.","diagram":[
            {"kind":"circle","center":[.5,.5],"radius":.3},
            {"kind":"label","at":[.5,.5],"text":"O"}]})
        typeset.figure_check(spec)
        for bad in [{"kind":"circle","center":[.5,.5],"radius":2},
                    {"kind":"script","text":"x"},{"kind":"line","a":[0,0],"b":[2,1]}]:
            with self.assertRaises(typeset.Unsafe):
                typeset.validate_spec({"body":"Find the area.","diagram":[bad]})
        with self.assertRaises(typeset.Unsafe):typeset.validate_spec({"body":"Solve \\frac{1}{2}"})

    def test_failed_reader_keeps_original(self):
        q=self.source(scan=True);typeset.prepare([q])
        with patch.object(typeset,"propose",side_effect=TimeoutError("offline")):
            for _ in range(3):typeset.ai_tick()
        self.assertEqual(typeset.prepare([q])[0]["typeset"]["mode"],"original")
        self.assertEqual(typeset.queue_status()["counts"]["failed"],1)
        self.assertEqual(typeset.retry_failed(),1)
        self.assertEqual(typeset.queue_status()["counts"]["queued"],1)

    def test_local_ocr_corroboration_with_launchd_path(self):
        from jeehub.ocr import tesseract_path
        if not tesseract_path():self.skipTest("Tesseract unavailable")
        path=self.root/"ocr.pdf"
        with pdf.open() as src:
            page=src.new_page(width=500,height=140)
            page.insert_text((30,55),"The temperature is constant.",fontsize=20)
            pix=page.get_pixmap(matrix=pdf.Matrix(2,2))
            with pdf.open() as scan:
                pg=scan.new_page(width=500,height=140)
                pg.insert_image(pg.rect,pixmap=pix);scan.save(path)
        row={"path":str(path),"doc":sha(path),"page":1,"number":1,"box":"[0,0,1,1]"}
        with patch.dict(os.environ,{"PATH":"/usr/bin:/bin:/usr/sbin:/sbin"}):
            self.assertTrue(typeset.corroborate(row,{"body":"The temperature is constant.","diagram":None}))
            self.assertFalse(typeset.corroborate(row,{"body":"The temperature is variable.","diagram":None}))

    def test_plain_candidate_rejects_math_and_low_confidence(self):
        self.assertIsNone(typeset.plain_candidate([{"text":"Find x = 2","confidence":1}]))
        self.assertIsNone(typeset.plain_candidate([{"text":"The temperature is constant.","confidence":.8}]))

    def test_native_prose_with_figure_preserves_source(self):
        from jeehub import vectorfont
        path=self.root/"figure.pdf"
        with pdf.open() as doc:
            page=doc.new_page(width=500,height=300)
            page.insert_text((30,50),"The temperature of the water is constant.",fontsize=14)
            page.draw_circle((250,160),35,color=(0,0,0))
            doc.save(path)
        q={"id":"figure","doc":sha(path),"path":str(path),"page":1,"number":1,
           "box":"[0,0,1,1]","subject":"Physics","kind":"module","chapter":"Heat"}
        spec=vectorfont.candidate(q)
        self.assertTrue(spec)
        before=sha(path)
        pix=vectorfont.pixmap(q,spec)
        self.assertGreater(pix.width,0)
        self.assertEqual(sha(path),before)
        prepared=typeset.prepare([q])
        self.assertEqual(prepared[0]["typeset"]["mode"],"vector")
        _,audit=typeset.render_verified(self.root/"figure-packet.pdf",date(2030,1,1),prepared,[])
        self.assertEqual(audit["counts"],{"vector":1})

    def test_reviewed_math_and_diagram_render_in_packet(self):
        q=self.source(scan=True);typeset.prepare([q])
        spec={"body":r"Evaluate [[\frac{x^{2}+1}{\sqrt{y}}]] for positive y.",
              "diagram":[{"kind":"circle","center":[.5,.5],"radius":.3},
                         {"kind":"label","at":[.5,.5],"text":"O"}]}
        with patch.object(typeset,"propose",return_value=spec),patch.object(typeset,"corroborate",return_value=False):
            typeset.ai_tick()
        draft=next(d for d in typeset.listing() if d["key"]==typeset.source_key(q))
        typeset.review(draft["revision"],"approved",True)
        prepared=typeset.prepare([q])[0]
        target=self.root/"math.pdf"
        _,audit=typeset.render_verified(target,date(2030,1,1),[prepared],[])
        self.assertEqual(audit["counts"],{"reviewed":1})
        with pdf.open(target) as d:self.assertIn("Evaluate",d[1].get_text())

if __name__=="__main__":unittest.main()

class MathLayoutTests(unittest.TestCase):
    def test_fraction_root_scripts_roundtrip(self):
        spec=typeset.validate_spec({"body":r"Evaluate [[\frac{x^{2}+1}{\sqrt{y}}]] for positive y."})
        typeset.figure_check(spec)
        from jeehub import mathlayout
        self.assertIn("√",mathlayout.visible(spec["body"]))

    def test_no_external_commands_or_malformed_math(self):
        for body in [r"Find [[\input{file}]] now.",r"Find [[\frac{x}]] now.",
                     r"Find [[x^{2]] now.",r"Find x[[y]] now."]:
            with self.assertRaises(typeset.Unsafe):typeset.validate_spec({"body":body})
