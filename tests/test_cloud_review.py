import hashlib,unittest,copy
from unittest.mock import patch
import pymupdf as pdf
from scripts import cloud_review as review

def packet(marked=False):
    d=pdf.open();p=d.new_page()
    p.insert_text((45,80),"Q1 | module | 3 min")
    p.insert_text((45,110),"Find x. (A) 1 (B) 2 (C) 3 (D) 4")
    if marked:p.draw_circle((135,110),18,color=(0,0,1),width=3)
    b=d.tobytes();d.close();return b

class CloudReviewTest(unittest.TestCase):
    def test_marked_packet_with_verified_key(self):
        original,marked=packet(),packet(True);saved=[]
        sub={"id":"2026-12-05:"+"a"*64,"day":"2026-12-05","size":len(marked),
             "digest":hashlib.sha256(marked).hexdigest()}
        def call(path,data=None,raw=False):
            if path.startswith("/v1/review/packet/"):
                return {"packet":{"questions":[{"id":"q1","subject":"Physics","answer":"B"}]},"layout":None}
            if path.startswith("/v1/pdf/"):return original
            if path.startswith("/v1/submission/"):return marked
            if path=="/v1/read":return {"output":{"response":'{"selected":"B","evidence":"B marked"}'}}
            if path=="/v1/review/record":saved.append(copy.deepcopy(data));return {"saved":True}
            self.fail(path)
        with patch.object(review,"call",call):review.run(sub)
        self.assertEqual(saved[0]["items"][0]["verdict"],"correct")
        self.assertTrue(saved[-1]["done"])
    def test_unmarked_packet_is_not_graded(self):
        raw=packet();saved=[]
        sub={"id":"x","day":"2026-12-05","size":len(raw),"digest":hashlib.sha256(raw).hexdigest()}
        def call(path,data=None,raw=False):
            if path.startswith("/v1/review/packet/"):
                return {"packet":{"questions":[{"id":"q1","subject":"Physics"}]},"layout":None}
            if path.startswith(("/v1/pdf/","/v1/submission/")):return packet()
            if path=="/v1/review/record":saved.append(copy.deepcopy(data));return {}
            self.fail(path)
        # PDF serialization may generate a new ID, so use the exact same bytes.
        def stable(path,*args,**kwargs):
            if path.startswith(("/v1/pdf/","/v1/submission/")):return raw
            return call(path,*args,**kwargs)
        with patch.object(review,"call",stable):review.run(sub)
        self.assertEqual(saved[0]["items"][0]["verdict"],"blank")
