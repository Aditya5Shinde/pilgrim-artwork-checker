"""Versioned product catalog and supplemental label checks."""
import csv
import hashlib
import io
import json
import re
import time
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

import workflow as wf
from checker import PRODUCTS, QTY

BASE = Path(__file__).with_name("data").joinpath("rules.md").read_text(encoding="utf-8-sig")
FIELDS = tuple(next(iter(PRODUCTS.values())))
ALIASES = {"sku": "product_code", "code": "product_code", "sku_code": "product_code",
           "name": "product_name", "product": "product_name", "mrp": "mrp_inr",
           "price": "mrp_inr", "net_qty": "net_quantity", "quantity": "net_quantity",
           "ingredients": "ingredients_in_order", "claims": "approved_claims"}


def history(db, key):
    rows = db.execute("SELECT body,signature FROM guidelines ORDER BY id")
    return wf.verified_history(rows, key, previous="guidelines:")


def save(db, key, item):
    last = db.execute("SELECT signature FROM guidelines ORDER BY id DESC LIMIT 1").fetchone()
    body = json.dumps(dict(item, at=time.time()), sort_keys=True, ensure_ascii=False)
    signature = wf.sign(key, last[0] if last else "guidelines:", body)
    db.execute("INSERT INTO guidelines(id, body, signature) VALUES (?,?,?)",
               (item["version"], body, signature))
    return json.loads(body)


def initialize(db, key):
    db.execute("""CREATE TABLE IF NOT EXISTS guidelines (
        id INTEGER PRIMARY KEY, body TEXT NOT NULL, signature TEXT NOT NULL UNIQUE)""")
    if not history(db, key):
        save(db, key, dict(version=1, title="Pilgrim standard", parent=None,
                           actor="Sample import", products=PRODUCTS, checks=[], files=[],
                           added=list(PRODUCTS), updated=[], removed=[]))


def select(versions, number):
    if not 1 <= number <= len(versions):
        raise ValueError("Choose an existing guideline version.")
    return versions[number - 1]


def custom_owners(versions):
    """Follow the active guideline's ancestry, including branches from older versions."""
    remaining = set(versions[-1]["products"]) - PRODUCTS.keys()
    owners = {}
    current = versions[-1]
    while remaining and current["parent"]:
        for code in remaining.intersection(current["added"]):
            owners[code] = current["actor"]
            remaining.remove(code)
        current = select(versions, current["parent"])
    return owners


def remove_product(db, key, actor, code, base):
    versions = history(db, key)
    if base != len(versions):
        raise wf.Conflict("The catalog changed. Refresh and try again.")
    if custom_owners(versions).get(code) != actor:
        raise PermissionError("Only the uploader can delete a custom product.")
    source = versions[-1]
    products = source["products"].copy()
    del products[code]
    return save(db, key, dict(version=base + 1, parent=base, actor=actor,
                             title=f"Removed {code}", products=products,
                             checks=source["checks"], files=[], added=[], updated=[], removed=[code]))


def excel_rows(content):
    import openpyxl
    with ZipFile(io.BytesIO(content)) as archive:
        if len(archive.filelist) > 500 or sum(i.file_size for i in archive.filelist) > 24_000_000:
            raise ValueError("Workbook is too large. Export the product sheet as CSV.")
    book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, keep_links=False)
    try:
        sheet = book.worksheets[0]
        if (sheet.max_column or 0) > 100 or (sheet.max_row or 0) > 5001:
            raise ValueError("Use up to 5,000 rows and 100 columns on the first sheet.")
        for row in sheet.iter_rows(max_col=sheet.max_column or 100, max_row=sheet.max_row or 5002):
            if any(c.data_type in ("f", "e") for c in row):
                raise ValueError("Replace Excel formulas or cell errors with values.")
            yield [c.value for c in row]
    finally:
        book.close()


def parse_master(filename, content, original, replace):
    if filename.lower().endswith(".xlsx"):
        rows = excel_rows(content)
    elif filename.lower().endswith(".csv"):
        rows = csv.reader(io.StringIO(content.decode("utf-8-sig")), strict=True)
    else:
        raise ValueError("Choose a .csv or .xlsx product master.")
    catalog = {} if replace else original.copy()
    seen = set()
    columns = {}
    ignored = []
    for n, row in enumerate(rows, 1):
        if n > 5001 or len(row) > 100:
            raise ValueError("Use up to 5,000 products and 100 columns.")
        values = [str(x).strip() if x is not None else "" for x in row]
        if not any(values):
            continue
        if not columns:
            for i, header in enumerate(values):
                field = re.sub("[^a-z0-9]+", "_", header.lower()).strip("_")
                field = ALIASES.get(field, field)
                if field not in FIELDS:
                    if header:
                        ignored.append(header)
                    continue
                if field in columns:
                    raise ValueError(f"Two columns map to {field}. Keep one.")
                columns[field] = i
            if "product_code" not in columns or len(columns) < 2:
                raise ValueError("Include product_code or SKU and at least one product field.")
            continue
        patch = {f: values[i] for f, i in columns.items() if i < len(values) and values[i]}
        code = patch.get("product_code", "")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", code) or code in seen:
            raise ValueError(f"Row {n} needs a unique product code without spaces.")
        seen.add(code)
        product = {"variant": "", "approved_claims": "", **catalog.get(code, {}), **patch}
        missing = [f for f in FIELDS if f not in product]
        if missing:
            raise ValueError(f"Row {n} needs " + ", ".join(missing))
        if any(len(x) > 5000 or "\x00" in x for x in product.values()):
            raise ValueError(f"Row {n} contains invalid or oversized text.")
        price = re.sub(r"^(?:₹|Rs\.?|INR)\s*", "", product["mrp_inr"], flags=re.I)
        qty = QTY.fullmatch(product["net_quantity"])
        if not re.fullmatch(r"\d{1,9}(?:\.\d{1,2})?", price) or Decimal(price) <= 0:
            raise ValueError(f"Check the MRP on row {n}.")
        if not qty or Decimal(qty[1]) <= 0:
            raise ValueError(f"Include a quantity and unit on row {n}, such as 30 ml.")
        product.update(mrp_inr=price, net_quantity=f"{qty[1]} {qty[2].lower()}")
        for f in ("ingredients_in_order", "approved_claims"):
            if f in patch:
                product[f] = "; ".join(x.strip() for x in re.split(r"[;\n]", patch[f]) if x.strip())
        if not product["ingredients_in_order"]:
            raise ValueError(f"Include ingredients on row {n}.")
        catalog[code] = product
    if not seen:
        raise ValueError("No product rows found on the first sheet.")
    return catalog, list(columns), ignored


