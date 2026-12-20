"""Re-run on the same source files, keeping the lab and production results untouched."""
from collections import Counter
from time import perf_counter
import json
import hashlib
from .rapid_trials import (ROOT, OUT, DEVELOPMENT, photo_cases, detect, make_engine, tuned,
                           read_image, recognizer, compact)
from .pipeline import classify, match_product, analyze
from .engines import sources
from checker import engine, inspect_pack


def assess(im,rows):
    kind,_=classify(im.width,rows)
    code=match_product(im,rows) if kind=="Two-panel proof" else None
    report=inspect_pack(im,rows,code) if code else None
    return dict(kind=kind,code=code,report=report,text="\n".join(row[1] for row in rows),rows=rows)


def time_it(fn):
    start=perf_counter()
    out=fn()
    return out,round(perf_counter()-start,4)


def as_reference(previous, item):
    ref=previous[item["file"]]
    if ref['id']!=item['id']:
        raise ValueError("Image changed since the hybrid benchmark")
    return ref


def run():
    OUT.mkdir(exist_ok=True,parents=True)
    version=hashlib.sha256((ROOT/"ocr_lab/rapid_trials.py").read_bytes()).hexdigest()
    cfg=dict(source_sha256=version,development=list(DEVELOPMENT),cases=[])
    files=list(sources())
    if Counter(g for g,_ in files)!=Counter(Original=13,Generated=3,Photo=16):
        raise ValueError("Expected 13 original proofs, 3 generated proofs and 16 photos.")
    # Warm initialisation of both branches outside timing. No cached readings.
    from .engines import tesseract
    engine()
    existing=make_engine("")
    recognizer("en5")
    recognizer("rec6")
    from PIL import Image
    tesseract(Image.new("RGB",(200,160),"white"))
    for n,(group,path) in enumerate(files):
        data=path.read_bytes()
        im=read_image(data)
        case=dict(file=path.name,group=group,id=hashlib.sha256(data).hexdigest())
        def compare_hybrid():
            _,h=analyze(data,cache=False)
            return {k:h[k] for k in ("text","kind","code","report","reasons")}
        if n%2==0:
            hybrid,ht=time_it(compare_hybrid)
        def initial():
            return assess(im,detect(existing,im,"base"))
        base,bt=time_it(initial)
        proof=base["kind"]=="Two-panel proof"
        if proof:
            adj=base
            vanilla=base
            method="base"
            retries=[]
            dt=vt=0
        else:
            def apply():
                rows,k,log=tuned(im,base["rows"],proof)
                return assess(im,rows),k,log
            (adj,method,retries),dt=time_it(apply)
            vanilla,vt=time_it(lambda: assess(im,detect(existing,im,"graysharp")))
        if n%2:
            hybrid,ht=time_it(compare_hybrid)
        case.update(base=base,v3=vanilla,tuned=adj,hybrid=hybrid,method=method,retries=retries,
                    seconds=dict(base=bt,v3=bt+vt,tuned=bt+dt,hybrid=ht))
        cfg["cases"].append(case)
        (OUT/"runs.json").write_text(json.dumps(cfg,ensure_ascii=False),encoding="utf8")
        print(n+1,path.name,method,round(bt+dt,2),ht,flush=True)
    if hashlib.sha256((ROOT/"ocr_lab/rapid_trials.py").read_bytes()).hexdigest()!=version:
        raise ValueError("Settings changed during evaluation")


if __name__=="__main__":
    run()
