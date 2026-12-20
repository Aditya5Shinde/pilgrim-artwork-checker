# Pilgrim pack review · Build log

A designer needs to identify exactly what to correct. Reviewers need to know whose turn it is, which revision they are reviewing and whether the pack was approved. A price correction must never inherit approvals given to the older design.

## How a proof travels through the system

```text
Browser → FastAPI → validate file and selected product
                 → RapidOCR or exact-image cached readings
                 → Python rule checks and pixel measurements
                 → unmatched claim only → Gemini over HTTPS or human review
                 → SQLite locally or PostgreSQL when hosted stores the signed report and original image
Reviewer → authenticated decision → validate current step → append signed event
Browser ← replay verified events → review queue, history, evidence and CSV
```

## Choices and lessons

- Price, net quantity, ingredient sequence and prohibited words have explicit answers. Python checks these directly. RapidOCR runs locally with ONNX. Every OCR box refers to original image coordinates. Selecting the product prevents a wrong price from steering product identification. The batch job infers the closest product name from the front.
- On A02 the model merged words in the tax statement. On A11 a tiny MRP was read as a different number. Measuring dark pixel rows within each box caught the small print. We request price verification there. The one-pixel tolerance accounts for letter shapes. Pixel height is an estimate of legibility, not point size.
- Repeated extraction changed some word spacing. The committed cache keys raw readings by SHA-256. The same checker re-evaluates those readings against the selected product. Changing a file's bytes bypasses the cache. An integration test re-encoded the original A02 as a different PNG and confirmed live OCR still flagged the price. That is a cache test, not validation against an independent design.
- Exact approved claims bypass the model. Unmatched front-panel copy may use Gemini 3.8 Flash with an enum response. Only claim text and the approved list are sent. A paraphrase test returned REVIEW and an exact match returned EQUIVALENT. An uncertain response or transport failure leaves a review item visible. The model cannot approve an artwork. We capped requests at three claims per upload with one retry for network or server errors. No external calls are needed to regenerate the supplied CSV.
- A first AI-assisted plan suggested separate frontend hosting and LangGraph. For this fixed workflow I chose one FastAPI service and plain JavaScript. Local SQLite transactions and hosted PostgreSQL advisory locks serialize approval decisions. The serverless host uses external storage because its local filesystem cannot preserve approvals.
- Findings are advisory. The five reviewers decide whether to accept the version. A revision immediately supersedes the previous active version and restarts review. A rejected version stays rejected. Uploading as a reviewer can block that person's own stage. Use Designer to submit work. One demo identity represents each role.
- Each event uses its predecessor's signature in the HMAC calculation. Database triggers block updates and deletes. Replaying the chain detects edited rows. An administrator controlling both database and key, or restoring a whole older snapshot, remains a risk. Independent signed checkpoints and personal user accounts would improve accountability.

## Coverage and remaining work

The sample export contains 16 findings across nine original artworks and NONE rows for A01, A08 and A12. A02_v2 has no findings and is visible separately. These results agree with a manual review of the exercise data. There is no official answer key.

The checker assumes flat, left-front/right-back artwork, dark text and familiar English headings. Directions and cautions are detected primarily by headings. Address and contact checks are pattern checks. Tax wording tolerates OCR noise. Claims on unusual layouts, very small type and distorted photography may be missed. Next steps include more independent layouts, richer address checks, exact line-level review for uncertain readings, per-user accounts, abuse limits and background jobs. The review screen has simulated DOM tests and API tests. Visual browser inspection, live hosting and the demo recording remain pending.

## Running cost

Local OCR, SQLite and the sample batch incur no external API charge. With free Gemini quota available the target API spend is zero. A cache miss with ambiguous claims may make up to six HTTP attempts including retries. Paid usage depends on model pricing and token counts. The integration does not enforce a billing cap. Hosting and quota eligibility have not been verified.

## Review and deployment pass

The viewer can isolate a panel and show a magnified crop of a finding. Version comparison uses the same relative coordinates on both proofs, so a redesigned pack requires manual alignment. Missing items have no fabricated coordinates. The upload form previews the file and the review panel shows the next step, unresolved comments and number of approvals.

The Node DOM test covered queue selection, magnification, comparison, reviewer warnings and required rejection comments. A disposable PGlite instance tested file retrieval, review across application restarts and the database edit trigger. PGlite uses a single PostgreSQL connection internally. This test does not demonstrate real concurrent load or a live Supabase connection.
