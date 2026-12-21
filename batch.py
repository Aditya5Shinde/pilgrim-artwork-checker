"""Reproduce the assignment CSV from the twelve original proofs, without cloud calls."""
import argparse
import hashlib
import json
from pathlib import Path

from checker import decode, inspect_pack, report_csv
from tuned_ocr import recognize

ROOT = Path(__file__).resolve().parent
REPORT = ROOT / "output" / "check_results.csv"


def export(fresh=False):
    readings = {} if fresh else json.loads((ROOT / "data/readings.json").read_text(encoding="utf8"))
    reports = []
    for file in sorted((ROOT / "data/artworks").glob("*.png")):
        if "_v2_" in file.stem:
            continue
        raw = file.read_bytes()
        image = decode(raw)
        rows, _ = recognize(image, readings.get(hashlib.sha256(raw).hexdigest()))
        reports.append((file.stem.split("_")[0], inspect_pack(image, rows)))
    if [name for name, _ in reports] != [f"A{i:02}" for i in range(1, 13)]:
        raise ValueError("Expected exactly one original for each of A01 through A12.")
    return report_csv(reports)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fresh", action="store_true", help="Read every image again with RapidOCR")
    parser.add_argument("--check", action="store_true", help="Compare with the submitted CSV without writing")
    args = parser.parse_args()
    text = export(args.fresh).replace("\r\n", "\n")
    if args.check:
        if REPORT.read_text(encoding="utf8") != text:
            raise SystemExit("The submitted CSV differs from the current checks.")
        print("All twelve original reports match the submission.")
    else:
        REPORT.parent.mkdir(exist_ok=True)
        REPORT.write_text(text, encoding="utf8", newline="\n")
        print("Wrote output/check_results.csv")
