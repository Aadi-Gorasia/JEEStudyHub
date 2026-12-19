"""Offline batch OCR helper. Input and output are JSON lines."""
import base64
import contextlib
import json
import sys

def main():
    with contextlib.redirect_stdout(sys.stderr):
        from rapidocr_onnxruntime import RapidOCR
        engine=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1)
    for line in sys.stdin:
        try:
            item=json.loads(line)
            with contextlib.redirect_stdout(sys.stderr):
                result,_=engine(base64.b64decode(item["png"]),use_cls=False)
            lines=[{"text":str(r[1]),"confidence":float(r[2]),"box":[[float(x),float(y)] for x,y in r[0]]} for r in (result or [])]
            print(json.dumps({"key":item["key"],"lines":lines}),flush=True)
        except Exception as exc:
            print(json.dumps({"key":item.get("key"),"error":str(exc)[:160]}),flush=True)

if __name__=="__main__":main()
