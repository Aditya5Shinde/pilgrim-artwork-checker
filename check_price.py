"""Run a single rule against one or more artwork images from the command line."""

import argparse
from pathlib import Path

from rapidocr_onnxruntime import RapidOCR

from pricing import check_price, load_prices


def main():
    prices = load_prices()
    parser = argparse.ArgumentParser(description="Check only the printed price (rule 1.3).")
    parser.add_argument("product", choices=sorted(prices))
    parser.add_argument("images", nargs="+", type=Path)
    args = parser.parse_args()

    # Reuse the same OCR models when comparing multiple revisions.
    engine = RapidOCR()
    for image in args.images:
        rows, _ = engine(str(image))
        # Each OCR result contains a polygon, the text and the model's confidence.
        lines = [text for polygon, text, confidence in rows or []]
        result = check_price(lines, prices[args.product])
        print(f"{image.name} | Rule {result.rule} | {result.status}")
        printed = result.observed if result.observed is not None else "unconfirmed"
        print(f"  Master INR {result.expected} | Printed INR {printed}")
        if result.line is not None:
            polygon, text, confidence = rows[result.line]
            x, y = polygon[0]
            print(f"  OCR at ({x:.0f}, {y:.0f}) with score {float(confidence):.2f} | {text}")


if __name__ == "__main__":
    main()
