# Pilgrim artwork review

Review a two-panel pack or a product photo, inspect OCR text and findings, export a version-specific report and take a revision through five human decisions.

[Check results](output/check_results.csv) · [Build log](BUILD_LOG.md) · [Interview walkthrough](INTERVIEW.md) · [Deployment guide](DEPLOY.md)

## Run locally

Tested with Windows and Python 3.13. In PowerShell, run the first two commands once per fresh checkout.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app:create_test_app --factory --host 127.0.0.1 --port 8002
```

Open http://127.0.0.1:8002 and use the header menu to switch between Guest preview and the six profiles. Test mode accepts local connections only. Anyone using this test instance can act as any profile. Test decisions are saved to the local review history under the selected profile.

For password testing, run the same command with `app:create_app` on port 8001. This is also the factory used in production. Local passwords are in `local/reviewers.json`. Keep that file private.

Copy `.env.example` to `.env` for a new installation and set `GEMINI_API_KEY` locally to enable optional model calls. With no key, unmatched claims go to human review. The credentials, SQLite file, signing secret and uploads must stay out of Git.

## Guidelines and uploads

Sign in and choose **Guidelines**, or choose **Upload artwork** and add supporting files there. Select a starting version from history and provide any combination of these files.

| File | How to use it |
| --- | --- |
| Product master | Use the first sheet of an XLSX or a UTF-8 CSV following [the example](data/product_master.csv). Match by product code to update only populated cells. Replacing the master starts a new catalog. Separate ingredients and claims with semicolons. |
| Excel checklist | Supply Action and Text columns on the first sheet. Require and Forbid trigger literal phrase checks. A free-form Rule column or additional conditions go to a reviewer. |
| Markdown | Use one instruction per line. For example, `Require: For external use only` or `Forbid: Miracle`. Other instructions become human review findings. The [built-in standard](data/rules.md) always applies to matched two-panel proofs. |

Preview the mapped columns, product changes, checks and manual review items. Activation creates a signed snapshot. Any authenticated role can activate one. The latest version is the default for new uploads. Select an earlier version for a particular upload or use it as the basis for new changes. Revisions default to the version used previously.

The portal accepts PNG, JPEG, WebP, AVIF and JPEG XL up to 4 MB and 12 megapixels. Put the front on the left of a two-panel proof. For an unknown product choose **No master**. A later revision can link the product. A single view receives visible quantity, price and claim screening where possible and a manual review flag. The OCR tab shows recognized text and marks readings below 80% confidence for inspection.

The app uses the original RapidOCR coordinates for proofs and tuned local inference for photos. It reuses saved readings for identical sample files. The three bundled ONNX models come from the [RapidOCR trial](ocr_lab/RAPID_TRIALS.md). See [model attribution](models/MODEL_LICENSES.md) and [license](models/LICENSE). The wordmark, brand copy and Inter font files come from [Pilgrim](https://discoverpilgrim.com/). See [Inter license](web/Inter-LICENSE.txt).

## Walk through the demo

1. Sign in as Designer and upload the original A02 PNG as a new P2 artwork. Copy its new ID. Review its price finding and download the CSV.
2. Switch to Design lead and approve. As Brand manager reject with a comment about the MRP.
3. Sign in as Designer. Select that ID, click New version and choose the corrected A02_v2 PNG. Click Compare versions to see the price at the same position on both packs. Check the original comment under History.
4. Approve v2 in order as Design lead, Brand manager, Regulatory, Quality and Print vendor. Only the fifth approval produces Ready to print. Sample imports have no simulated decisions.

## Verify locally

```powershell
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe batch.py
.\.venv\Scripts\python.exe check_price.py P2 data/artworks/A02_Rosemary_Hair_Growth_Oil.png data/artworks/A02_v2_Rosemary_Hair_Growth_Oil.png
```

The batch command rebuilds the OCR readings and original-only CSV from the PNGs. Review diffs before committing. Existing version records retain their original report. A fresh `APP_DATA` directory gives a separate demo database. The last command runs only rule 1.3.

## Hosting requirements

Use the [Vercel and Supabase guide](DEPLOY.md). The FastAPI service serves both the UI and API. Local development uses SQLite in `APP_DATA`. Hosted instances use a separate PostgreSQL database and server-side secrets. The repository does not provision cloud infrastructure.

## Optional integration tests

Use Node 24 and Python 3.13. The tests use a simulated DOM and a disposable PostgreSQL server on loopback port 55473. They never write to your hosted database.

```powershell
npm.cmd install --prefix local --ignore-scripts jsdom@31.3.0 @electric-sql/pglite@0.6.3 @electric-sql/pglite-socket@0.3.4
$env:NODE_PATH=(Resolve-Path local/node_modules).Path
node tests/postgres-smoke.cjs .venv/Scripts/python.exe
Invoke-WebRequest -Uri http://127.0.0.1:8001/api/workspace -OutFile local/workspace.json
node tests/review-ui.cjs local/workspace.json
```

Start the local app before downloading the unsigned guest workspace used by the last two commands.

With the original local trial data and images in place, run `python -m ocr_lab.verify_portal` for the 32-image regression. This uses a temporary database, disables external claim calls and compares the proof findings and 80 selected photo strings. These inputs were used in development and do not establish accuracy on unseen products.
