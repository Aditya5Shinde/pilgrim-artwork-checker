"""Production inference from the frozen RapidOCR trial and curved-label retry."""
import hashlib
import math
import re
from functools import lru_cache
from pathlib import Path
from threading import Lock

import cv2
import numpy as np
from rapidocr_onnxruntime import RapidOCR

from checker import scan
from ocr_layout import classify, compact

LOCK = Lock()
ROOT = Path(__file__).resolve().parent
MODELS = {
    "en5": "c3461add59bb4323ecba96a492ab75e06dda42467c9e3d0c18db5d1d21924be8",
    "rec6": "6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884",
}


def make_engine(key):
    if key.startswith("d6_"):
        detector=ROOT/"models/det6.onnx"
        if hashlib.sha256(detector.read_bytes()).hexdigest()!="090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f":
            raise ValueError("Detection model hash mismatch")
        engine=make_engine(key[3:])
        repl=RapidOCR(det_model_path=str(detector))
        engine.text_detector=repl.text_detector
        for attr in ["mean","std"]:
            getattr(engine.text_detector.preprocess_op[1],attr).fill(.5)
        return engine
    path=ROOT/"models"/(key+".onnx")
    if hashlib.sha256(path.read_bytes()).hexdigest()!=MODELS[key]:
        raise ValueError("Recognition model hash mismatch")
    return RapidOCR(rec_model_path=str(path))


def normalized(im, mode):
    bgr = np.asarray(im)[:,:,::-1].copy()
    if mode == "tight":
        return bgr
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    if np.median(gray)<155:
        gray=255-gray
    low,high=np.percentile(gray,[1,95])
    if high-low>18:
        gray=np.clip((gray.astype(np.float32)-low)*(255/(high-low)),0,255).astype(np.uint8)
    gray = cv2.addWeighted(gray, 1.65, cv2.GaussianBlur(gray, (0, 0), 1.4), -.65, 0)
    return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)


def detect(engine, im):
    rows, _ = engine(normalized(im, "graysharp"), box_thresh=.34, unclip_ratio=1.4, text_score=.5)
    return [[p,s,round(float(conf),5)] for p,s,conf in rows or []]


def recognizer_for(rows):
    text=compact(" ".join(r[1] for r in rows))
    dense=any(word in text for word in ("ingredients","directions","precaution"))
    return "rec6" if dense else "en5"


def numeric_retry(engine,im,rows):
    """Look for a clipped suffix on a weak numeric token, without guessing one."""
    log=[]
    out=list(rows)
    for i,(poly,word,score) in enumerate(rows):
        if score>=.8 or not re.fullmatch(r"\d{1,4}",word) or len(log)>=6:
            continue
        xs,ys=zip(*poly)
        left,top,right,bottom=map(int,(min(xs),min(ys),max(xs),max(ys)))
        h=bottom-top
        if h<8:
            continue
        x=max(0,left-round(h*.10))
        widths=[min(im.width,right+round(h*f)) for f in (.32,.46)]
        if widths[0]==widths[1]:
            continue
        crops=[normalized(im.crop((x,top,end,bottom)),"tight") for end in widths]
        (t1,c1),(t2,c2)=engine.text_recognizer(crops)[0]
        accept=(t1==t2 and t1.startswith(word) and len(t1)>len(word)
                and not any(c.isdigit() for c in t1[len(word):])
                and min(c1,c2)>.68 and min(c1,c2)>score)
        log.append(dict(original=word,alternatives=[t1,t2],scores=[float(c1),float(c2)],accepted=bool(accept)))
        if accept:
            out[i]=[[[x,top],[widths[0],top],[widths[0],bottom],[x,bottom]],t1,float(min(c1,c2))]
    return out,log


@lru_cache(maxsize=2)
def recognizer(model):
    return make_engine(model)


def tuned(im,first_pass,is_proof):
    # The proof checker measures the original RapidOCR boxes in image pixels.
    if is_proof:
        return first_pass,"base",[]
    model=recognizer_for(first_pass)
    eng=recognizer(model)
    rows=detect(eng,im)
    if not rows:
        return first_pass,"base",[]
    result,log=numeric_retry(eng,im,rows)
    return result,model+"-graysharp",log


def sparse_reading(row):
    p,text,conf=row
    # A very wide box yielding only a few characters is a warning sign.
    width=math.dist(p[0],p[1])
    height=max(1,math.dist(p[0],p[3]))
    return conf<.80 and width/height>max(8,len(compact(text)))


def coverage(rows):
    return sum(len(compact(text)) for _,text,conf in rows if conf>=.80)


def overlap(a,b):
    def rect(poly):
        x,y=zip(*poly)
        return min(x),min(y),max(x),max(y)
    l,t,r,bottom=rect(a)
    x,y,u,v=rect(b)
    inter=max(0,min(r,u)-max(l,x))*max(0,min(bottom,v)-max(t,y))
    return inter/max(1,(r-l)*(bottom-t)+(u-x)*(v-y)-inter)


@lru_cache(maxsize=1)
def alternate():
    return make_engine("d6_rec6")


def recover(im,rows,is_proof):
    if is_proof or not any(sparse_reading(r) for r in rows):
        return rows,"skipped"
    # Counter horizontal compression on a curved surface. Keep original coordinates.
    scaled=cv2.resize(normalized(im,"graysharp"),None,fx=1.6,fy=1,interpolation=cv2.INTER_CUBIC)
    def infer(eng):
        detected,_=eng(scaled,box_thresh=.28,unclip_ratio=1.25,text_score=.5)
        return [[[[x*im.width/scaled.shape[1],y] for x,y in points],text,float(conf)]
                for points,text,conf in detected or []]
    candidate=infer(alternate())
    if coverage(candidate)<max(60,1.4*coverage(rows)):
        return rows,"rejected"
    # Substitute only overlapping, higher-confidence lines, never concatenate passes.
    if any(r[2]<.80 for r in candidate):
        second=infer(recognizer("rec6"))
        for i,(points,_,conf) in enumerate(candidate):
            if conf>=.80:
                continue
            same_line=[r for r in second if r[2]>.85 and overlap(points,r[0])>.55]
            if len(same_line)==1:
                candidate[i]=same_line[0]
    return candidate,"accepted"


def recognize(image, cached=None):
    # RapidOCR changes detector parameters on the engine during inference.
    with LOCK:
        try:
            initial = cached or scan(image)
        except ValueError:
            initial = []
        kind, _ = classify(image.width, initial)
        proof = kind == "Two-panel proof"
        rows, method, retries = tuned(image, initial, proof)
        rows, retry = recover(image, rows, proof)
        if not rows:
            raise ValueError("No text detected. Try a clearer image.")
        if not proof:
            kind, _ = classify(image.width, rows)
        info = dict(layout=kind, method=method, recovery=retry,
                    numeric_retries=len(retries), text="\n".join(r[1] for r in rows),
                    uncertain=[r[1] for r in rows if float(r[2]) < .80])
        return rows, info
