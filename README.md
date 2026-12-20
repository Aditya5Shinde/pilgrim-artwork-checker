# Pilgrim artwork review

Upload a two-panel proof or a product photo up to 4 MB in PNG, JPEG, WebP, AVIF or JPEG XL. Select a product and guideline version, or flag an unknown product for manual review. Preview updated product data and Excel or Markdown rules before activating a new version.

RapidOCR reads the artwork. Local rules check the available text. With `GEMINI_API_KEY` set, Gemini compares up to three unmatched front-panel claims on a two-panel proof against approved wording. Only the candidate claim and approved claim list are sent. Uncertain results and service failures require manual review. Approval stays with the five reviewers.

## Local development

Use Python 3.13 and uv.

```sh
uv sync --frozen
uv run uvicorn app:create_app --factory --host 127.0.0.1 --port 8001
```

Without a database URL, the app creates SQLite storage and reviewer credentials under `local/`. To try password-free profiles locally, use `app:create_test_app` on loopback with a separate `APP_DATA` folder. Keep private settings in an ignored `.env` file.

## Hosted deployment

Vercel loads `server:app`. Configure the following values as server-side environment variables and redeploy after changing them.

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | PostgreSQL connection string. The Supabase pooler uses the bundled CA for TLS verification. |
| `APP_SECRET` | Stable, random signing key of at least 32 characters. Keep it backed up. Changing it invalidates the signed history. |
| `REVIEW_USERS` | JSON object mapping designer, design, brand, regulatory, quality and vendor to distinct passwords of at least 12 characters. |
| `GEMINI_API_KEY` | Optional Google API key for claim comparison. |
| `DEMO_MODE` | Set to 1 for shared demo profiles. Leave unset or set to 0 for password-protected reviews. |

Hosted demo sessions and records use separate signing keys derived from the app secret and the `pack_demo` schema. Anyone with the link can assume any demo role, see demo uploads, change guidelines and record decisions. Use non-confidential samples only. Password-protected reviews use `pack_review`. Changing modes does not transfer data between them.
