"""Routing never sees a file name, test label, expected result or ground truth."""
import re
from statistics import median
from decimal import Decimal
from difflib import SequenceMatcher
from checker import PRODUCTS, layout, title_for, inspect_pack
from .engines import LOCK, decode_image, read_pair, retry, cache_key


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


def route(image,raw):
    a,b = raw["RapidOCR"],raw["Tesseract"]
    kind,signals = classify(image.width, a)
    # Proofs retain native boxes for the dark-ink height checks.
    if kind == "Two-panel proof":
        sections = [(side, "RapidOCR", [r for r in a if (box(r)[0]<image.width/2)==(side=="Front")])
                    for side in ("Front","Back")]
        return kind, signals, sections
    dense = ("ingredients","directions","precaution")
    heads = [r for r in a+b if any(h in compact(r[1]) for h in dense)]
    if not heads or not b:
        engine = "RapidOCR" if a else "Tesseract"
        # A contact crop can also have small print. Require good coverage
        # and strong agreement before replacing the entire transcription.
        if a and b and any("manufacturedby" in compact(r[1]) for r in a):
            texts=[compact(" ".join(r[1] for r in block)) for block in (a,b)]
            if median(r[2] for r in b)>=.91 and SequenceMatcher(None,*texts,autojunk=False).ratio()>.90:
                engine="Tesseract"
        return kind, signals, [("Visible text",engine,raw[engine])]
    # Combine OCR regions in original coordinates. Include any wrapped body text
    # below the first heading until the first pricing / contact block.
    y0 = min(box(r)[1] for r in heads)
    stops = ("netqty","mrp","batchno","marketedin","manufacturedby","mfg.","customercare")
    y1 = min([box(r)[1] for r in a+b if box(r)[1]>y0 and compact(r[1]).startswith(stops)] or [image.height])
    body = [r for r in b if y0<=mid(r)<y1]
    primary = [(label,"RapidOCR",rows) for label,rows in
               [("Top",[r for r in a if mid(r)<y0]),("Details",[r for r in a if mid(r)>=y1])] if rows]
    if not body or not any(any(h in compact(r[1]) for h in dense) for r in body):
        return kind,signals,[("Visible text","RapidOCR",a)]
    # Prefer a clear sparse-text heading above dense copy when the two
    # transcriptions align. Keep its original box for human inspection.
    for _,_,rows in primary:
        for i,r in enumerate(rows):
            if mid(r)>=y0 or r[2]>=.90:
                continue
            for t in b:
                if t[2]<.90 or abs(mid(r)-mid(t))>height(r)/2:
                    continue
                if SequenceMatcher(None,compact(r[1]),compact(t[1])).ratio()>=.90:
                    rows[i]=t
                    break
    parts = [(l,"RapidOCR + Tesseract" if any(r in b for r in c) else e,c) for l,e,c in primary]
    parts.append(("Dense text","Tesseract",body))
    return kind,signals, sorted(parts,key=lambda p:min(mid(r) for r in p[2]))


def match_product(image,rows):
    # Never pass None to inspect_pack for an unrecognised pack. It would guess.
    front = [line for line in layout(image,rows) if line["panel"]=="Front"]
    ranked = sorted([(title_for(front,p)[0],k) for k,p in PRODUCTS.items()],reverse=True)
    score,code = ranked[0]
    if score>=.94 and score-ranked[1][0]>=.08:
        return code
    return None


# Don't infer dates or prices from unrelated digits, or map 0 and O in IDs.
FIELDS = {
    "Net quantity": r"(?<![\d.])(\d+(?:\.\d+)?\s*(?:ml|kg|g|l))(?![a-z])",
    "MRP": r"(?:mrp\s*[:.-]?\s*(?:rs\.?|₹)|₹)\s*(\d+(?:\.\d{1,2})?)(?![\d.])",
    "Batch": r"batch\s*no[.:\s-]*([a-z0-9][a-z0-9/-]{2,})",
    "Manufactured": r"(?:mfg\.?|manufacturing)\s*date[:\s]*((?:0?[1-9]|1[0-2])[/.-](?:19|20)\d\d)\b",
    "Expiry": r"(?:use\s*before|expiry(?:\s*date)?)[:\s]*((?:0?[1-9]|1[0-2])[/.-](?:19|20)\d\d)\b",
    "Licence": r"(?:mfg|mig|mtg)\.?\s*lic(?:en[cs]e)?\.?\s*no[.:\s]*([a-z0-9][a-z0-9/-]{3,})",
    "Email": r"([a-z0-9._+-]+\s*@\s*[a-z0-9.-]+\.[a-z]{2,})(?![a-z])",
    "SPF": r"spf\s*(\d{1,3}\+?)",
}
HINTS = {"Net quantity":r"netqty", "MRP":r"^m(?:r|p)p|^₹", "Batch":r"batchno",
         "Manufactured":r"m(?:fg|tg|ig)\.?date","Expiry":r"usebefore|expiry",
         "Licence":r"lic\.?no","Email":r"email|customercare","SPF":r"^spf"}


