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

## Trace the whole application

Run the app using the [README](README.md). Use A02 v1 as the example. Open the browser's Network panel before selecting the pack. Watch the requests to `/api/workspace`, `/image` and `/report`. Never display the passwords file during screen sharing.

### 1. From the upload button to Python

In [web/app.js](web/app.js), `upload(false)` means a new artwork and `upload(true)` means a revision. The second form sends a pack ID and the last version number as `base`. This lets the server reject a stale upload. The browser uses FormData for files and JSON for decisions. A signed HTTP-only cookie identifies the logged-in account. The browser cannot decide which role it has by submitting a different role field.

In [app.py](app.py), `create_app` builds the HTTP endpoints and loads the workspace. Using a factory lets each test supply its own temporary folder. `Depends(require_user)` runs before an upload or decision. Guests can explore a replay consisting solely of sample imports. A logged-in user sees the full shared workspace.

`upload` reads at most 6 MB plus one byte. That extra byte tells us whether a file exceeds the limit. Pillow inspects the content and dimensions. A filename ending in .png alone proves nothing. A SHA-256 digest identifies identical bytes. Cached samples supply OCR lines, never preselected error labels. A new digest runs local OCR. The lock prevents two requests using the same OCR engine simultaneously. Expensive analysis happens before the database write transaction so other reviewers can still submit decisions.

### 2. From pixels to evidence

In [checker.py](checker.py), `layout` converts each polygon to a rectangular box. A point on the left half maps to the front panel. The top coordinate sorts lines in reading order. This explains why rotating the proof or swapping its panels is a real limitation.

`title_for` tries one, two and three adjacent front lines because titles can wrap. It scores the candidate against the master. Normalisation removes case and spacing noise. The original string remains available to the reviewer. An overly aggressive normaliser could hide actual spelling errors. Try A07 and inspect both the observed and approved ingredient names.

`inspect_pack` collects findings through its nested `flag` function. Each finding includes the rule ID, type, explanation, panel and optional box. A missing item has no exact box. On the page `evidence()` converts pixel coordinates to percentages. For example, the left edge at pixel 667 in a 1204 pixel proof appears at 55.4% of its displayed width, even after zoom.

To explain ingredient order, use two short examples. Comparing [A, B, C] with [B, A, C] gives the same sorted list but different original order. That is one ordering issue. Comparing [A, B, C] with [A, C] produces a deletion at position two. `SequenceMatcher` aligns the unchanged parts so a missing ingredient does not create a mismatch on every following line.

`ink_height` estimates the visible height inside each box. A line of text may occupy only four pixel rows even when the OCR rectangle is much taller. The reference is the median ingredient height. A one-pixel tolerance avoids reporting small differences between glyphs. On A11 we preserve the warning and ask the reviewer to verify the price.

### 3. The AI boundary

[claims.py](claims.py) is a narrow adapter for the Google API. `assess` sends the candidate and allowlist as JSON in a prompt. The provider returns one of three labels. Unexpected output, timeouts or unavailable credentials result in REVIEW. One transient error may retry. The backend independently checks prohibited wording first. The language model only sees an unfamiliar claim, never an approval request, credential or full review history.

In `inspect_pack`, the `semantic` parameter accepts a function. For a test, pass a function that always returns REVIEW. This is dependency injection. It makes tests repeatable without requiring network access. `batch.py` omits this optional callback, making the challenge CSV reproducible from the local OCR and rules.

### 4. Approval correctness and history

[workflow.py](workflow.py) holds five roles in `STEPS`. A version with two approvals awaits `STEPS[2]`, Regulatory. A rejection closes that version. The next upload starts with zero approvals. `replay` derives the visible status from past events. There is no editable status field in the browser.

`BEGIN IMMEDIATE` reserves the SQLite writer slot before reading the current state. Imagine two Design lead tabs both approving v1. One request records its decision first. The other waits, then reads a state where Brand manager is next. It receives HTTP 409. Without the transaction both requests could have seen Design lead as current.

`decide` checks the version, step, actor, action and required rejection reason. Time spent is the server time minus the preceding decision or upload time. `append` serializes the event with sorted keys and signs it with the prior signature. SHA-256 identifies file bytes. HMAC additionally requires the secret key. The two have different jobs. A database trigger blocks edits and deletion. Verification fails if an event is changed while the signature is untouched. The chain alone cannot detect restoration of an entire earlier, valid database.

### 5. Live coding drills

**Require a minimum rejection reason length.** In `test_review.py` add a rejection using "Fix" to `test_workflow`. Expect 409 before the successful rejection. Run the test and see it fail. In `workflow.decide` replace the blank check with `len(comment.strip()) < 8` for rejections. Improve the error text and rerun. The existing "Fix MRP" example is seven characters, so update it and its history assertion to a more descriptive phrase. Add the same minimum to the rejection textarea for convenience. The backend must enforce the rule even if the browser omits validation.

**Add a banned claim.** Add a small test for a new phrase such as "overnight results". Confirm the existing detector does not match it. Extend `ABSOLUTE` in checker.py using `overnight\s*results`. Include a negative example such as "overnight cream" so you do not ban the whole category. A real rule change must also be recorded in the rule sheet and versioned. Previous reports should remain unchanged.

**Handle a failed AI request.** Supply a fake `semantic` callback returning REVIEW, then assert that the generated finding references 3.1. Do not make real network requests from unit tests. Discuss when to log an outage versus a genuinely ambiguous claim. The current implementation combines both into REVIEW.

```powershell
.\.venv\Scripts\python.exe -m unittest test_review.ReviewTests.test_workflow -v
.\.venv\Scripts\python.exe -m unittest -v
```

### How to practise

Make one change at a time on a practice branch. Before typing, name the invariant, show the failing test, change the smallest responsible function, run the complete suite, then show the behaviour in the app. Restart the Python server after server-side code changes. Use a new upload to observe new rules since existing reports are historical records.

## Live review and deployment questions

**How does selecting a finding move the highlight?** Start with [web/app.js](web/app.js). `details` builds the issue list and `evidence` reads an OCR rectangle [left, top, right, bottom]. For the full proof, divide left by the source image width. For the back panel, subtract half the image width first and divide by the half width. This keeps the rectangle aligned under zoom. The crop uses the same source image in a clipped container. It cannot recover detail that was never present.

**How does the price comparison work?** Choose A02 and open Compare versions. The app reuses the first available finding rectangle to display both versions at the same relative coordinates. When the new proof has no errors, it still shows the previous problem area. This technique assumes the layout stayed aligned. The next improvement would let the reviewer pick a different area or register the two layouts explicitly.

**Why two databases?** SQLite is convenient on one laptop. Two cloud instances cannot rely on the same local disk. [database.py](database.py) supplies one transaction interface to both backends. PostgreSQL stores the original image bytes and signed events durably. A transaction-scoped advisory lock protects the single event chain, including the read of the previous signature. A lock for only one product would leave concurrent updates to the global signature chain unprotected.

**Why does a deployment fail if secrets are missing?** Generating a new signing key on every startup would invalidate previous events. Falling back to a new local database would make old approvals disappear. The app refuses cloud startup until it has a database URL, signing secret and distinct reviewer credentials. `/api/health` verifies the chain and reports the storage mode without revealing passwords.

**Practise a UI change.** Add a filter for artwork waiting on Quality. Create an option in the filter select in [web/index.html](web/index.html), then add a branch in `queue` comparing `v.waiting` with the role name. Verify the list before and after Quality approves. A queue filter affects presentation only. It must never grant permission to approve.
