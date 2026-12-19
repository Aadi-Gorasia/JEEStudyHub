"""Conservative cross-document duplicate detection for previously issued questions."""
import re
from difflib import SequenceMatcher

def words(text):
    text=re.sub(r"^\s*(?:Q(?:uestion)?[.\s]*)?\d{1,3}[.)]?\s*","",text or "",flags=re.I)
    return re.findall(r"[a-z0-9]+",text.lower())[:70]

def shingles(tokens):
    return set(zip(*(tokens[i:] for i in range(4))))

def similar(a,b):
    if min(len(a),len(b))<9:return False
    x,y=shingles(a),shingles(b)
    overlap=len(x&y)
    if overlap<max(4,.68*min(len(x),len(y))):return False
    return SequenceMatcher(None,a,b,autojunk=False).ratio()>=.82

def issued_texts(db,subject):
    rows=db.execute("""SELECT q.text FROM assigned a JOIN questions q ON q.id=a.question
       JOIN documents d ON d.hash=q.doc WHERE d.subject=? AND q.text<>''""",(subject,))
    return [words(r[0]) for r in rows]

def repeated(text,previous):
    tokens=words(text)
    return any(similar(tokens,old) for old in previous)
