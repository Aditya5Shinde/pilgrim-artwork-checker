"""Rule 1.3. This module deliberately knows nothing about image files or OCR."""

import csv
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path


MASTER = Path(__file__).parent / "data" / "product_master.csv"


def load_prices(path: Path = MASTER) -> dict[str, Decimal]:
    with path.open(encoding="utf-8-sig", newline="") as source:
        return {
            row["product_code"]: Decimal(row["mrp_inr"])
            for row in csv.DictReader(source)
        }


# The currency marker anchors the number. Batch codes and quantities are irrelevant.
PRICE = re.compile(
    r"(?:\bMRP\s*[:\-]?\s*Rs\.?|(?:\bMRP\s*[:\-]?\s*)?₹)"
    r"\s*(\d+(?:\.\d{1,2})?)(?![\w.,])",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class PriceCheck:
    status: str
    expected: Decimal
    observed: Decimal | None
    line: int | None
    rule: str = "1.3"


def check_price(lines: list[str], expected: Decimal) -> PriceCheck:
    """Return the first mismatch, even if another panel has the correct price."""
    match_line = None
    for index, text in enumerate(lines):
        for match in PRICE.finditer(text):
            amount = Decimal(match.group(1))
            if amount != expected:
                return PriceCheck("MRP_MISMATCH", expected, amount, index)
            match_line = index

    if match_line is None:
        # An unreadable price and a genuinely missing price need visual review.
        return PriceCheck("MRP_NEEDS_REVIEW", expected, None, None)
    return PriceCheck("MRP_MATCH", expected, expected, match_line)
