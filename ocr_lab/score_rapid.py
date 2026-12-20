"""Post-run scoring only. No reference text enters the recognizers."""
from collections import Counter
import csv
from html import escape
import hashlib
import json
from .rapid_trials import ROOT, OUT, DEVELOPMENT, photo_cases, compact

METHODS={"base":"RapidOCR v3", "v3":"v3 + preprocessing", "tuned":"Tuned RapidOCR", "hybrid":"Hybrid lab","recovery":"RapidOCR + retry*"}
CONFIGS=("tight","ink","inksharp","graysharp","inkbinary","en5-graysharp","en5-tight",
         "en4-graysharp","rec6-graysharp","rec6-tight","d6_en5-graysharp","d6_rec6-graysharp")


def table(header,rows):
    return '<div class="scroll"><table><thead><tr>'+''.join('<th>'+escape(x)+'</th>' for x in header)+'</tr></thead><tbody>'+''.join(
         '<tr>'+''.join('<td>'+str(x)+'</td>' for x in row)+'</tr>' for row in rows)+'</tbody></table></div>'


def save(name,rows):
    with (OUT/name).open('w',encoding="utf-8-sig",newline="") as f:
        csv.writer(f).writerows(rows)


def issues(r):
    return Counter(x["error_type"] for x in (r["report"] or {}).get("findings",[]))


def score():
    study=json.loads((OUT/"runs.json").read_text(encoding="utf8"))
    assert study["source_sha256"]==hashlib.sha256((ROOT/"ocr_lab/rapid_trials.py").read_bytes()).hexdigest()
    assert tuple(study["development"])==DEVELOPMENT
    cases=study["cases"]
    replay=json.loads((OUT/"recovery.json").read_text(encoding="utf8"))
    assert len(replay)==len(cases)
    for c in cases:
        event=replay[c["id"]]
        c["recovery"]=event["result"]
        c["retry_status"]=event["status"]
        if event["status"]!="accepted":
            assert c["recovery"]["text"]==c["tuned"]["text"]
    prev=json.loads((OUT.parent/"results.json").read_text(encoding="utf8"))["items"]
    refs={item["file"]:item for item in prev}
    assert len(cases)==len(refs)==32 and {c["file"] for c in cases}==refs.keys()
    with (ROOT/"output/check_results.csv").open(encoding="utf-8-sig") as f:
        expected=list(csv.DictReader(f))
    originals=dict(zip(("A%02d"%i for i in range(1,13)), "P1 P2 P3 P7 P8 P4 P3 P6 P2 P5 P1 P8".split()))
    generated={"P3":[],"P7":["MISSING_BATCH_NUMBER","NET_QUANTITY_MISMATCH"],"P8":["MRP_MISMATCH"]}
    photos={f:(i,q) for i,f,q in photo_cases()}
    assert len(photos)==16 and all(len(q)==5 for i,q in photos.values())
    tune=[]
    for cfg in CONFIGS:
        raw=json.loads((OUT/(cfg+".json")).read_text(encoding="utf8"))
        assert set(raw)=={f for f,(i,_) in photos.items() if i in DEVELOPMENT}
        hits=0
        for f,entry in raw.items():
            assert entry["sha256"]==refs[f]["id"]
            text=compact(" ".join(r[1] for r in entry["rows"]))
            hits+=sum(compact(q) in text for q in photos[f][1])
        tune.append([cfg,hits])
    save("tuning.csv",[["Configuration","Matches of 40"]]+tune)
    counts={k:Counter() for k in METHODS}
    perfile=[["File","Set","Subset","Recognition route","Checks"]+list(METHODS.values())]
    details=[["File","Subset","Expected"]+list(METHODS.values())]
    for c in cases:
        file=c["file"]
        assert refs[file]["id"]==c["id"] and (OUT.parent/"images"/(c["id"]+".png")).is_file()
        c["label"]=refs[file]["label"]
        photo=c["group"]=="Photo"
        c["part"]=c["group"]
        if photo:
            i,qs=photos[file]
            c["part"]="Tuning" if i in DEVELOPMENT else "Held out"
            c["queries"]=qs
        else:
            code=originals[file[:3]] if c["group"]=="Original" else file[:2]
            want=Counter(generated[code] if c["group"]=="Generated" else
                         [r["error_type"] for r in expected if r["artwork"]==file[:3] and r["error_type"]!="NONE" and "_v2_" not in file])
            c["queries"]=[code+" · "+(", ".join(want.elements()) or "no issues")]
        for k in METHODS:
            result=c[k]
            metric=counts[k]
            metric["layouts"]+=result["kind"]==("Single view" if photo else "Two-panel proof")
            if photo:
                text=compact(result["text"])
                found=[compact(q) in text for q in qs]
                metric[c["part"]]+=sum(found)
                metric["photos"]+=sum(found)
                metric["perfect"]+=all(found)
                metric["assigned"]+=bool(result["code"])
            else:
                got=issues(result)
                found=[got==want and result["code"]==code]
                metric[c["group"]]+=int(found[0])
                metric["correct"]+=sum((got & want).values())
                metric["extra"]+=sum((got-want).values())
                metric["missed"]+=sum((want-got).values())
            result["hits"]=found
        perfile.append([file,c["group"],c["part"],c["method"]+" / retry "+c["retry_status"],len(c["queries"]),*[sum(c[k]["hits"]) for k in METHODS]])
        for i,q in enumerate(c["queries"]):
            details.append([file,c["part"],q,*["Match" if c[k]["hits"][i] else "Miss" for k in METHODS]])
    save("by-image.csv",perfile)
    save("by-check.csv",details)
    diffs={}
    for c in cases:
        if c["group"]!="Photo": continue
        for j,q in enumerate(c["queries"]):
            ident=(c["label"],q)
            diffs[ident]=[c[k]["hits"][j] for k in ("tuned","hybrid")]
    print(counts)
    print("Missed by at least one",[(key,v) for key,v in diffs.items() if not all(v)])
    print("Tuning",tune)
    print("Diagnostic timings",{k:round(sum(c["seconds"][k] for c in cases),2) for k in cases[0]["seconds"]})
    print("Retries",[(c["label"],c["retries"]) for c in cases if c["retries"]])
    return cases,counts,tune


