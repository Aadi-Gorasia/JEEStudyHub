"""Small, bounded math typesetter. No TeX execution or external programs."""
import re
import pymupdf as pdf
from .typography import QUESTION_FONT as FONT

COMMANDS={
 "alpha":"α","beta":"β","gamma":"γ","delta":"δ","epsilon":"ε","theta":"θ",
 "lambda":"λ","mu":"μ","nu":"ν","rho":"ρ","sigma":"σ","tau":"τ","phi":"φ",
 "chi":"χ","psi":"ψ","omega":"ω","Delta":"Δ","Gamma":"Γ","Omega":"Ω",
 "Sigma":"Σ","Pi":"Π","Theta":"Θ","pi":"π","infty":"∞","partial":"∂",
 "int":"∫","sum":"∑","prod":"∏","times":"×","cdot":"·","pm":"±",
 "le":"≤","leq":"≤","ge":"≥","geq":"≥","neq":"≠","approx":"≈",
 "circ":"°","in":"∈","sin":"sin","cos":"cos","tan":"tan","log":"log","ln":"ln","lim":"lim",
}
class MathError(ValueError):pass

def parse(s):
    if not isinstance(s,str) or not 1<=len(s)<=180:raise MathError("Invalid math length")
    tokens=re.findall(r"\\[A-Za-z]+|\\.|.",s)
    tokens=[t for t in tokens if not t.isspace()]
    if len(tokens)>100:raise MathError("Math expression too long")
    i=0
    def group(depth):
        nonlocal i
        if i>=len(tokens) or tokens[i]!="{":raise MathError("Expected a braced group")
        i+=1
        out=sequence(depth+1,True)
        return out
    def atom(depth):
        nonlocal i
        if depth>8 or i>=len(tokens):raise MathError("Incomplete math expression")
        t=tokens[i];i+=1
        if t=="{":
            return sequence(depth+1,True)
        if t==r"\frac":return ("frac",group(depth),group(depth))
        if t==r"\sqrt":return ("sqrt",group(depth))
        if t.startswith("\\"):
            name=t[1:]
            if name not in COMMANDS:raise MathError("Unsupported math command")
            return ("text",COMMANDS[name])
        if t in "{}^_" or not (t.isascii() and (t.isalnum() or t in "+-=()/[]|!<>,.:")):
            if t not in "αβγδθλμπρσφωΩΔΣ∞−×÷±≤≥≠≈∫∑√°·":
                raise MathError("Unsupported math character")
        if t in "{}^_":raise MathError("Unexpected math token")
        if not FONT.has_glyph(ord(t),fallback=False):raise MathError("Unsupported glyph")
        return ("text",t)
    def sequence(depth,braced):
        nonlocal i
        if depth>8:raise MathError("Math nesting too deep")
        out=[]
        while i<len(tokens):
            if tokens[i]=="}":
                if not braced:raise MathError("Unexpected closing brace")
                i+=1;break
            node=atom(depth)
            sup=sub=None
            while i<len(tokens) and tokens[i] in ("^","_"):
                op=tokens[i];i+=1
                arg=atom(depth+1)
                if op=="^":
                    if sup is not None:raise MathError("Duplicate superscript")
                    sup=arg
                else:
                    if sub is not None:raise MathError("Duplicate subscript")
                    sub=arg
            if sup is not None or sub is not None:node=("scripts",node,sup,sub)
            out.append(node)
        else:
            if braced:raise MathError("Missing closing brace")
        if not out:raise MathError("Empty math group")
        return ("seq",out)
    result=sequence(0,False)
    if i!=len(tokens):raise MathError("Unexpected math tokens")
    return result

def layout(node,size):
    """Return width, ascent, descent and drawing operations relative to baseline."""
    kind=node[0]
    if kind=="text":
        text=node[1]
        return FONT.text_length(text,fontsize=size),size*.88,size*.25,[("text",0,0,text,size)]
    if kind=="seq":
        width=asc=desc=0;ops=[]
        for child in node[1]:
            w,a,d,sub=layout(child,size)
            ops.extend(shift(sub,width,0));width+=w;asc=max(asc,a);desc=max(desc,d)
        return width,asc,desc,ops
    if kind=="frac":
        nw,na,nd,no=layout(node[1],size*.82)
        dw,da,dd,do=layout(node[2],size*.82)
        w=max(nw,dw)+size*.35;gap=size*.18;bar=-size*.25
        ny=bar-gap-nd;dy=bar+gap+da
        return w,na-ny,dy+dd,shift(no,(w-nw)/2,ny)+[("line",0,bar,w,bar)]+shift(do,(w-dw)/2,dy)
    if kind=="sqrt":
        w,a,d,ops=layout(node[1],size)
        root=FONT.text_length("√",fontsize=size*1.1);top=-a-size*.08
        return root+w+size*.12,max(a+size*.08,size),d,[
            ("text",0,0,"√",size*1.1),("line",root,top,root+w+size*.12,top)
        ]+shift(ops,root,0)
    if kind=="scripts":
        w,a,d,ops=layout(node[1],size);sw=0
        if node[2] is not None:
            ww,aa,dd,oo=layout(node[2],size*.68);y=-size*.62
            ops+=shift(oo,w,y);sw=max(sw,ww);a=max(a,aa-y)
        if node[3] is not None:
            ww,aa,dd,oo=layout(node[3],size*.68);y=size*.36
            ops+=shift(oo,w,y);sw=max(sw,ww);d=max(d,y+dd)
        return w+sw,a,d,ops
    raise MathError("Unknown math node")

def shift(ops,x,y):
    result=[]
    for op in ops:
        if op[0]=="text":result.append(("text",op[1]+x,op[2]+y,op[3],op[4]))
        else:result.append(("line",op[1]+x,op[2]+y,op[3]+x,op[4]+y))
    return result

def parts(body):
    if body.count("[[")!=body.count("]]"):raise MathError("Unclosed math marker")
    out=[];pos=0
    for m in re.finditer(r"\[\[(.*?)\]\]",body):
        if m.start() and not body[m.start()-1].isspace():raise MathError("Separate math with spaces")
        if m.end()<len(body) and not body[m.end()].isspace():raise MathError("Separate math with spaces")
        if m.start()>pos:out.append(("plain",body[pos:m.start()]))
        out.append(("math",parse(m[1])));pos=m.end()
    if pos<len(body):out.append(("plain",body[pos:]))
    return out

def inline(body,size):
    width=asc=desc=0;ops=[]
    for kind,value in parts(body):
        node=("text",value) if kind=="plain" else value
        w,a,d,sub=layout(node,size)
        ops+=shift(sub,width,0);width+=w;asc=max(asc,a);desc=max(desc,d)
    return width,asc,desc,ops

def visible(body):
    return "".join(op[3] for op in inline(body,10)[3] if op[0]=="text")
