"""Rebuild original-only CSV and cache the sample readings for instant replay."""
import hashlib
import json

from checker import MASTER, decode, inspect_pack, report_csv, scan

OUTPUT = MASTER.parents[1] / "output"
SAMPLES = MASTER.parent / "artworks"


def main():
    OUTPUT.mkdir(exist_ok=True)
    reports, readings = [], {}
    for file in sorted(SAMPLES.glob("*.png")):
        data = file.read_bytes()
        image = decode(data)
        rows = scan(image)
        result = inspect_pack(image, rows)
        readings[hashlib.sha256(data).hexdigest()] = rows
        if "_v2_" not in file.stem:
            reports.append((file.stem.split("_")[0], result))
        print(file.stem, result["code"], len(result["findings"]), flush=True)
    (OUTPUT / "readings.json").write_text(json.dumps(readings, indent=1), encoding="utf8")
    (OUTPUT / "check_results.csv").write_bytes(report_csv(reports).encode("utf8"))


if __name__ == "__main__":
    main()
