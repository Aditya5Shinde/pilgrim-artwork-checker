# Deployment and verification

The [hosted demo](https://pilgrim-artwork-checker.vercel.app) serves the web interface and API from one FastAPI application. Vercel runs [server:app](server.py) using the Python 3.13 environment in [pyproject.toml](pyproject.toml) and [uv.lock](uv.lock). Supabase PostgreSQL stores the uploaded files, version history and application request budget.

## Configuration

Use server-side environment variables. Keep credentials out of the browser, Git and screenshots.

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | PostgreSQL transaction pooler URI. The app verifies Supabase pooler TLS with the bundled public CA and disables prepared statements. |
| `APP_SECRET` | Stable random signing secret of at least 32 characters. Keep a private backup. Changing it without migrating the signatures prevents verification of existing history. |
| `REVIEW_USERS` | JSON object mapping designer, design, brand, regulatory, quality and vendor to distinct passwords of at least 12 characters. Required for hosted configuration. |
| `GEMINI_API_KEY` | Optional Google API key for ambiguous claims. With no key, the corresponding findings go directly to manual review. |
| `DEMO_MODE` | Set to 1 for shared demo profiles. Leave unset or set to 0 for password-protected reviews. Redeploy after switching. |

Use a database account able to create the application schemas, tables, functions and triggers. Keep the schemas outside the public Data API. The app uses `pack_demo` for the hosted demo and `pack_review` for private reviews. Each mode has separate session cookies and signatures. Changing the mode does not migrate records. The shared `pack_limits` schema stores quota reservations and verdicts keyed by a mode-specific digest. It holds no raw claim or artwork content.

For a new deployment, import the repository root into Vercel, select the FastAPI preset, configure the environment and deploy. Use separate credentials and storage for previews. Check [health](https://pilgrim-artwork-checker.vercel.app/api/health) for `ok` and `postgres`, open the guest queue, compare A02 versions and download the v1 report. Test changes with mock data. A private deployment should require a password and reject the profile-switch endpoint.

## Gemini usage

The app uses Gemini 3.1 Flash-Lite only. An upload can compare up to three distinct unmatched front-panel claims in **one** request. Additional unmatched claims require human review. No model is called for the original-only CSV, approval decisions, ordinary page views or exports.

| Guard | Behavior |
| --- | --- |
| Request count | Up to 10 attempts per rolling minute and 400 per rolling 25 hours, including failed requests. These settings leave headroom against the project's observed 15 RPM and 500 RPD. |
| Request size | Limit the encoded JSON body to 12,000 bytes, each candidate to 600 characters and the output to 192 tokens. Byte limits bound the input size. They do not measure Google's exact token count. |
| Coordination | A short database transaction reserves the attempt before calling Google. All app workers sharing that PostgreSQL database see the same reservations. SQLite coordinates workers using the same local file. The outbound HTTP call holds no database lock. |
| Repeats | A result can be reused for up to 25 hours when the review mode, model, prompt, batch and approved wording match. An in-flight duplicate goes to human review. |
| Failure | HTTP 429 pauses new calls for at least a minute. The app honors longer Retry-After values up to seven days. Timeouts and incomplete responses also trigger a pause. There is no automatic retry or switch to a second model. Unverified claims stay visible for review. |

[Google applies limits per project](https://aistudio.google.com/docs/rate-limits) and resets daily quotas at midnight Pacific time. The rolling window covers a 25-hour day during the autumn clock change. Apps using other databases, direct requests and older deployments may consume the same Google quota without appearing in this database. Monitor [AI Studio](https://aistudio.google.com/rate-limit) and adjust [the application caps](claims.py) if the project limits change. These controls do not cap provider billing.

## Integration checks

Run the [local Python checks](README.md#reproduce-the-submission) first. The optional checks below use Node 24, a disposable PostgreSQL-compatible database on loopback port 55473 and a simulated browser. For the last two commands, start the local demo on port 8002 in a separate shell.

```powershell
npm.cmd install --prefix local --ignore-scripts jsdom@31.3.0 @electric-sql/pglite@0.6.3 @electric-sql/pglite-socket@0.3.4
$env:NODE_PATH = (Resolve-Path local/node_modules).Path
node tests/postgres-smoke.cjs .venv/Scripts/python.exe
Invoke-WebRequest -Uri http://127.0.0.1:8002/api/workspace -OutFile local/workspace.json
node tests/review-ui.cjs local/workspace.json
```

The tests use simulated Gemini responses. They exercise both password and demo paths without changing hosted reviews.
