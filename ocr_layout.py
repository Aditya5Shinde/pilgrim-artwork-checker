"""Geometry-only routing of initial recognition results."""
import re
from statistics import median


def compact(text):
    return re.sub(r"\s+", "", text.casefold())


def box(row):
    x,y = zip(*row[0])
    return [int(min(x)), int(min(y)), int(max(x)), int(max(y))]


def height(row):
    _,t,_,b = box(row)
    return b-t


def mid(row):
    _,t,_,b = box(row)
    return (t+b)/2


def classify(w, rows):
    useful = [row for row in rows if not re.search(r"\b(front|back)\s*$",row[1],re.I)]
    left = [r for r in useful if box(r)[2] <= w*.485]
    right = [r for r in useful if box(r)[0] >= w*.515]
    crossings = len(useful)-len(left)-len(right)
    cues = ("directions","ingredients","caution","precaution","mrp","batch","mfg","manufacturedby","customercare")
    hits = [s for s in cues if any(compact(row[1]).startswith(s) for row in right)]
    ratio = max([height(r) for r in left] or [0])/max(1, median([height(r) for r in right] or [1]))
    divided = min(len(left),len(right)) >= 4 and crossings == 0
    proof = divided and len(hits)>=2 and ratio>=1.5
    kind = "Two-panel proof" if proof else "Uncertain layout" if divided or len(useful)<3 else "Single view"
    return kind, dict(left=len(left),right=len(right),crossings=crossings,cues=hits,ratio=round(ratio,2))