def extract(rows):
    values = {k:{} for k in FIELDS}
    for i,row in enumerate(rows):
        for key,pattern in FIELDS.items():
            text = row[1]
            if key=="SPF" and compact(text)=="spf" and i+1<len(rows):
                other = rows[i+1]
                if abs(box(row)[0]-box(other)[0])<max(height(other),height(row))*2 and abs(mid(row)-mid(other))<height(other)*3:
                    text += other[1]
            for m in re.finditer(pattern,text,re.I):
                if key=="Net quantity" and re.match(r"[\s.,]*oz",text[m.end():],re.I):
                    continue
                val = re.sub(r"\s+","",m[1])
                if key=="MRP":
                    val = format(Decimal(val),".2f")
                elif key=="Net quantity":
                    val = re.sub(r"([a-z])",r" \1",val.lower(),count=1)
                elif key=="Email":
                    val = val.lower()
                elif key!="SPF":
                    val = val.upper()
                if val not in values[key] or row[2]>values[key][val][2]:
                    values[key][val] = row
    return values


def pad(image,row):
    x,y,r,b=box(row)
    p=max(4,round((b-y)*.3))
    return [max(0,x-2*p),max(0,y-p),min(image.width,r+2*p),min(image.height,b+p)]


def verify(image,raw,proof,enhance=retry):
    left,right = (extract(raw[k]) for k in ("RapidOCR","Tesseract"))
    crimp=any(re.search(r"seeon.{0,32}crimp",compact(" ".join(r[1] for r in rows))) for rows in raw.values())
    fields=[]
    for key in FIELDS:
        a,b=left[key],right[key]
        hint=next((r for r in raw["RapidOCR"]+raw["Tesseract"] if re.search(HINTS[key],compact(r[1]))),None)
        row=next(iter(a.values()),None) or next(iter(b.values()),None) or hint
        candidates=set(a)|set(b)
        status="Not visible" if not proof else "Not detected"
        after=[]
        if row:
            status="Unreadable"
            if len(candidates)>1:
                status="Conflict"
            elif candidates:
                status="Single reading"
                if a and b:
                    status="Agreed" if min(next(iter(a.values()))[2],next(iter(b.values()))[2])>=.75 else "Low confidence"
            if status!="Agreed":
                after=enhance(image,pad(image,row),7)
                more=extract(after)[key]
                if set(more)-candidates and candidates:
                    status="Conflict"
                elif not candidates and more:
                    status="Retry only"
                elif len(candidates)==1 and a and more and max(r[2] for r in more.values())>=.85 and next(iter(a.values()))[2]>=.85 and not b:
                    status="Confirmed on retry"
        if crimp and key in ("Batch","MRP","Manufactured") and not candidates:
            status="See crimp"
        if key=="Expiry" and not candidates and any(re.search(r"usebefore\d+months",compact(r[1])) for r in raw["RapidOCR"]):
            status="Relative shelf life"
        fields.append(dict(name=key,status=status,rapid=list(a),tess=list(b),box=box(row) if row else None,
                           retry=list(extract(after)[key]),retry_text=" ".join(r[1] for r in after),
                           evidence=[[k,r[1],round(r[2],3),box(r)] for k,d in zip(raw,(a,b)) for r in d.values()]))
    return fields


def analyze(data, cache=False):
    image=decode_image(data)
    with LOCK:
        raw=read_pair(image,cache_key(data) if cache else None)
        kind,signals,parts=route(image,raw)
        proof=kind=="Two-panel proof"
        rows=[r for _,_,chunk in parts for r in chunk]
        code=match_product(image,rows) if proof else None
        report=inspect_pack(image,rows,code) if code else None
        fields=verify(image,raw,proof)
        # Retry weak lines locally. Keep alternatives separate for human comparison.
        retries=[]
        for label,engine,chunk in parts:
            cutoff=.8 if engine=="RapidOCR" else .70
            weak=[r for r in chunk if r[2]<cutoff and len(r[1].strip())>=3]
            for r in sorted(weak,key=lambda x:x[2])[:3]:
                alt=retry(image,pad(image,r),7)
                retries.append(dict(source=r[1],box=box(r),score=r[2],engine=engine,
                                    text=" ".join(t[1] for t in alt)))
        if not rows:
            fallback=retry(image,[0,0,*image.size],11)
            if fallback:
                parts=[("Enhanced view","Tesseract retry",fallback)]
                rows=fallback
                retries.append(dict(source="No initial text",box=[0,0,*image.size],score=0,
                                    engine="Both engines",text=" ".join(t[1] for t in fallback)))
                fields=verify(image,{"RapidOCR":[],"Tesseract":fallback},False)
    reasons=[]
    if not rows: reasons.append("No readable text. Request a clearer image.")
    if kind=="Uncertain layout": reasons.append("Confirm the layout before applying pack rules.")
    if not code: reasons.append("No confirmed master match. Review only the visible text.")
    for f in fields:
        if f["status"] in ("Conflict","Low confidence","Unreadable","Single reading","Retry only","Relative shelf life"):
            reasons.append(f["name"]+" · "+f["status"].lower())
    if any(f["status"]=="See crimp" for f in fields):
        reasons.append("The label refers to the crimp. Request a photo of the stamped values.")
    if any(compact(r["source"])!=compact(r["text"]) for r in retries):
        reasons.append("Compare the enhanced readings with the original.")
    if report and report["findings"]: reasons.append("Check the flagged pack rules.")
    return image,dict(size=list(image.size),kind=kind,signals=signals,code=code,
                      product=PRODUCTS[code]["product_name"] if code else None,
                      fields=fields,retries=retries,reasons=reasons,
                      regions=[dict(label=l,engine=e,rows=c) for l,e,c in parts],
                      text="\n".join(r[1] for r in rows),raw=raw,report=report)
