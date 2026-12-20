"""Build the offline test set. Reference answers enter only after OCR."""
from collections import Counter
import csv
import hashlib
import json
import argparse
from .engines import OUT, ROOT, sources
from .pipeline import analyze, compact

def run(folder=None, fresh=False):
    (OUT/"images").mkdir(exist_ok=True, parents=True)
    results=[]
    for group,path in sources(folder):
        data=path.read_bytes()
        image,item=analyze(data,cache=not fresh)
        key=hashlib.sha256(data).hexdigest()
        image.save(OUT/"images"/(key+".png"))
        item.update(id=key,file=path.name,group=group)
        results.append(item)
        print(path.name,item["kind"],item["code"],item["reasons"],flush=True)
    score(results)


def score(results):
    previous=ROOT/"output"
    with (previous/"check_results.csv").open(encoding="utf-8-sig") as f:
        ref=list(csv.DictReader(f))
    with (previous/"unseen-ocr/tesseract/comparison.csv").open(encoding="utf-8-sig") as f:
        samples=list(csv.DictReader(f))
    original=dict(zip(("A%02d"%i for i in range(1,13)), "P1 P2 P3 P7 P8 P4 P3 P6 P2 P5 P1 P8".split()))
    generated={"P3":[],"P7":["MISSING_BATCH_NUMBER","NET_QUANTITY_MISMATCH"],"P8":["MRP_MISMATCH"]}
    counts=Counter()
    summary=[]
    for item in results:
        group=item["group"]
        file=item["file"]
        proof=group!="Photo"
        counts["layouts"]+=int((item["kind"]=="Two-panel proof")==proof)
        if proof:
            code=original[file[:3]] if group=="Original" else file[:2]
            expected=[r["error_type"] for r in ref if r["artwork"]==file[:3] and r["error_type"]!="NONE" and "_v2_" not in file] if group=="Original" else generated[code]
            actual=[x["error_type"] for x in (item["report"] or {}).get("findings",[])]
            ok=Counter(expected)==Counter(actual) and code==item["code"]
            counts[group]+=ok
            counts["extra"]+=sum((Counter(actual)-Counter(expected)).values())
            counts["missed"]+=sum((Counter(expected)-Counter(actual)).values())
            item["checks"]=[["Product "+code,code==item["code"]],["Expected issues · "+(", ".join(expected) or "none"),Counter(expected)==Counter(actual)]]
            item["label"]=file.split("_")[0]+(" v2" if "_v2_" in file else "") if group=="Original" else code
        else:
            refs=[sample for sample in samples if sample["File"]==file]
            item["label"]=refs[0]["Panel"] if refs else file
            item["checks"]=[[s["Visible text"],compact(s["Visible text"]) in compact(item["text"])] for s in refs]
            counts["photo_samples"]+=len(refs)
            counts["photo_hits"]+=sum(ok for _,ok in item["checks"])
        counts["images"]+=1
        counts["review"]+=int(bool(item["reasons"]))
        counts["field_retries"]+=sum(f["status"] not in ("Agreed","Not visible","Not detected") for f in item["fields"])
        counts["line_retries"]+=len(item["retries"])
        summary.extend([[group,file,item["kind"],item["code"] or "Unmatched",desc,"Found" if ok else "Miss"] for desc,ok in item["checks"]])
    with (OUT/"results.csv").open("w",encoding="utf-8-sig",newline="") as f:
        csv.writer(f).writerows([["Set","File","Layout","Master","Check","Result"],*summary])
    (OUT/"results.json").write_text(json.dumps(dict(stats=counts,items=results),ensure_ascii=False),encoding="utf8")
    from .server import render
    (OUT/"index.html").write_text(render(), encoding="utf8")
    print(counts)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--photos")
    parser.add_argument("--fresh",action="store_true")
    opts=parser.parse_args()
    run(opts.photos,opts.fresh)
