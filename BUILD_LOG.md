# Pilgrim build log · From one wrong price to a five-step print review

[Review the live app](https://pilgrim-artwork-checker.vercel.app) · [Inspect the assignment results](output/check_results.csv) · [Run locally](README.md#run-locally)

**19–21 December 2026 · Track 03**

I started with two versions of the same Rosemary Hair Growth Oil label. On [A02 v1](data/artworks/A02_Rosemary_Hair_Growth_Oil.png), the back panel says ₹499. The [product master](data/product_master.csv) says ₹449. On [v2](data/artworks/A02_v2_Rosemary_Hair_Growth_Oil.png), the price is correct. This pair gave me three tests for the whole project. Could I point to the wrong number, confirm the correction and make sure an approval for the old file could never release the new one?

The final [assignment CSV](output/check_results.csv) records **16 findings across nine of the 12 originals**. I kept A02 v2 separate so the correction could never erase the original result. The OCR experiments below answer a different question about how much text the system could read from product photos.

## 19 December · Getting one correction right

### The first reading already contained an error

My [first working check](https://github.com/Aditya5Shinde/pilgrim-artwork-checker/commit/be47d9c) was a small command-line comparison for rule 1.3. I chose RapidOCR because it runs locally and gives me the words, their positions and a confidence score. That let me keep the original pack as evidence.

The [saved readings](data/readings.json) show why I separated recognition from verification.

| Proof | What OCR returned | What I did with it |
| --- | --- | --- |
| A02 v1 | `MRP Rs 499.00 (Inclusive of l taxes)` | Flagged the ₹50 difference. The tax wording had lost letters. |
| A02 v2 | `MRP Rs 449.00 (Inclusive of l taxes)` | Cleared the price finding. The same OCR mistake remained in the tax wording. |
| A11 | `MPPa 648.20` | Treated the price as unreliable and asked the reviewer to check it against ₹649. |

I made the [price parser](pricing.py) look for a currency marker so it would skip unrelated numbers such as batch codes. Decimal comparison treats ₹449 and ₹449.00 as equal. I checked tax wording separately, close to the price, allowing for spacing and a few missing letters. That reduces false alarms but can also hide a real typo. The reviewer can inspect the original line.

On A11, the price letters were about **4 pixels high**, compared with **13 pixels** for the ingredient list. I measured continuous rows of dark pixels inside each text box and compared them with the median ingredient height, allowing one pixel for differences in letter shapes. This changed what the reviewer saw. The report asks for larger print and manual confirmation of the price. It also flags the unconfirmed tax statement.

### The examples that shaped the rest of the checker

I extended the [checks](checker.py) against the [exercise rules](data/rules.md). Each of these packs presented a different way to mislead a reviewer.

| Artwork | What I found | Design decision |
| --- | --- | --- |
| A03 and A06 | A03 lacked a quantity. A06 lacked a batch number and expiry. | Search both panels and identify the relevant area when text is absent. A box requires visible evidence. |
| A04 | “Cures hair fall in 2 weeks” and “100% guaranteed results” appeared together. | Report therapeutic wording and guarantees separately. Check both before any AI comparison. |
| A05 | Ascorbyl Glucoside was missing at position three. | Align the lists so one omission produces one correction. Report an order change separately when all the ingredients are present. |
| A07 | “Niacinamde” appeared in the title and ingredients. “DIRECTONS” was also misspelled. | Use similarity to locate likely matches, then preserve and report each printed spelling. |
| A09 | Both panels said 200 g for a 200 ml oil. | Compare the unit as well as the number. Group identical mismatches and say when both panels need correction. |
| A10 | Manufacturer details, licence and customer care could not be confirmed. | Give the designer three specific checks. A matching address pattern alone cannot establish that the address is genuine. |

A01, A08 and A12 had no automated findings. I kept a `NONE` row for each so a reader could distinguish a checked file from a skipped one.

Repeated OCR runs sometimes changed word spacing. I saved the supplied proofs’ raw readings by file digest and reran the rules on every review. Re-encoding A02 as a new PNG forced fresh recognition and still caught the price. That tested the cache. I still needed different designs to see how well the approach worked beyond A02.

### Revising the architecture

I used ChatGPT and Codex for architecture proposals, implementation, debugging, test cases, CSV verification and documentation. The first proposal included separate frontend hosting and LangGraph. I simplified it after mapping the actual decisions. There are five reviewers in a fixed order and a rejection returns the pack to design. One FastAPI service, a plain JavaScript interface and a [server-side workflow](workflow.py) could express that directly.

I made the artwork version the unit of approval. The server checks the reviewer, upload owner and current version. A rejection needs a comment. A new file under the same ID restarts at Design lead, even when the scan is clean. This makes the A02 example useful twice. The price finding disappears on v2 and the v1 decisions stay on v1.

## 20 December · Finding where OCR broke down

### From flat proofs to photos

The initial proofs had a predictable gap between the front and back. A photograph of a single bottle can also have text on both sides of the image. Treating it as a complete pack could turn an unseen back panel into a long list of alleged omissions.

I built a [standalone OCR lab](https://github.com/Aditya5Shinde/pilgrim-artwork-checker/tree/cc54b0f4edf4ea3d8373127bb903ee309b4496fc/ocr_lab) so I could compare transcripts, select a line to see its location and try alternate readings without touching approval records. I used **32 images**. The set contained the 12 originals, A02 v2, three generated proofs and 16 product views. The generated cases covered a clean P3 serum, a P7 shampoo with a missing batch and wrong quantity, and a P8 cream with a wrong price.

For proofs, I checked whether the product and findings stayed consistent. For photos, I selected five text fragments per view. I counted a match when the fragment appeared in the transcript after ignoring case and whitespace. Punctuation still mattered. For example, reading `50` loses the plus sign in `50+`.

### What I tried and what changed

| OCR approach | Fragments found out of 80 | Photos with all five fragments out of 16 | What changed |
| --- | ---: | ---: | --- |
| RapidOCR with PP-OCRv3 | 61 | 6 | Original detector and recognizer. This established the baseline. |
| PP-OCRv3 with image preprocessing | 68 | 8 | Adjusted contrast, inverted dark backgrounds, sharpened grayscale text and changed how tightly the detector drew boxes. |
| RapidOCR and Tesseract together | 75 | 11 | Tried Tesseract’s English LSTM in sparse-text mode and reread disputed crops. Kept alternative readings visible in the lab. |
| Tuned RapidOCR | 75 | 15 | Used the English PP-OCRv5 mobile recognizer for ordinary views and PP-OCRv6 small for dense instructions and ingredients. Retried weak numeric crops. |
| Tuned RapidOCR with a selective curved-label retry | **80** | **16** | Reprocessed one difficult view after inspecting the comparison. This became the application’s photo path. |

The [comparison notes](https://github.com/Aditya5Shinde/pilgrim-artwork-checker/blob/cc54b0f4edf4ea3d8373127bb903ee309b4496fc/ocr_lab/RAPID_TRIALS.md) describe the experiment. I used pretrained models throughout. I changed how the software prepared images, chose a recognizer and decided when to try again.

On the eight photos used to tune settings, adaptive thresholding on the darkest colour channel recovered **20 of 40** fragments. Sharpened grayscale recovered **36** with v3 and **36** with English v4. English v5 and the small v6 recognizer each reached **38** with sharpened grayscale. The latest detector also missed fragments in some combinations. I kept the original first pass and chose later passes according to the type of label.

### Why a tie at 75 mattered

The two approaches that scored 75 failed in different ways. The hybrid missed fragments on five photos. Tuned RapidOCR got all five fragments on 15 photos and **zero on the remaining photo**. Looking at individual readings explained what to keep and what to fix.

| Example | First reading | What changed |
| --- | --- | --- |
| Dense ingredients | v3 read `D:Panthendl`. The hybrid read `D-Pantheno!`. | The tuned dense-text pass recovered `D-Panthenol`. Preserving punctuation made the difference visible in the score. |
| Sunscreen | Both the baseline and hybrid read `50`. | The tuned path recovered `50+`. For a weak standalone number, I allow a suffix only when two wider crops agree, retain every digit, add no digits and improve confidence. |
| Curved label | The tuned pass found pieces such as “Gluconate, Perfume.” but missed all five selected phrases. The hybrid found four. | The selective retry recovered “Gently massage”, “Almond Oil”, “Retinol”, “Sodium Hyaluronate” and “For external use only”. |

The curved label gave me a useful warning sign. A very wide text box contained surprisingly few characters at low confidence. In [the final OCR code](tuned_ocr.py), that pattern triggers a second look. I stretch the image horizontally by 1.6×, try the v6 detector and recognizer, and map the boxes back to the original image. The retry has to recover at least 60 confident characters and at least 1.4 times the previous coverage. I replace a weak line only when there is a clear overlapping match from the other detector. Appending both transcripts could duplicate ingredients.

That left one OCR runtime to deploy. Tesseract was valuable in the experiment because it showed that most of the difficult label was recoverable. I kept the [layout check](ocr_layout.py) ahead of the photo enhancements so the original proof measurements, especially A11’s small price, stayed intact.

**How to interpret 80/80.** The other eight photos were set aside during the settings comparison, but I had seen them in earlier work. I designed the final retry after inspecting the failure. A substring can match inside a longer incorrect line. The result measures recovery of selected fragments on this development set. It cannot establish whole-label accuracy, performance on unfamiliar packs or the accuracy of every rule.

### Making the findings useful to a designer

I added [front and back views, zoom and a magnified crop](https://github.com/Aditya5Shinde/pilgrim-artwork-checker/commit/4fd8aed). In the revision comparison, the same area appears beside its counterpart on the other version. That makes the two prices on A02 easy to check. When a designer moves the price block, the reviewer still needs to compare the full panels. The OCR tab exposes the transcript and flags lines below 0.80 confidence for inspection.

I also had to account for changes to the master itself. If the team changes a price next month, an old decision should still show the price used at the time. I added [versioned guidelines](guidelines.py) with CSV or Excel product updates, Excel checklists and Markdown rules. The team can preview changes before activating them. A rule such as “For external use only” can be required automatically. An instruction such as “Check that the logo is clear of the fold” goes to a person. Each review keeps the selected version.

## 21 December · Making the hosted review usable

### Keeping the review available when AI is unavailable

An unfamiliar paraphrase of “Boosts radiance” requires judgment. A price difference or a prohibited guarantee has an explicit rule. I limited the optional model call to unmatched front-panel claims and the approved wording. The image stays on the application server during OCR. The model has no reviewer identity or approval action.

The earlier integration, configured as `gemini-3.8-flash`, timed out on two examples. I switched to [Gemini 3.1 Flash-Lite](claims.py), batched up to three distinct candidates into one request, removed automatic retries and added a shared request budget. A matching previous response can be reused. A stronger or different claim gets a finding. If the model is unavailable, uncertain, or over budget, the claim remains visible for human review. A simulated rate limit confirmed that the CSV still included the MRP mismatch.

### Preserving decisions and making uploads easy to find

I started with SQLite for local reviews. A hosted reviewer needs to find the same image, comments and approvals after a restart. On 20 December I moved hosted storage to [Supabase PostgreSQL](database.py), verified TLS for the transaction pooler and kept the frontend and API together on Vercel. Demo and password-protected reviews have separate storage and sessions.

The last changes came from trying the workflow as a guest and as a designer. A new upload was hard to find among the samples. I [made test uploads visible in the shared demo](https://github.com/Aditya5Shinde/pilgrim-artwork-checker/commit/861d62c) and [placed them first in the queue](https://github.com/Aditya5Shinde/pilgrim-artwork-checker/commit/db2fe92). Custom products now appear before their first upload. Starting from their card preselects the product code.

I treated removing an upload and retiring a product as separate actions. The original uploader can hide and restore an upload with its history intact. Removing a custom product creates a new guideline version. Existing reviews retain their original reference data. Built-in products are protected from that removal action.

During the deployment cleanup I also removed the batch script, report and tests from the working tree. I [restored the submission files](https://github.com/Aditya5Shinde/pilgrim-artwork-checker/commit/810b020) so someone reviewing the repository could reproduce the CSV independently of the hosted demo.

### Preparing a new test for the demo

I designed a second P3 serum example to see what would happen when several errors appeared together. The front said 50 ml while the back correctly said 30 ml. The front also misspelled Niacinamide and promised both a cure and guaranteed results. On the back, I used ₹599 instead of ₹549, swapped Zinc PCA and Glycerin, and omitted the tax statement, batch number and expiry.

The rule checker returned **four front findings and five back findings** when given those lines as simulated OCR output. This was a test of the rules alone. The next step for that example is to compare the rendered artwork with the intended copy and then run it through OCR. This example is separate from the clean P3 image in the 32-image study.

## How one upload works

```mermaid
flowchart TD
    A[Designer selects a proof, product and guidelines] --> B[FastAPI validates the upload]
    B --> C[RapidOCR or saved readings for identical bytes]
    C --> D[Check text and positions against the selected rules]
    D -->|Optional comparison of unmatched claims| E[Gemini over HTTPS]
    E -->|Verdict or manual review| F[Version report with evidence]
    D -->|Rule findings| F
    F --> G[(Supabase PostgreSQL online or SQLite locally)]
    G --> H[Verify and replay signed history]
    H --> I[Review queue, comparison and CSV export]
    I -->|Human decision| J[FastAPI checks role, version and upload owner]
    J -->|Append signed event| G
```

The [upload handler](app.py) checks the sender, file, selected product and guideline version. The reviewer chooses the product, so an incorrect price cannot influence the match. The [offline batch](batch.py) uses the closest front title. The server checks for stale revisions before processing and again when saving.

[Verification](verification.py) applies the full checks when the product is known and the layout has a distinct front title on the left and back-panel headings on the right. A partial view or an unknown product gets limited checks and a reminder to review the pack manually. The report, original image, uploader and timestamp stay with the version.

The [approval sequence](workflow.py) is **Design lead → Brand manager → Regulatory → Quality → Print vendor**. Reviewers can see the current step, elapsed time, rejection comments and past decisions. The fifth approval changes the version to **Ready to print**. Export CSV applies to the selected revision. The assignment CSV covers the original twelve artworks.

## What I verified

| Check | Result and scope |
| --- | --- |
| Assignment CSV | Both the saved-readings run and the fresh OCR run matched [the submitted report](output/check_results.csv). There is no independent answer key. This checks reproducibility. |
| Final OCR code | I reran recognition on the 32 saved PNG copies from the lab. All 16 proof finding lists matched their earlier results. All 16 photos were classified as single views, all 80 selected fragments were found and only the curved label needed the extra pass. The replay used decoded images, so it did not retest the original AVIF and JPEG XL decoders. |
| Claim handling | An earlier live comparison returned equivalent, different and equivalent for three claims. The repeat used the saved verdicts. The [automated tests](tests/test_claims.py) use simulated responses for timeouts, rate limits, incomplete replies, duplicate requests and exhausted budgets. |
| Review and storage | [Workflow tests](tests/test_review.py) cover the wrong reviewer, self-approval, required comments, revision restart, superseded versions, timing, tampering, removal and restoration. [Guideline tests](tests/test_guidelines.py) check that old reviews keep their rules. Earlier integration checks used a disposable PostgreSQL-compatible database and a simulated browser. Hosted checks covered profile switching, image retrieval, export and logout. |
| Open test issue | On the first run, the shared-budget test counted four rate-limited responses where it expected five. It passed in isolation, all 29 tests passed on the next full run, and ten further repetitions of that test passed. The cause remains unresolved. If it recurs, I need each worker’s result and database error to explain the discrepancy. |

The [reproduction commands](README.md#reproduce-the-submission) cover the assignment CSV and Python tests. The historical lab links above preserve the experimental code. The additional photo set and generated test images are outside the submitted repository.

## Integrity, costs and remaining limitations

Each event includes its predecessor's signature in the HMAC calculation. The server verifies the chain on replay. Transactions serialize competing decisions and database triggers reject edits to existing approval events. A database administrator with the signing key could recreate a chain. Restoring an entire older snapshot would require an independent checkpoint to detect.

The public demo permits one person to try all six roles. This demonstrates step permissions, but it cannot establish that five distinct people signed off. Production use calls for individual identities, access controls and independent audit backups.

**Estimated cost.** Rebuilding the 12-artwork CSV costs ₹0 in external API fees, including a fresh OCR run. For a small demo within the free allowances of Vercel, Supabase and Gemini, I budget ₹0 per month. For example, 30 uploads with 5 distinct batches of ambiguous claims would use at most 5 Gemini calls if the other 25 uploads need only local checks. Each upload sends at most one request, with no automatic retries. The [request limits](DEPLOY.md#gemini-usage) control traffic. They do not guarantee a spending cap on paid plans.

Complex layouts, faint type, long addresses and claims split across lines can still defeat the checks. Pixel height estimates relative legibility. The directions and caution checks mainly confirm headings, so reviewers need to read the instructions themselves.

I would next test a separate set of unfamiliar layouts with reviewer-labelled errors. I would track missed declarations and false alarms per rule, starting with small prices and claims split across lines. Before using the system for real approvals, I would also give each reviewer an individual account and store signed checkpoints outside the review database.
