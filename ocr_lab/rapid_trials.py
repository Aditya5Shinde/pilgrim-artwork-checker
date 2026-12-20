"""Standalone RapidOCR experiments. No evaluation labels in the OCR functions."""
from pathlib import Path
import csv
import hashlib
import json
import re
import sys
import time
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageOps
from rapidocr_onnxruntime import RapidOCR

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "local/ocr-lab/rapid-trials"
# Group the flat and curved night cream and shampoo views on the evaluation side.
# These images were previously seen during development of the hybrid lab.
DEVELOPMENT = (1,2,4,5,6,7,8,16)
MODELS = {
    "en4": "e8770c967605983d1570cdf5352041dfb68fa0c21664f49f47b155abd3e0e318",
    "en5": "c3461add59bb4323ecba96a492ab75e06dda42467c9e3d0c18db5d1d21924be8",
    "rec6": "6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884",
}


def make_engine(key):
    if not key:
        return RapidOCR()
    if key.startswith("d6_"):
        detector=ROOT/"local/rapid-models/det6.onnx"
        if hashlib.sha256(detector.read_bytes()).hexdigest()!="090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f":
            raise ValueError("Detection model hash mismatch")
        engine=make_engine(key[3:])
        repl=RapidOCR(det_model_path=str(detector))
        engine.text_detector=repl.text_detector
        for attr in ["mean","std"]:
            getattr(engine.text_detector.preprocess_op[1],attr).fill(.5)
        return engine
    path=ROOT/"local/rapid-models"/(key+".onnx")
    if hashlib.sha256(path.read_bytes()).hexdigest()!=MODELS[key]:
        raise ValueError("Recognition model hash mismatch")
    return RapidOCR(rec_model_path=str(path))


def photo_cases():
    with (ROOT/"output/unseen-ocr/tesseract/comparison.csv").open(encoding="utf-8-sig") as fp:
        rows = list(csv.DictReader(fp))
    files = sorted({r["File"] for r in rows})
    assert len(files)==16 and len(rows)==80
    return [(i, f, [r["Visible text"] for r in rows if r["File"]==f]) for i,f in enumerate(files,1)]


def compact(s):
    return re.sub(r"\s+", "", s.casefold())


def read_image(data):
    from io import BytesIO
    if str(ROOT/"local/ocr-test-deps") not in sys.path:
        sys.path.insert(0, str(ROOT/"local/ocr-test-deps"))
    import pillow_jxl
    with Image.open(BytesIO(data)) as src:
        return ImageOps.exif_transpose(src).convert("RGB")


def normalized(im, mode):
    bgr = np.asarray(im)[:,:,::-1].copy()
    if mode in ("base","tight"):
        return bgr
    # Maximise the contrast of white-on-colour lettering before recognition.
    gray = bgr.min(axis=2) if mode.startswith("ink") else cv2.cvtColor(bgr,cv2.COLOR_BGR2GRAY)
    if np.median(gray)<155:
        gray=255-gray
    low,high=np.percentile(gray,[1,95])
    if high-low>18:
        gray=np.clip((gray.astype(np.float32)-low)*(255/(high-low)),0,255).astype(np.uint8)
    if mode.endswith("sharp"):
        gray=cv2.addWeighted(gray,1.65,cv2.GaussianBlur(gray,(0,0),1.4),-.65,0)
    elif mode.endswith("binary"):
        gray=cv2.adaptiveThreshold(gray,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY,31,7)
    return cv2.cvtColor(gray,cv2.COLOR_GRAY2BGR)


def detect(engine,im,mode):
    a=normalized(im,mode)
    params = dict(box_thresh=.5,unclip_ratio=1.6,text_score=.5) if mode=="base" else dict(box_thresh=.34,unclip_ratio=1.4,text_score=.5)
    rows,_=engine(a,**params)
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
    rows=detect(eng,im,"graysharp")
    if not rows:
        return first_pass,"base",[]
    result,log=numeric_retry(eng,im,rows)
    return result,model+"-graysharp",log


def trials(modes):
    OUT.mkdir(parents=True,exist_ok=True)
    key=None
    for mode in modes:
        model,_,variant=mode.rpartition("-")
        if key!=model:
            engine=make_engine(model)
            key=model
        readings={}
        for i,f,_ in photo_cases():
            if i not in DEVELOPMENT:
                continue
            data=(ROOT.parent/"New folder"/f).read_bytes()
            im=read_image(data)
            start=time.perf_counter()
            rows=detect(engine,im,variant)
            readings[f]=dict(rows=rows,sha256=hashlib.sha256(data).hexdigest(),seconds=round(time.perf_counter()-start,3))
            (OUT/(mode+".json")).write_text(json.dumps(readings,ensure_ascii=False),encoding="utf8")
            print(mode, i, len(rows),readings[f]["seconds"],flush=True)


if __name__=="__main__":
    trials(sys.argv[1:] or ["tight","ink","inksharp","graysharp","inkbinary"])
