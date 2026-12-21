"""Rules for flat front/back proofs. All locations use original image pixels."""
import csv
import io
import re
from decimal import Decimal
from difflib import SequenceMatcher
from statistics import median

import pillow_jxl  # noqa: F401 - registers the JPEG XL decoder with Pillow.
from PIL import Image, ImageOps, UnidentifiedImageError

from pricing import MASTER, check_price

with MASTER.open(encoding="utf-8-sig", newline="") as source:
    PRODUCTS = {p["product_code"]: p for p in csv.DictReader(source)}

QTY = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(ml|kg|g|l)\b", re.I)
MEDICAL = re.compile(r"\b(cures?|treat|treatment|heal|prevent|disease|medicine|clinically\s*proven)\b", re.I)
ABSOLUTE = re.compile(r"100\s*%|guaranteed|\bpermanent(?:ly)?\b|instant\s*results|\bmiracle\b", re.I)


def norm(text):
    return re.sub(r"[^a-z0-9%+]", "", text.lower().replace("1o%", "10%"))


def similarity(a, b):
    return SequenceMatcher(None, norm(a), norm(b)).ratio()


def decode(data):
    try:
        image = Image.open(io.BytesIO(data), formats=("PNG", "JPEG", "AVIF", "JXL", "WEBP"))
        if image.width * image.height > 12_000_000 or min(image.size) < 120:
            raise ValueError("Use an image between 120 pixels per side and 12 megapixels.")
        image.load()
        return ImageOps.exif_transpose(image).convert("RGB")
    except (UnidentifiedImageError, OSError, RuntimeError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("Choose a readable PNG, JPEG, WebP, AVIF or JPEG XL.") from exc


def ink_height(gray, box):
    """Estimate the tallest continuous run of dark rows inside an OCR line."""
    crop = gray.crop(tuple(box))
    best = run = 0
    for y in range(crop.height):
        dark = crop.crop((0, y, crop.width, y + 1)).getextrema()[0] < 150
        run = run + 1 if dark else 0
        best = max(best, run)
    return best


def layout(image, rows):
    gray = image.convert("L")
    lines = []
    for polygon, text, score in rows:
        xs, ys = zip(*polygon)
        box = [max(0, int(min(xs))), max(0, int(min(ys))),
               min(image.width, int(max(xs))), min(image.height, int(max(ys)))]
        lines.append(dict(text=text.strip(), box=box, height=ink_height(gray, box),
                          confidence=round(float(score), 3),
                          panel="Front" if box[0] < image.width / 2 else "Back"))
    return sorted(lines, key=lambda line: line["box"][1])


def title_for(front, product):
    candidates = []
    for i in range(len(front)):
        for count in range(1, 4):
            group = front[i:i+count]
            title = " ".join(line["text"] for line in group).replace("1o%", "10%")
            candidates.append((similarity(title, product["product_name"]), title, group))
    return max(candidates, key=lambda x: x[0], default=(0, "", []))


def inspect_pack(image, rows, code=None, semantic=None, products=PRODUCTS):
    lines = layout(image, rows)
    if code is None:
        front = [line for line in lines if line["panel"] == "Front"]
        code = max(products, key=lambda key: title_for(front, products[key])[0])
    findings = proof_findings(lines, products[code], semantic)
    return dict(code=code, findings=findings, size=list(image.size))


def proof_findings(lines, product, semantic=None):
    """Apply standard checks to the measured proof lines."""
    front = [line for line in lines if line["panel"] == "Front"]
    back = [line for line in lines if line["panel"] == "Back"]
    findings = []

    def flag(kind, rule, detail, line=None, area="Both panels"):
        findings.append(dict(error_type=kind, rule=rule, detail=detail,
                             location=line["panel"] if line else area,
                             box=line["box"] if line else None))

    score, title, group = title_for(front, product)
    if score < 1:
        expected = product["product_name"]
        if score >= .8:
            flag("PRODUCT_NAME_SPELLING", "1.1, 2.2", f"Read “{title}”. Expected “{expected}”.", group[0])
        else:
            flag("PRODUCT_NAME_MISMATCH", "1.1", f"Could not confirm “{expected}” on the front.", area="Front")

    ingredients = ingredient_lines(back, flag)
    check_ingredients(ingredients, product["ingredients_in_order"].split("; "), flag)
    reference = median(line["height"] for line in ingredients) if ingredients else 0
    check_pack_values(lines, product, reference, flag)
    check_declarations(lines, flag)
    check_claims(lines, group, product, semantic, flag)
    return findings


def ingredient_lines(back, flag):
    headings = {}
    for label in ("DIRECTIONS", "INGREDIENTS", "CAUTION"):
        hit = next((line for line in back if similarity(line["text"], label) >= .82), None)
        if hit:
            headings[label] = hit
            if norm(hit["text"]) != label.lower():
                flag("HEADING_SPELLING", "2.2", f"Change “{hit['text']}” to “{label}”.", hit)
        elif label != "INGREDIENTS":
            flag("MISSING_" + label, "1.12", f"Could not locate {label.lower()}.", area="Back")

    ingredients = []
    if "INGREDIENTS" in headings:
        for line in back[back.index(headings["INGREDIENTS"]) + 1:]:
            if line in headings.values() or re.match(r"Net|MRP|Batch|Mfg", line["text"], re.I):
                break
            ingredients.append(line)
    return ingredients


def check_ingredients(ingredients, expected, flag):
    observed = [x.strip(" .") for x in re.split("[,;]", " ".join(line["text"] for line in ingredients)) if x.strip(" .")]
    if not observed:
        flag("MISSING_INGREDIENT_LIST", "1.11", "Could not locate the ingredient list.", area="Back")
        return
    anchor = ingredients[0]
    expected_keys = list(map(norm, expected))
    observed_keys = list(map(norm, observed))
    if sorted(expected_keys) == sorted(observed_keys) and expected_keys != observed_keys:
        flag("INGREDIENT_ORDER", "1.11", "Restore the ingredient order from the product master.", anchor)
        return
    diff = SequenceMatcher(None, expected_keys, observed_keys)
    for action, i, j, k, end in diff.get_opcodes():
        if action == "equal":
            continue
        if action == "replace" and j-i == end-k == 1 and similarity(expected[i], observed[k]) >= .78:
            hit = next((line for line in ingredients if norm(observed[k]) in norm(line["text"])), anchor)
            flag("INGREDIENT_SPELLING", "1.11, 2.2", f"Change “{observed[k]}” to “{expected[i]}”.", hit)
            continue
        for offset in range(i, j):
            flag("MISSING_INGREDIENT", "1.11", f"Add {expected[offset]} at position {offset+1}.", anchor)
        for extra in observed[k:end]:
            flag("UNEXPECTED_INGREDIENT", "1.11", f"Verify {extra} against the master.", anchor)


def check_pack_values(lines, product, reference, flag):
    """Check quantity, price, tax wording and legibility against the ingredient text."""
    def undersized(line, field, name, advice=""):
        # One pixel tolerance for antialiasing and differing letter shapes.
        if line["height"] + 1 < reference:
            flag(field + "_TOO_SMALL", "2.1",
                 f"{name} is about {line['height']} px high against {reference:g} px for ingredients. Enlarge and verify.{advice}", line)
            return True
        return False

    quantities = {}
    for line in lines:
        match = QTY.search(line["text"])
        if match:
            value = f"{match[1]} {match[2].lower()}"
            quantities.setdefault(value, []).append(line)
            undersized(line, "NET_QUANTITY", "Net quantity")
    target = product["net_quantity"]
    if not quantities:
        flag("MISSING_NET_QUANTITY", "1.2", f"Net quantity was not found. Add {target}.")
    for value, group_qty in quantities.items():
        if value != target:
            where = " on both panels" if len({line["panel"] for line in group_qty}) > 1 else ""
            flag("NET_QUANTITY_MISMATCH", "1.2", f"Replace {value}{where} with {target}.", group_qty[0])

    price = check_price([line["text"] for line in lines], Decimal(product["mrp_inr"]))
    mrp = lines[price.line] if price.line is not None else next(
        (line for line in lines if "mrp" in norm(line["text"])), None)
    if not mrp:
        # Small print can lose the R in MRP. Never trust the amount in this case.
        mrp = next((line for line in lines if line["panel"] == "Back" and line["height"] < reference * .7 and
                    re.match(r"m\w?p\D{0,6}\d", line["text"], re.I)), None)
    if mrp:
        tiny = undersized(mrp, "MRP", "MRP", f" Confirm price manually against Rs {price.expected}.")
        nearby = [line for line in lines if line["panel"] == mrp["panel"] and
                  abs(line["box"][1] - mrp["box"][1]) < 2 * max(mrp["height"], 10)]
        tax = any(re.search(r"ncl[ui]s[li]veof[a-z]{0,3}t?axes", norm(line["text"])) for line in nearby)
        if not tax:
            flag("MISSING_TAX_STATEMENT", "1.4", "Add “Inclusive of all taxes” beside the MRP.", mrp)
        if price.status == "MRP_MISMATCH" and not tiny:
            flag(price.status, "1.3", f"Printed Rs {price.observed}. Expected Rs {price.expected}.", mrp)
        elif not tiny and price.status == "MRP_NEEDS_REVIEW":
            flag("MRP_NEEDS_REVIEW", "1.3", f"Check price and format against MRP Rs {price.expected}.", mrp)
    else:
        flag("MISSING_MRP", "1.3", f"No readable MRP. Expected Rs {price.expected}.")


def check_declarations(lines, flag):
    flat = "\n".join(line["text"] for line in lines)
    date = r"\s*:?\s*(?:0?[1-9]|1[0-2])[/.-](?:19|20)\d{2}\b"
    required = [
        ("BATCH_NUMBER", "1.5", r"batch\s*no\.?\s*:?\s*[a-z0-9]+", "Batch No. and its value"),
        ("MANUFACTURING_DATE", "1.6", r"(?:mfg\.?|manufacturing)\s*date" + date, "manufacturing month and year"),
        ("EXPIRY", "1.7", r"(?:use\s*before|expiry(?:\s*date)?)" + date, "expiry month and year"),
        ("MANUFACTURER", "1.8", r"(?:manufactured\s*by|manufacturer|mfg\.?\s*by)[: ]+.{10,}\b\d{6}\b", "manufacturer name, full address and PIN"),
        ("LICENCE", "1.9", r"mfg\.?\s*li+c(?:en[cs]e)?\.?\s*no\.?\s*:?\s*\w{2,}", "manufacturing licence number"),
        ("CUSTOMER_CARE", "1.10", r"customer\s*care.*(?:@\s*[\w.-]+\.\w+|\d[\d -]{8,}\d)", "customer care email or phone"),
    ]
    for field, rule, pattern, name in required:
        if not re.search(pattern, flat, re.I):
            flag("MISSING_" + field, rule, f"Could not confirm {name}.", area="Back")


def check_claims(lines, title_lines, product, semantic, flag):
    allowed = product["approved_claims"].split("; ")
    known = {norm(c) for c in allowed}
    pending = []
    for line in lines:
        text = re.sub(r"^[^\w₹]+", "", line["text"])
        text = re.sub(r"(in)(\d+)(weeks?)\b", r"\1 \2 \3", text, flags=re.I)
        text = re.sub(r"%(?=[a-zA-Z])", "% ", text)
        text = re.sub(r"^(cures?|treat|prevent|heal)(?=hair|skin|acne)", r"\1 ", text, flags=re.I)
        text = re.sub(r"\bhairfall\b", "hair fall", text, flags=re.I)
        text = re.sub(r"guaranteedresults", "guaranteed results", text, flags=re.I)
        if ABSOLUTE.search(text):
            flag("GUARANTEE_CLAIM", "3.1, 3.3", f"Remove absolute claim “{text}”.", line)
        elif MEDICAL.search(text) and norm(text) not in known:
            flag("THERAPEUTIC_CLAIM", "3.1, 3.2", f"Remove therapeutic claim “{text}”.", line)
        elif (line["panel"] == "Front" and title_lines and line["box"][1] > title_lines[-1]["box"][1]
              and not QTY.search(text) and norm(text) not in known
              and norm(text) != norm(product["variant"]) and len(text) > 3):
            pending.append((text, line))

    candidates = list(dict.fromkeys(text for text, _ in pending))[:3]
    results = semantic(candidates, allowed) if semantic and candidates and any(allowed) else {}
    for text, line in pending:
        verdict = results.get(text, "REVIEW")
        if verdict != "EQUIVALENT":
            kind = "UNAPPROVED_CLAIM" if verdict == "DIFFERENT" else "CLAIM_NEEDS_REVIEW"
            flag(kind, "3.1", f"Check “{text}” against approved claims.", line)


def report_csv(reports):
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(["artwork", "error_type", "detail"])
    for name, report in reports:
        prefix = f"Guidelines v{report['guideline_version']} | " if "guideline_version" in report else ""
        for finding in report["findings"]:
            writer.writerow([name, finding["error_type"],
                             prefix + f"Rule {finding['rule']} | {finding['location']} | {finding['detail']}"])
        if not report["findings"]:
            writer.writerow([name, "NONE", prefix + "No issues detected"])
    return out.getvalue()
