# Hosting the reviewer demo

The local preview uses SQLite. Production uses a separate Supabase PostgreSQL database for file bytes, check reports and approval events. The hosted database starts with the supplied mock packs. Local passwords, uploads and approvals stay on the laptop.

## 1. Prepare the database

Create a dedicated project in the [Supabase dashboard](https://supabase.com/dashboard). Choose **Connect** and select **Transaction pooler**. Copy the URI on port 6543. Replace the password placeholder with the URL-encoded database password. Add `?sslmode=verify-full` if there are no query parameters, or `&sslmode=verify-full` if there are. This is the server's `DATABASE_URL`. Keep it out of the browser, Git and the submission.

The app verifies the pooler hostname against the bundled public [Supabase root certificate](https://supabase-downloads.s3-ap-southeast-1.amazonaws.com/prod/ssl/prod-ca-2021.crt). If Supabase rotates its CA, use the new public certificate from [Database settings](https://supabase.com/docs/guides/platform/ssl-enforcement). Keep the same signing secret across deployments to preserve access to signed history.

The first application start creates an isolated `pack_review` schema. Use a new database with permission to create schemas, tables, functions and triggers. Never expose this schema through the Supabase Data API. Do not enable a public write policy. The code follows the [serverless transaction pooler guidance](https://supabase.com/docs/guides/database/connecting-to-postgres) and disables prepared statements.

## 2. Prepare credentials

Run `.\.venv\Scripts\python.exe prepare_hosting.py` once unless the files already exist. This creates separate random credentials in the ignored local folder. The script refuses to replace existing values. Keep a private backup of the signing secret. Changing it without migrating the history causes the integrity check to fail.

## 3. Import the repo

Before importing, verify that the production branch contains the latest portal, including `models/`, `tuned_ocr.py` and `guidelines.py`. The rollback branch predates these features. Import [the repository](https://github.com/Aditya5Shinde/pilgrim-artwork-checker) in [Vercel New Project](https://vercel.com/new). Use the repository root, FastAPI preset, and Python 3.13. Leave the build and output settings on automatic. The project declares `server:app` in [pyproject.toml](pyproject.toml). This entry point requires passwords. The local profile switcher is disabled on Vercel. Use the pinned `uv.lock` build so the Linux function gets headless OpenCV. Do not override the install command with the Windows requirements file.

Configure the following as server-side environment variables in Production. Paste just the value after the first equals sign. Do not add quotes around the JSON object.

| Name | Where to find the value |
| --- | --- |
| DATABASE_URL | Supabase transaction pooler URI from step 1 |
| APP_SECRET | First value in local/hosting.env |
| REVIEW_USERS | Second value in local/hosting.env, all six accounts as one JSON object |
| GEMINI_API_KEY | Optional. Omit to send ambiguous claims to human review. |

Use separate database and credentials for previews or leave previews disconnected. A preview must not change production approvals. The hosted app refuses to fall back to temporary SQLite when configuration is missing. Never share `hosting.env`, the signing secret, database URI or Gemini key with reviewers.

## 4. Verify the production URL

1. Click Deploy. Use the production URL in a private browser window. Confirm `/api/health` returns `{"ok":true,"storage":"postgres"}`. A successful home page alone cannot verify storage.
2. Confirm the guest queue contains 12 mock artworks. Select A02, compare v1 and v2, and export v1. Expect a price mismatch.
3. Sign in as Designer with the separate hosted credentials. Upload a fresh two-panel PNG with a new file hash, under 4 MB. This tests the OCR libraries in the deployed runtime. A cached example cannot prove that live extraction works.
4. Reject v1 with a comment, upload v2, complete all five steps in order, then open a new session. Confirm the comment, step times and one final version survived. Check that signed-out visitors cannot see private work.
5. Confirm the production link opens without Vercel team membership. Put only the demo reviewer logins in the portal's private reviewer-access field. Use mock data only. The local file `local/hosted-reviewers.json` lists those accounts.

## Limits and troubleshooting

- Use PNG, JPEG, WebP, AVIF or JXL up to 4 MB. Keep supporting files below 4 MB combined per submission to allow for multipart overhead under [Vercel's default request limit](https://vercel.com/docs/functions/limitations). For larger sets, activate the master first, then add the checklist and Markdown to a version based on that master. Check large converted images and workspace responses against the response limit too.
- The updated Linux dependencies, portal assets and three ONNX models measured about 431 MB uncompressed before provider build overhead. Verify the actual bundle in the build logs. [Vercel's Python runtime](https://vercel.com/docs/functions/runtimes/python) has a standard 500 MB uncompressed limit.
- A startup configuration error requires checking server environment variables and redeploying. If an existing history fails verification, restore the original APP_SECRET and investigate. Do not clear the database.
- Check the [FastAPI entrypoint documentation](https://vercel.com/docs/frameworks/backend/fastapi) if the host does not discover `server:app`. The local PGlite smoke test does not verify remote authentication, provider networking, SSL certificates or production cold starts.
