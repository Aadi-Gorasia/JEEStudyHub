"""Restyle unambiguous native PDF prose while preserving source mathematics and figures."""
import json
import re
import pymupdf as pdf
from .typography import QUESTION_FONT as FONT, pdf_text

def candidate(q):
    from .typeset import rect_for
    with pdf.open(q["path"]) as doc:
        page=doc[q["page"]-1];crop=rect_for(q,page)
        if page.rotation:return None
        # Scans and hidden OCR layers are never edited here.
        if any(pdf.Rect(i["bbox"]).intersects(crop) for i in page.get_image_info()):return None
        if any(t.get("type")==3 and pdf.Rect(t["bbox"]).intersects(crop) for t in page.get_texttrace()):return None
        spans=[]
        for block in page.get_text("dict",flags=pdf.TEXTFLAGS_DICT & ~pdf.TEXT_PRESERVE_IMAGES)["blocks"]:
            for line in block.get("lines",[]):
                for span in line["spans"]:spans.append((line,span))
        drawings=[pdf.Rect(d["rect"])+(-1,-1,1,1) for d in page.get_drawings()]
        result=[]
        for i,(line,s) in enumerate(spans):
            text=s["text"];box=pdf.Rect(s["bbox"]);origin=s["origin"]
            if not crop.contains(box) or line.get("dir",(1,0))!=(1,0):continue
            if s.get("flags",0)&(1|2|16) or re.search(r"symbol|math|cmmi|cmsy",s["font"],re.I):continue
            if not re.fullmatch(r"[A-Za-z ,.?]+",text) or len(text.split())<5:continue
            if re.search(r"\b(?:[b-hj-zB-HJ-Z]|figure|diagram|equation|formula)\b",text):continue
            if any(box.intersects(b) for b in drawings):continue
            if any(i!=j and (box+(-.2,-.2,.2,.2)).intersects(pdf.Rect(other["bbox"]))
                   for j,(_,other) in enumerate(spans)):continue
            size=min(s["size"],box.width/max(.01,FONT.text_length(text,fontsize=1)),
                (origin[1]-box.y0)/max(.01,FONT.ascender),
                (box.y1-origin[1])/max(.01,-FONT.descender))
            if size<s["size"]*.78 or size<6:continue
            result.append({"text":text,"box":list(box),"origin":list(origin),"size":round(size,4)})
        return {"spans":result} if result else None

def pixmap(q, spec):
    from .typeset import rect_for,Unsafe
    # Recompute the source-bound selection before modifying a temporary copy.
    if candidate(q)!=spec:raise Unsafe("Native text selection changed")
    with pdf.open(q["path"]) as src, pdf.open() as out:
        out.insert_pdf(src,from_page=q["page"]-1,to_page=q["page"]-1)
        page=out[0];crop=rect_for(q,page)
        for s in spec["spans"]:
            box=pdf.Rect(s["box"])
            page.draw_rect(box,color=None,fill=(1,1,1),overlay=True)
            pdf_text(page,tuple(s["origin"]),s["text"],fontsize=s["size"],weight="Light")
        return page.get_pixmap(matrix=pdf.Matrix(2.3,2.3),clip=crop,alpha=False,annots=False)
