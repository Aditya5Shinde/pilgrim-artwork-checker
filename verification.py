"""Apply the chosen, immutable guideline version to the text that is visible."""
import re
from decimal import Decimal

from checker import ABSOLUTE, MEDICAL, QTY, layout, norm, proof_findings
from pricing import check_price
from tuned_ocr import recognize


def verify(image, cached, code, guideline, semantic):
    product = guideline["products"].get(code)
    rows, info = recognize(image, cached)
    proof = info["layout"] == "Two-panel proof"
    lines = layout(image, rows)
    findings = []

    def flag(kind, rule, detail, line=None):
        location = "Both panels" if proof else "Visible text"
        findings.append(dict(error_type=kind, rule=rule, detail=detail,
                             location=line["panel"] if proof and line else location,
                             box=line["box"] if line else None))

    comparisons = []

    def compare(candidates, allowed):
        verdicts, source = semantic(candidates, allowed)
        comparisons.extend({"claim": text, "verdict": verdicts.get(text, "REVIEW"), "source": source}
                           for text in candidates)
        return verdicts

    if product and proof:
        findings = proof_findings(lines, product, compare if semantic else None)
    else:
        if not product:
            flag("NO_PRODUCT_MASTER", "1", "No product selected. Check the product details and claims manually.")
        if not proof:
            flag("PARTIAL_VIEW", "1", "Verify the full pack separately. Only visible text was checked.")
        if product:
            price = check_price([line["text"] for line in lines], Decimal(product["mrp_inr"]))
            if price.status == "MRP_MISMATCH":
                flag(price.status, "1.3", f"Printed Rs {price.observed}. Expected Rs {price.expected}.",
                     lines[price.line])
            for line in lines:
                qty = QTY.search(line["text"])
                if qty and f"{qty[1]} {qty[2].lower()}" != product["net_quantity"]:
                    flag("NET_QUANTITY_MISMATCH", "1.2",
                         f"Read {qty[0]}. Expected {product['net_quantity']}.", line)
        approved = {norm(s) for s in product["approved_claims"].split("; ")} if product else set()
        for line in lines:
            text = line["text"]
            if ABSOLUTE.search(text) or (MEDICAL.search(text) and norm(text) not in approved):
                flag("CLAIM_NEEDS_REVIEW", "3", f"Check the claim “{text}”.", line)

    checks = guideline["checks"]
    if checks:
        check_phrases(lines, checks, proof, flag)
    return dict(code=code, product=product, guideline_version=guideline["version"],
                guideline_title=guideline["title"], findings=findings, size=list(image.size),
                ocr=info, claim_checks=comparisons)


def check_phrases(lines, checks, proof, flag):
    # Allow line wraps but never match a phrase across the gap between panels.
    panels = ("Front", "Back") if proof else (None,)
    texts = [" ".join(line["text"] for line in lines if not panel or line["panel"] == panel)
             for panel in panels]
    for i, check in enumerate(checks, 1):
        rule, phrase = f"G{i}", check["text"]
        if check["kind"] == "review":
            flag("MANUAL_REVIEW", rule, phrase)
            continue
        words = r"\s+".join(map(re.escape, phrase.split()))
        pattern = re.compile(r"(?<!\w)" + words + r"(?!\w)", re.I)
        found = any(pattern.search(text) for text in texts)
        if check["kind"] == "require" and not found:
            flag("REQUIRED_TEXT_UNCONFIRMED", rule, f"Could not confirm “{phrase}”. Check manually.")
        if check["kind"] == "forbid" and found:
            hit = next((line for line in lines if pattern.search(line["text"])), None)
            flag("FORBIDDEN_TEXT", rule, f"Found “{phrase}”.", hit)