def render(cases,counts,tune):
    scores=[("Proof vs single view","layouts",32),("Original proofs","Original",13),
            ("Generated proofs","Generated",3),("Reference issues found","correct",19),
            ("Extra rule flags","extra",None),("Tuning photos","Tuning",40),
            ("Held-out photos","Held out",40),("All photo checks","photos",80),
            ("Photos with all five matches","perfect",16)]
    def metric(k,key,n):
        return str(counts[k][key])+("/"+str(n) if n else "")
    def outcome(match):
        return '<span class="ok">Match</span>' if match else '<strong>Miss</strong>'
    def compare(c):
        return [[escape(q)]+[outcome(c[k]["hits"][j]) for k in METHODS] for j,q in enumerate(c["queries"])]
    header=["Check",*METHODS.values()]
    top=table(header,[[label]+[metric(k,key,n) for k in METHODS] for label,key,n in scores])
    diffs=[]
    links=[]
    sections=[]
    for index,c in enumerate(cases,1):
        label=escape(c["label"])
        file=escape(c["file"])
        checks=compare(c)
        for j,row in enumerate(checks):
            if not c["tuned"]["hits"][j] or not c["hybrid"]["hits"][j]:
                diffs.append([f'<a href="#i{index}">{label}</a>',*row])
        links.append([f'<a href="#i{index}">{label}</a>',c["part"],c["method"]]+[f'{sum(c[k]["hits"])}/{len(checks)}' for k in METHODS])
        path="../images/"+c["id"]+".png"
        item=f'<section id="i{index}"><a class="up" href="#top">Back to results</a><h2>{label}</h2><small>{file} · {c["part"]} · {c["method"]}</small>'
        item+=table(header,checks)
        item+=f'<a href="{path}"><img loading="lazy" src="{path}" alt="{label}"></a>'
        for k in ("tuned","hybrid","recovery","base","v3"):
            r=c[k]
            item+='<details><summary>'+METHODS[k]+' · '+escape(r["kind"])+'</summary>'
            if r["report"]:
                item+='<p>'+escape(r["code"]+' · '+(', '.join(issues(r).elements()) or 'no findings'))+'</p>'
            item+='<pre>'+escape(r["text"])+'</pre></details>'
        sections.append(item+'</section>')
    body="""<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Pilgrim | RapidOCR benchmark</title><style>
body{margin:auto;max-width:1120px;padding:30px 4%;color:#18324a;background:#edf2f5;font:16px/1.5 "Segoe UI",sans-serif}header{background:#142f44;color:white;padding:28px;border-radius:12px}header a{color:#98efdb}h1{font-size:clamp(26px,4vw,39px);line-height:1.2}h1,h2,p{margin:0 0 12px}p{max-width:85ch}section{margin:18px 0;border-radius:10px;background:white;padding:22px}a,.ok{color:#00665e}strong{color:#9c3b11}small{overflow-wrap:anywhere}.scroll{overflow:auto}table{border-collapse:collapse;width:100%;font-size:14px;margin:8px 0 18px}td,th{border-bottom:1px solid #d6e1e6;padding:9px;text-align:left}th{background:#e6f3f0}td:first-child{font-weight:600}summary{cursor:pointer;font-weight:600;padding:11px 0;color:#00665e}details{border-top:1px solid #d6e1e6}pre{font:15px/1.55 "Segoe UI",sans-serif;white-space:pre-wrap;overflow-wrap:anywhere}.up{float:right}img{display:block;width:100%;max-height:420px;object-fit:contain;margin:12px auto}
</style><header id=top><h1>RapidOCR and hybrid OCR on 32 images</h1>"""
    body+=f'<p>Tuned RapidOCR matched {counts["tuned"]["photos"]} of 80 photo samples. The hybrid lab matched {counts["hybrid"]["photos"]}. Each comparison uses the selected transcript, including any accepted crop retries.</p>'
    body+='<a href="by-image.csv">Image scores</a> · <a href="by-check.csv">Individual checks</a> · <a href="#cases">Inspect transcripts</a></header>'
    body+='<section><h2>Results</h2>'+top+"""<p>RapidOCR keeps the original v3 reading for two-panel proofs. The preprocessing column retests single views with v3 using stronger contrast, sharpening and narrower detection boxes. The tuned column also uses an English v5 recognizer or a v6 recognizer for dense panels. Weak numbers get two wider crops. Hybrid uses RapidOCR and Tesseract.</p><p>Proofs are scored by product code and exact issue types and counts against the project reference. For photos, each check searches for a visible string after ignoring spaces and case. Symbols and punctuation matter. This measures sample coverage, not complete OCR accuracy.</p><p>The eight held-out photos were excluded from this tuning round but appeared in earlier lab work. The other eight photos guided model selection. Neither group provides an independent estimate of production accuracy.</p></section>"""
    note="""<p><strong>* Exploratory retry.</strong> After seeing the curved jar failure, I added a check for unusually wide, low-confidence text boxes containing few characters. The retry widened the image horizontally and compared overlapping reads from two RapidOCR detectors. It triggered on one image. It recovered all five sampled strings there, but still misread words such as “itching”. The retry has no independent test set.</p>"""
    body=body.replace(top,top+note)
    body+='<section><h2>Misses by either finalist</h2>'+table(["Image",*header],diffs)+'</section>'
    body+='<section><h2>Development runs</h2><p>All configurations below used only the eight tuning photos. Each score is out of 40 and excludes the final numeric crop retry.</p>'+table(["Configuration","Matches"],tune)+'</section>'
    body+='<section id="cases"><h2>Inspect the 32 images</h2><p>Click an image name for its source, exact checks and transcripts. A proof counts as one pass or fail.</p>'+table(["Image","Set","Tuned route",*METHODS.values()],links)+'</section>'
    (OUT/"comparison.html").write_text(body+"".join(sections)+"</html>",encoding="utf8")
    (OUT/"summary.json").write_text(json.dumps(counts,indent=2),encoding="utf8")


if __name__=="__main__":
    render(*score())