def parse_checklist(filename, content):
    """Only explicit, unconditional two-column entries can run automatically."""
    if not filename.lower().endswith(".xlsx"):
        raise ValueError("Choose an .xlsx checklist.")
    checks = []
    headers = None
    for row in excel_rows(content):
        cells = [str(x).strip() if x is not None else "" for x in row]
        if not any(cells):
            continue
        if headers is None:
            headers = [h.lower().replace("_", " ") for h in cells]
            if not any(h in {"rule", "text", "guideline", "instruction", "requirement", "declaration"}
                       for h in headers):
                raise ValueError("The checklist needs a Rule, Text, Guideline or Requirement column.")
            continue
        fields = [(headers[i] if i < len(headers) and headers[i] else f"column {i+1}", value)
                  for i, value in enumerate(cells) if value]
        values = dict(fields)
        action = values.get("action", "").lower()
        if len(fields) == 2 and action in ("require", "forbid") and "text" in values:
            checks.append(dict(kind=action, text=values["text"]))
        else:
            checks.append(dict(kind="review", text=" · ".join(f"{k} — {v}" for k, v in fields)))
        if len(checks) > 250:
            raise ValueError("Use up to 250 checklist rows.")
    if not checks:
        raise ValueError("Add at least one rule on the first sheet of the checklist.")
    return checks


def parse_rules(filename, content):
    if not filename.lower().endswith((".md", ".markdown")) or len(content) > 128_000:
        raise ValueError("Choose a Markdown file up to 128 KB.")
    text = content.decode("utf-8-sig").strip()
    if not text or "\x00" in text:
        raise ValueError("Use a non-empty UTF-8 Markdown file.")
    baseline = {line.strip() for line in BASE.splitlines()}
    checks = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line in baseline or re.fullmatch(r"\|[-:| ]+\|", line):
            continue
        line = re.sub(r"^(?:[-*+]|\d+[.)])\s+", "", line).strip()
        match = re.fullmatch(r"(Require|Forbid):\s*(.+)", line, re.I)
        if match:
            checks.append(dict(kind=match[1].lower(), text=match[2].strip()))
        elif not line.startswith("#"):
            checks.append(dict(kind="review", text=line))
    if not checks and not any(line.strip() in baseline - {""} for line in text.splitlines()):
        raise ValueError("Add a rule beneath the Markdown heading.")
    return text, checks


def preview(versions, actor, parent, title, uploads, replace_master, replace_rules):
    source = select(versions, parent)
    original = catalog = source["products"]
    replacing = replace_rules and any(kind != "master" for kind, _, _ in uploads)
    checks = [] if replacing else list(source["checks"])
    files = []
    for kind, name, content in uploads:
        info = dict(kind=kind, name=name, digest=hashlib.sha256(content).hexdigest())
        if kind == "master":
            catalog, mapped, ignored = parse_master(name, content, original, replace_master)
            info.update(mapped=mapped, ignored=ignored, replace=replace_master)
        else:
            if kind == "checklist":
                extra = parse_checklist(name, content)
            else:
                text, extra = parse_rules(name, content)
                info.update(markdown=text)
            info.update(replace=replace_rules)
            for check in extra:
                if check not in checks:
                    checks.append(check)
        files.append(info)
    if not files:
        raise ValueError("Choose a product master, Excel checklist or Markdown file.")
    if len(checks) > 250 or sum(len(c["text"]) for c in checks) > 128_000:
        raise ValueError("Use up to 250 additional rules and 128 KB of text.")
    if len(catalog) > 5000 or len(json.dumps(catalog)) > 4_000_000:
        raise ValueError("The combined product master is too large.")
    title = title.strip() or " + ".join(f["name"] for f in files)[:100]
    if len(title) > 100 or "\x00" in title:
        raise ValueError("Choose a guideline name of up to 100 characters.")
    return dict(version=len(versions)+1, actor=actor, title=title, parent=parent,
                products=catalog, checks=checks, files=files,
                added=sorted(catalog.keys()-original.keys()), removed=sorted(original.keys()-catalog.keys()),
                updated=sorted(k for k in catalog.keys() & original.keys() if catalog[k]!=original[k]))


def token(key, draft):
    return wf.sign(key, "preview:", json.dumps(draft, sort_keys=True))
