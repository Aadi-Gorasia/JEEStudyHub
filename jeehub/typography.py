"""Shared, locally bundled fonts for new packet content."""
from pathlib import Path
import pymupdf as pdf

FONT_DIR=Path(__file__).resolve().parent.parent/"web"/"fonts"
QUESTION_FONT=pdf.Font(fontfile=str(FONT_DIR/"FiraSansCondensed-Light.ttf"))

def pdf_text(page,point,text,fontsize=10,color=(0,0,0),weight="Regular"):
    """Embed the bundled font in generated PDF pages."""
    if weight not in ("Light","Regular","Medium"):raise ValueError("Invalid font weight")
    name="Study"+weight
    page.insert_font(fontname=name,fontfile=str(FONT_DIR/("FiraSansCondensed-"+weight+".ttf")))
    page.insert_text(point,str(text),fontsize=fontsize,fontname=name,color=color)
