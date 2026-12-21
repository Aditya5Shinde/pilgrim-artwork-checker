# Build log · Pack artwork checker and version tracker

[Review the live app](https://pilgrim-artwork-checker.vercel.app) · [Inspect the assignment results](output/check_results.csv) · [Run locally](README.md#run-locally)

## The problem

A reviewer needs a correction they can point to, and the printer needs to know which revision has cleared all five approvals. A02 illustrates both problems. Its first version shows ₹499 on the back. The product master specifies ₹449. The second version fixes the number. A price change should clear that finding while keeping the original evidence and restarting approvals.

## Development record

| Milestone | Decision and evidence |
| --- | --- |
| 19 Dec · [MRP comparison](https://github.com/Aditya5Shinde/pilgrim-artwork-checker/commit/be47d9c993170533286df92b28c672a2fafe1044) | Started with rule 1.3. Anchor prices to currency markers so a batch code cannot become the price. Use decimal arithmetic for ₹449 and ₹449.00. |
| 19 Dec · [Proof checks](https://github.com/Aditya5Shinde/pilgrim-artwork-checker/commit/4bfae651b002433362172d40181a9fc8dfeb1822) | Added declarations, ingredient alignment, claims, spelling and text height. Saved the original readings so a reviewer can reproduce a finding even when OCR spacing varies. |
| 19 Dec · [Approval workflow](https://github.com/Aditya5Shinde/pilgrim-artwork-checker/commit/ba45c8697829e130a4d5cd68944c838186fc80a9) and [review screen](https://github.com/Aditya5Shinde/pilgrim-artwork-checker/commit/4a0932a7270a8f28e7e67a3936123ced73ede55a) | Recorded signed events and image hashes. Added role checks, rejection reasons, history and a downloadable report per version. |
| 20 Dec · [Visual evidence](https://github.com/Aditya5Shinde/pilgrim-artwork-checker/commit/4fd8aed14ca2b4b27ca656f2f17d16e12a479fed) | Added panel zoom, magnified crops and aligned revision comparison. Missing declarations identify a panel where possible. Drawing a box around absent text would imply false precision. |
| 20 Dec · [Photo handling and guidelines](https://github.com/Aditya5Shinde/pilgrim-artwork-checker/commit/1c9f2bfa5658a7a8e31c308c1dbe39327850596c) | Kept the original measurements for proofs. Added contrast correction, sharpening, alternate recognition for dense text and a retry for sparse lines on curved packs. Added preview and immutable guideline snapshots. |
| 20 Dec · [Hosted storage](https://github.com/Aditya5Shinde/pilgrim-artwork-checker/commit/c983de27256c828fd39a2383b485fbc974eda9ac) | Moved cloud persistence to Supabase PostgreSQL. Verified TLS for the transaction pooler. Kept SQLite for local use. |
| 21 Dec · [Hosted demo](https://github.com/Aditya5Shinde/pilgrim-artwork-checker/commit/4e15749e97483b0c70d33b31aae6f3a0e4cb57e7) | Separated demo and private review data, enabled six demo profiles and switched optional claim comparison to Gemini 3.1 Flash-Lite after the previous model timed out on two examples. |
| Submission pass | Regenerated the required CSV, restored reproducible tests and documented the build. Batched ambiguous claims, added a shared request budget and tested failure handling. |

## How one upload works

1. [FastAPI](app.py) checks the actor, version, supporting guideline snapshot, file size and decoded dimensions. The server rejects stale revisions early and checks again at save time.
2. [RapidOCR](tuned_ocr.py) reads the image on the application server. A matching file digest can reuse raw OCR readings from [the supplied proofs](data/readings.json). The rules still run against the selected product and guideline version. New image bytes trigger OCR.
3. [Layout detection](ocr_layout.py) looks for two separated columns, back-panel headings and a prominent front title. A matched two-panel proof gets the full checks. A single view or unknown product gets a limited assessment and an explicit manual review item.
4. [Verification](verification.py) combines rule findings and claim comparisons. The app stores the original bytes, report, actor, version and timestamp. Reviewers can inspect evidence before deciding.
5. [Workflow replay](workflow.py) rebuilds the status and timing from the recorded events. Design lead, Brand manager, Regulatory, Quality and Print vendor must each approve in sequence. Rejection requires a comment. A new version starts from Design lead. The uploader cannot approve that version.

## Why fixed rules and AI have different jobs

| Decision | Implementation and reason |
| --- | --- |
| Read the printed copy | OCR supplies text, confidence and locations. A confidence score alone cannot tell whether the printed price is correct. |
| Check a known value | [Python rules](checker.py) compare the product name, quantity, price, ingredients and required declarations with the [master](data/product_master.csv) and [rule sheet](data/rules.md). The reviewer chooses the product, so a wrong price cannot steer product selection. The offline batch uses title similarity. |
| Separate a missing ingredient from a reordered list | Sequence alignment preserves the common entries after a deletion. An equal set of entries in a different order raises an ordering issue. |
| Judge legibility | Compare dark pixel heights inside OCR boxes with the median ingredient letter height. Allow one pixel of variation. A11 showed why this matters. The tiny MRP was unreliable, so the report requests an enlarged price and human verification. |
| Compare a paraphrase | Exact normalized matches and prohibited wording are handled first. [Gemini](claims.py) only sees unmatched front-panel claim text and the approved list. A different benefit raises an unapproved claim. An uncertain result requires manual review. |
| Decide print readiness | The fixed approval sequence is enforced on the server. Zero findings still requires five human approvals. A model has no decision endpoint or reviewer identity. |

AI coding assistance was used for implementation, debugging and test generation. Early proposals included separate frontend hosting and a graph orchestrator. One FastAPI service and plain JavaScript kept the five-step workflow easy to trace. The language model has one runtime job, comparing ambiguous wording.

## What was tested

- **Assignment export.** Both cached readings and a fresh OCR pass reproduced [the CSV](output/check_results.csv). The twelve originals produced 16 findings and three `NONE` rows. A02 v2 had no findings and stays separate. These counts describe the checker output. The exercise provides no answer key.
- **OCR regression.** The development set contained 13 supplied proofs, three generated proofs and 16 product views. All 16 proof reports retained their previous findings. The photo readings contained 80 of 80 selected text fragments when ignoring case and whitespace. These images informed tuning. This check cannot establish accuracy for unseen packs or every word on a label.
- **Claim comparison.** One live batch returned equivalent, different and equivalent for three sample claims in order. A repeat used the saved result. The tests simulate concurrent workers, a provider 429, a timeout, a malformed response and exhausted budgets. With a 429, the upload still completed, the MRP mismatch remained in the CSV and the unverified claim required manual review.
- **Workflow.** The [test suite](tests) covers wrong-role decisions, self-approval, rejection comments, version restart, superseded versions, timing, tampering, guideline pinning and exports. A disposable PostgreSQL instance checked persistence, mode isolation and shared quota accounting. A simulated browser checked the review controls. The live demo was checked for profile switching, image retrieval, CSV export and logout.

Run the [reproduction commands](README.md#reproduce-the-submission) to check the submission. The additional photo set and experimental OCR code are outside the submitted application.

## Integrity, costs and remaining limitations

Each event includes its predecessor's signature in the HMAC calculation. The server verifies the chain on replay. Transactions serialize competing decisions and database triggers reject edits to existing approval events. A database administrator with the signing key could recreate a chain. Restoring an entire older snapshot would require an independent checkpoint to detect.

The public demo permits one person to try all six roles. This demonstrates step permissions, but it cannot establish that five distinct people signed off. Production use calls for individual identities, access controls and independent audit backups.

The sample export incurs no Gemini requests. An upload sends at most one bounded request, with no automatic retries. Identical batches can reuse a result within the cache window. The [deployment guide](DEPLOY.md#gemini-usage) explains limits, failure handling and shared project usage. Hosting, storage and model charges depend on the operator's plans.

Complex layouts, faint text, long addresses, medical wording across line breaks and curved labels can defeat automated checks. Pixel height is a legibility estimate. A side-by-side crop assumes both designs use comparable coordinates. Reviewers should inspect the full pack and verify any disputed finding.
