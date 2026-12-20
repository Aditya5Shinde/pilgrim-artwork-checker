"""Exploratory second phase. Developed after inspecting errors on all 32 cases."""
from functools import lru_cache
import math

import cv2
from .rapid_trials import compact, make_engine, normalized, recognizer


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


def replay():
    import hashlib
    import json
    from .rapid_trials import OUT, ROOT, read_image
    from .compare_rapid import assess
    frozen=json.loads((OUT/"runs.json").read_text(encoding="utf8"))
    output={}
    for c in frozen["cases"]:
        folder={"Original":ROOT/"data/artworks","Generated":ROOT/"output/upload-proofs",
                "Photo":ROOT.parent/"New folder"}[c["group"]]
        data=(folder/c["file"]).read_bytes()
        assert hashlib.sha256(data).hexdigest()==c["id"]
        image=read_image(data)
        rows,status=recover(image,c["tuned"]["rows"],c["base"]["kind"]=="Two-panel proof")
        output[c["id"]]=dict(status=status,result=assess(image,rows))
        if status!="skipped":
            print(status,c["file"],output[c["id"]]["result"]["text"])
    (OUT/"recovery.json").write_text(json.dumps(output,ensure_ascii=False),encoding="utf8")


if __name__=="__main__":
    replay()
