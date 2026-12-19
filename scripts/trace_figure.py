"""Trace visible source figures locally. Output is a review draft, never a verified figure."""
import csv
import io
import json
import os
import subprocess
import sys
from collections import defaultdict

def trace(png, tesseract):
    import cv2
    import numpy as np
    image=cv2.imdecode(np.frombuffer(png,dtype=np.uint8),cv2.IMREAD_GRAYSCALE)
    if image is None:raise ValueError("Invalid image")
    h,w=image.shape
    if w*h>12000000:raise ValueError("Image too large")
    proc=subprocess.run([tesseract,"stdin","stdout","--psm","6","tsv"],
        input=png,capture_output=True,timeout=40,env={**os.environ,"OMP_THREAD_LIMIT":"1"})
    if proc.returncode:raise ValueError("Text detection failed")
    lines=defaultdict(list)
    for word in csv.DictReader(io.StringIO(proc.stdout.decode(errors="replace")),delimiter="\t"):
        if not word.get("text","").strip():continue
        try:
            x,y,ww,hh=map(int,(word["left"],word["top"],word["width"],word["height"]))
            lines[(word["block_num"],word["par_num"],word["line_num"])].append(
                (word["text"],x,y,ww,hh))
        except (KeyError,ValueError):continue
    mask=np.zeros((h,w),dtype=np.uint8)
    boxes={}
    import re
    for key,words in lines.items():
        text=" ".join(v[0] for v in words)
        x0=min(v[1] for v in words);y0=min(v[2] for v in words)
        x1=max(v[1]+v[3] for v in words);y1=max(v[2]+v[4] for v in words)
        if y1-y0>max(45,h*.17):continue
        prose=(len(words)>=4 and sum(c.isalpha() for c in text)>=16
               and not re.search(r"\bfigure\s*\([a-z]\)",text,re.I))
        options=(bool(re.match(r"\s*\([A-Da-d]\)",text)) or
                 len(re.findall(r"\([A-Da-d]\)",text))>=2) and "fig" not in text.lower()
        boxes[key]=(x0,y0,x1,y1,text)
        if prose or options:
            mask[max(0,y0-3):min(h,y1+4),max(0,x0-3):min(w,x1+4)]=255
    # Short final lines of a prose paragraph belong to the text as well.
    for key,(x0,y0,x1,y1,text) in boxes.items():
        if re.search(r"\bfigure\b",text,re.I):continue
        prev=(key[0],key[1],str(int(key[2])-1))
        if prev not in boxes:continue
        a,b,c,d,_=boxes[prev]
        if (d<=y0 and y0-d<=max(12,(y1-y0)*1.4) and abs(x0-a)<35
            and sum(c.isalpha() for c in text)>=4
            and mask[max(0,b):min(h,d),max(0,a):min(w,c)].any()):
            mask[max(0,y0-3):min(h,y1+4),max(0,x0-3):min(w,x1+4)]=255
    ink=cv2.adaptiveThreshold(image,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,31,14)
    ink[mask>0]=0
    # Remove isolated scan specks. Preserve thin, long strokes.
    n,labels,stats,_=cv2.connectedComponentsWithStats(ink,8)
    clean=np.zeros_like(ink)
    dots=np.zeros_like(ink)
    centers=np.zeros((h,w),dtype=np.float32)
    dot_ids=[]
    for i in range(1,n):
        x,y,ww,hh,area=stats[i]
        if area>=8 and (max(ww,hh)>=6 or area>=20):clean[labels==i]=255
        # Repeated small ink marks can encode a liquid surface or shading.
        if 3<=area<=30 and 2<=ww<=8 and 2<=hh<=8 and .5<=ww/hh<=2:
            centers[int(y+hh/2),int(x+ww/2)]=1
            dot_ids.append((i,x,y,ww,hh))
    neighbors=cv2.boxFilter(centers,-1,(35,35),normalize=False)
    for i,x,y,ww,hh in dot_ids:
        if neighbors[int(y+hh/2),int(x+ww/2)]>=5:
            region=labels[y:y+hh,x:x+ww]
            dots[y:y+hh,x:x+ww][region==i]=255
    # Locate the main drawing groups. OCR can miss a short prose line, so
    # exclude wide, shallow groups and crop to the drawing plus nearby labels.
    dilated=cv2.dilate(clean,cv2.getStructuringElement(cv2.MORPH_RECT,(15,15)))
    _,groups,stats,_=cv2.connectedComponentsWithStats(dilated,8)
    candidates=[]
    for i,(x,y,ww,hh,area) in enumerate(stats[1:],1):
        if ww>w*.28 and hh<h*.15:continue
        if ww>=25 and hh>=max(35,h*.12) and area>=150:
            candidates.append((i,x,y,ww,hh,area))
    if not candidates:raise ValueError("No distinct figure group found")
    largest=max(t[5] for t in candidates)
    main=[t for t in candidates if t[5]>=largest*.22]
    x0=max(0,min(t[1] for t in main)-25);y0=max(0,min(t[2] for t in main)-25)
    x1=min(w,max(t[1]+t[3] for t in main)+25);y1=min(h,max(t[2]+t[4] for t in main)+45)
    selected=np.zeros_like(clean);selected[y0:y1,x0:x1]=clean[y0:y1,x0:x1]
    for i,(x,y,ww,hh,area) in enumerate(stats[1:],1):
        if ww>w*.28 and hh<h*.15:
            selected[groups==i]=0
    selected[y0:y1,x0:x1]=cv2.bitwise_or(selected[y0:y1,x0:x1],dots[y0:y1,x0:x1])
    clean=selected
    contours,_=cv2.findContours(clean,cv2.RETR_TREE,cv2.CHAIN_APPROX_SIMPLE)
    paths=[]
    for contour in contours:
        if abs(cv2.contourArea(contour))<2:continue
        poly=cv2.approxPolyDP(contour,.55,True).reshape(-1,2)
        if len(poly)>=3:paths.append(poly)
    if not paths:raise ValueError("No figure strokes found")
    points=np.concatenate(paths)
    x0,y0=points.min(axis=0);x1,y1=points.max(axis=0)
    if x1-x0<25 or y1-y0<25:raise ValueError("Figure region too small")
    if len(paths)>1800 or sum(len(p) for p in paths)>18000:
        raise ValueError("Figure region too complex")
    result={"kind":"trace","aspect":round(float((x1-x0)/(y1-y0)),5),
        "paths":[[[round(float((x-x0)/(x1-x0)),5),round(float((y-y0)/(y1-y0)),5)]
                  for x,y in p] for p in paths]}
    return result,clean

if __name__=="__main__":
    import base64
    item=json.loads(sys.stdin.read())
    try:
        result,_=trace(base64.b64decode(item["png"]),item["tesseract"])
        print(json.dumps({"trace":result}))
    except Exception as exc:print(json.dumps({"error":str(exc)}))
