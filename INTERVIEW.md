# Interview practice · Checking an MRP

## Trace one request

Start with the [original oil pack](data/artworks/A02_Rosemary_Hair_Growth_Oil.png). The back panel says Rs 499.00. The [product master](data/product_master.csv) lists P2 at Rs 449. The program needs two independent inputs. If it guessed the product by matching the printed price, it could select a different product and hide the error.

1. In [check_price.py](check_price.py), Python calls main() when the file is run directly. Importing it from another module does not start scanning. The argument parser requires an existing product code and at least one image path. For this exercise you choose P2. The filename has no role in the answer.
2. In [pricing.py](pricing.py), load_prices() uses DictReader to turn CSV headers into dictionary keys. A proper CSV parser handles quoted commas inside approved claims. The dictionary comprehension builds a lookup such as P2 → Decimal("449"). Decimal keeps exact currency values. It treats 449 and 449.00 as equal, while 449.01 differs.
3. Back in main(), RapidOCR loads the recognition models once. Each call returns detected lines and timing data. We ignore timing here. Each line contains four corners, the text and a recognition score. The score concerns the transcription. It cannot establish whether the design is correct.
4. The list comprehension passes only text to check_price(). This boundary lets us test a business rule in milliseconds using ordinary strings without loading OCR or calling an external API.
5. PRICE is a compiled regular expression. It accepts an MRP label followed by Rs or the rupee symbol, and also accepts a standalone rupee symbol. The first capture group extracts the amount. The final negative lookahead prevents matching only the first digits of a malformed amount. The parser deliberately leaves thousands separators and ambiguous punctuation for manual review.
6. enumerate() retains the original line index. finditer() yields each price in that line. A mismatch returns immediately. A match is saved while we continue scanning for conflicting prices on another panel. With no readable price we request review. The check currently cannot distinguish a missing price, bad formatting and a recognition failure.
7. A frozen PriceCheck groups the result, expected value, observed value, line index and rule ID. Frozen prevents ordinary assignment in Python. A database audit trail will require separate controls. The CLI uses the index to recover the original evidence. Index 0 is valid, so we explicitly check for None.

## A live change to practise

Suppose the interviewer asks how you would handle an artwork with two different printed prices. Currently the first discrepancy wins. A new requirement might give conflicting prices a separate status.

1. In [test_pricing.py](test_pricing.py), change the expected status for the second-panel example to MRP_CONFLICT. Add the same example in reverse order. Add a third test where both panels show the same correct price.
2. Run the tests in the README. Explain the failing assertion before editing the implementation.
3. In check_price(), collect matches as pairs of amount and line index before deciding. Build a set of amounts. An empty set means review. More than one distinct value means conflict. One distinct value can be compared with the master. Decide how to report both lines as evidence.
4. Run the tests and the two original images again. The new behaviour should be independent of panel order. The single-price cases should stay unchanged.

This is a practice change, separate from the supplied rules. No existing result should be interpreted as approval of an entire pack.
