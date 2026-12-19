"""Offline Pix2Text batch reader. JSON lines in, JSON lines out."""
import base64
import contextlib
import io
import json
import sys

def main():
    from PIL import Image
    with contextlib.redirect_stdout(sys.stderr):
        from pix2text.text_formula_ocr import TextFormulaOCR
        reader=TextFormulaOCR.from_config({"languages":["en"]},device="cpu",
                                          enable_spell_checker=False)
    for line in sys.stdin:
        item=json.loads(line)
        try:
            image=Image.open(io.BytesIO(base64.b64decode(item["png"]))).convert("RGB")
            with contextlib.redirect_stdout(sys.stderr):
                raw=reader.recognize(image)
            print(json.dumps({"key":item["key"],"raw":str(raw)}),flush=True)
        except Exception as exc:
            print(json.dumps({"key":item["key"],"error":str(exc)[:200]}),flush=True)

if __name__=="__main__":main()
