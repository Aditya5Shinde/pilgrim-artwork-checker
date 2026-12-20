# Pilgrim artwork review

Inspect a two-panel mock pack, open a finding on the proof, export a version-specific report and take a revision through five human decisions.

[Check results](output/check_results.csv) · [Build log](BUILD_LOG.md) · [Interview walkthrough](INTERVIEW.md) · [Deployment guide](DEPLOY.md)

## Run locally

Tested with Windows and Python 3.13. In PowerShell, run the first two commands once per fresh checkout.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app:create_app --factory --host 127.0.0.1 --port 8001
```

Open http://127.0.0.1:8001. The public preview shows only the supplied files. Select A02 and switch to v1 to see the price correction. The app generates random passwords in `local/reviewers.json` on first start. Select a named account and enter the matching local password. Keep this file private. Demo users should only receive credentials through the reviewer's private access field.

Copy `.env.example` to `.env` for a new installation and set `GEMINI_API_KEY` locally to enable optional model calls. With no key, unmatched claims go to human review. The credentials, SQLite file, signing secret and uploads must stay out of Git.

## Walk through the demo

1. Sign in as Designer and upload the original A02 PNG as a new P2 artwork. Copy its new ID. Review its price finding and download the CSV.
2. Switch accounts using Sign out. Log in as Design lead and approve. As Brand manager reject with a comment about the MRP.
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
