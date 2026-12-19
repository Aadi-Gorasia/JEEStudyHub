"""Read explicit homework references. Ambiguous references stay unconfirmed."""
import json
import re
from functools import lru_cache
import pymupdf
from .topics import subject_match, topic_match

SECTION=re.compile(r"\b(in[ -]?text|exercise|ex)\s*[-#:]?\s*(\d+)",re.I)
NUMBERS=re.compile(r"\b(\d{1,3})\s*(?:(?:to|[-–])\s*(\d{1,3}))?\b",re.I)

def references(db,day):
    result={}
    rows=db.execute("SELECT * FROM messages WHERE sent<? ORDER BY sent DESC LIMIT 1500",(str(day)+"T23:59:59",))
    for row in rows:
        text=row["text"] or ""
        if not re.search(r"\b(hw|homework|assignment)\b",text,re.I):continue
        subject=subject_match(text.splitlines()[0] if text.splitlines() else "")
        if not subject or subject in result:continue
        chapter=topic_match(text,subject)
        refs=[];kind=None
        for line in text.splitlines():
            if re.search(r"\b(dpp|dpps)\b",line,re.I):kind="dpp"
            if re.search(r"\bmodule\b",line,re.I):kind="module"
            m=SECTION.search(line)
            if re.search(r"\b(subjective|buffer qs|practice questions)\b",line,re.I) and re.search(r"[:\-–]",line):
                tail=re.split(r"[:\-–]",line,maxsplit=1)[-1]
                ranges=[(int(a),int(b or a)) for a,b in NUMBERS.findall(tail)]
                source="subjective" if "subjective" in line.lower() else "buffer" if "buffer" in line.lower() else None
                refs.append({"kind":"practice","source":source,"section":None,"ranges":ranges,
                             "complete":bool(re.search(r"\b(all|complete)\b",tail,re.I))})
            if m:
                is_intext=m[1].lower().replace("-","").replace(" ","")=="intext" or "intext" in line[:m.start()].lower()
                section=("intext" if is_intext else "exercise")+m[2]
                nums=line[m.end():]
                ranges=[(int(a),int(b or a)) for a,b in NUMBERS.findall(nums)]
                refs.append({"kind":kind,"section":section,"ranges":ranges,
                             "complete":bool(re.search(r"\b(all|complete)\b",nums,re.I))})
            elif re.search(r"\b(complete|all)\b",line,re.I) and kind:
                refs.append({"kind":kind,"section":None,"ranges":[],"complete":True})
        result[subject]={"chapter":chapter,"refs":refs,"message":f'{row["chat"]}:{row["id"]}',
                         "sent":row["sent"],"text":text}
    return result

@lru_cache(maxsize=16384)
def page_sections(path,page):
    hits=[]
    try:
        with pymupdf.open(path) as pdf:
            p=pdf[page-1]
            for block in p.get_text("dict",sort=True)["blocks"]:
                for line in block.get("lines",[]):
                    text="".join(s["text"] for s in line["spans"])
                    m=SECTION.search(text)
                    if m:
                        label=("intext" if m[1].lower().replace("-","").replace(" ","")=="intext" else "exercise")+m[2]
                        hits.append((line["bbox"][1]/p.rect.height,label))
    except (OSError,ValueError):pass
    return hits

def section_at(path,page,y):
    for n in range(page,max(0,page-21),-1):
        hits=[(pos,label) for pos,label in page_sections(path,n) if n!=page or pos<=y]
        if hits:return max(hits)[1]
    return None

def matches(q,hw):
    if not hw or not hw["chapter"] or (q["chapter"] or "").casefold()!=hw["chapter"].casefold():return False
    for r in hw["refs"]:
        if r["kind"] and r["kind"]!=q["kind"]:continue
        if r.get("source") and r["source"] not in q["title"].lower():continue
        if not r["complete"] and not any(a<=q["number"]<=b for a,b in r["ranges"]):continue
        if r["section"]:
            section=section_at(q["path"],q["page"],json.loads(q["box"])[1])
            if section!=r["section"]:continue
        if r["complete"] or any(a<=q["number"]<=b for a,b in r["ranges"]):return True
    return False

def summaries(homework):
    result=[]
    for subject,h in homework.items():
        items=[]
        for ref in h["refs"]:
            label=ref.get("source") or ref.get("kind") or "Source"
            if ref.get("section"):
                m=re.fullmatch(r"(intext|exercise)(\d+)",ref["section"])
                label+=(" · In-text " if m and m[1]=="intext" else " · Exercise ")+(m[2] if m else ref["section"])
            ranges=", ".join(str(a) if a==b else f"{a}–{b}" for a,b in ref["ranges"])
            items.append(label.title()+" "+("all" if ref["complete"] else ranges or "details unconfirmed"))
        result.append({"subject":subject,"chapter":h["chapter"] or "Chapter unconfirmed",
          "items":list(dict.fromkeys(items)) or ["Assignment details need review"],
          "sent":h["sent"][:10]})
    return result
