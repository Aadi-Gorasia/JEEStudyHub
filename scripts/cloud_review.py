"""Review uploaded packets on a hosted runner. Model suggestions remain provisional."""
import base64,hashlib,json,os,re,sys,urllib.error,urllib.request
import pymupdf as pdf

def call(path,data=None,raw=False):
    headers={"Authorization":"Bearer "+os.environ["JEEHUB_EDGE_TOKEN"],
             "User-Agent":"JEEStudyHub-Collector/1.0"}
    if data is not None:headers["Content-Type"]="application/json"
    req=urllib.request.Request(os.environ["JEEHUB_EDGE_URL"].rstrip("/")+path,
        data=json.dumps(data).encode() if data is not None else None,headers=headers)
    with urllib.request.urlopen(req,timeout=180) as r:
        return r.read() if raw else json.load(r)

def parse_model(response):
    t=response.get("response",response.get("choices",[{}])[0].get("message",{}).get("content",""))
    if isinstance(t,dict):return t
    if not isinstance(t,str):return {}
    try:return json.loads(re.sub(r"^\s*\x60\x60\x60(?:json)?|\x60\x60\x60\s*$","",t).strip())
    except ValueError:return {}

def infer_layout(doc,questions):
    """Find the question headers emitted by the cloud PDF writer."""
    found={}
    for page in doc:
        headers=[]
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines",[]):
                text="".join(s["text"] for s in line["spans"])
                m=re.match(r"^Q(\d+)\s*\|",text.strip())
                if m:headers.append((int(m[1]),line["bbox"]))
        headers.sort(key=lambda v:v[1][1])
        for j,(number,box) in enumerate(headers):
            if not 1<=number<=len(questions):continue
            bottom=headers[j+1][1][1]-5 if j+1<len(headers) else page.rect.height-50
            if bottom>box[3]+8:
                found.setdefault(number-1,[]).append({"page":page.number,"x":35,"y":box[3],
                    "width":525,"height":bottom-box[3]})
    return found

def crop(page,place):
    x,y,w,h=(place[k] for k in ("x","y","width","height"))
    # Legacy packet headers occupy the first 28 points of the box.
    return page.get_pixmap(matrix=pdf.Matrix(1.3,1.3),clip=pdf.Rect(x+3,y,x+w-3,y+h-3),
                          colorspace=pdf.csGRAY,alpha=False,annots=True)

def run(sub):
    sid=sub["id"];day=sub["day"]
    meta=call("/v1/review/packet/"+day)
    qs=meta["packet"]["questions"]
    original=call("/v1/pdf/"+day,raw=True)
    parts=[call("/v1/submission/"+sid+"/"+str(i),raw=True) for i in range((sub["size"]+699999)//700000)]
    marked=b"".join(parts)
    if len(marked)!=sub["size"] or hashlib.sha256(marked).hexdigest()!=sub["digest"]:
        call("/v1/review/attention",{"submission":sid,"detail":"Upload checksum mismatch"});return
    try:
        a=pdf.open(stream=original,filetype="pdf");b=pdf.open(stream=marked,filetype="pdf")
    except Exception:
        call("/v1/review/attention",{"submission":sid,"detail":"Invalid PDF"});return
    with a,b:
        if len(a)!=len(b):
            call("/v1/review/attention",{"submission":sid,"detail":"Page count differs from the original packet"});return
        if meta["layout"]:
            places={i:[dict(p,y=p["y"]+28,height=p["height"]-28)] for i,p in enumerate(meta["layout"])}
        else:places=infer_layout(a,qs)
        previous=call("/v1/review/status/"+day) if False else None
        # The pending endpoint supplies already saved IDs to resume safely.
        done=set(sub.get("completed",[]));pending=[];calls=0
        def save():
            if pending:
                call("/v1/review/record",{"submission":sid,"items":pending});pending.clear()
        for i,q in enumerate(qs):
            if q["id"] in done:continue
            areas=places.get(i,[])
            item={"id":q["id"],"number":i+1,"subject":q["subject"],"selected":None}
            if not areas:
                item.update(verdict="uncertain",evidence="Question location could not be verified.")
            else:
                changed=False;invalid=False;images=[];blanks=[]
                for p in areas:
                    page=p["page"]
                    if page>=len(a) or abs(a[page].rect.width-b[page].rect.width)>2 or abs(a[page].rect.height-b[page].rect.height)>2:
                        invalid=True;break
                    x=crop(a[page],p);y=crop(b[page],p)
                    if x.width!=y.width or x.height!=y.height:invalid=True;break
                    diff=sum(abs(m-n)>55 for m,n in zip(x.samples,y.samples))
                    if diff>len(x.samples)*0.45:invalid=True;break
                    if diff>=35:
                        changed=True;images.append(y.tobytes("png"));blanks.append(x.tobytes("png"))
                if invalid:item.update(verdict="uncertain",evidence="Page alignment or markings need review.")
                elif not changed:item.update(verdict="blank",evidence="No changed ink detected in the question area.")
                elif len(images)!=1:item.update(verdict="uncertain",evidence="Work spans multiple marked areas.")
                else:
                    if calls>=5:save();return
                    try:
                        out=call("/v1/read",{"image":base64.b64encode(images[0]).decode()})["output"]
                        calls+=1;r=parse_model(out);selected=r.get("selected")
                        if selected not in ("A","B","C","D"):selected=None
                        answer=q.get("answer")
                        if selected and answer in ("A","B","C","D"):
                            verdict="correct" if selected==answer else "incorrect"
                        else:verdict="uncertain"
                        evidence=str(r.get("evidence") or "No clear final option")
                        if answer not in ("A","B","C","D"):
                            evidence+=" · No verified answer key mapped."
                            if selected and calls<6:
                                suggestion=call("/v1/review/solve",{"image":base64.b64encode(blanks[0]).decode()})["output"]
                                calls+=1;guess=parse_model(suggestion)
                                if guess.get("answer") in ("A","B","C","D"):
                                    evidence+=" · Model suggestion "+guess["answer"]+" (unverified)."
                        item.update(selected=selected,verdict=verdict,evidence=evidence[:1000])
                    except (urllib.error.HTTPError,ValueError,KeyError):
                        save();return
            pending.append(item)
            if len(pending)>=10:save()
        save();call("/v1/review/record",{"submission":sid,"items":[],"done":True})

if __name__=="__main__":
    try:
        for sub in call("/v1/review/pending"):
            run(sub)
        print("Cloud review pass finished.")
    except Exception as exc:
        print("Cloud review stopped:",type(exc).__name__,file=sys.stderr);sys.exit(1)
