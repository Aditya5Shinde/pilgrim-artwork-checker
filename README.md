# Pilgrim artwork checker and version tracker

[Open the live demo](https://pilgrim-artwork-checker.vercel.app) · [Check results for A01–A12](output/check_results.csv) · [Build log](BUILD_LOG.md) · [Deployment guide](DEPLOY.md)

Check a pack against a product master, inspect the evidence for each finding and follow revisions from upload to print approval. The app keeps the original image, the rules used, the signed report and the decision history for each version.

**The hosted demo is shared.** Choose a role in the header to start. Anyone with the link can act as any demo reviewer and view demo uploads and comments. Use mock data only. Password-protected reviews use a separate database schema.

## Manage test items

The shared demo shows test uploads above the samples, even as a guest. Select **Test uploads** in the queue to see just the uploaded artworks. Select a P-number, choose **Delete upload** and confirm. This hides all versions and blocks further reviews. Files, reports and signed history are retained. To restore an upload, select its original uploader profile, choose **Deleted uploads** in the queue and click **Restore upload**. A01–A12 stay in the queue.

Products added through Guidelines appear under **Custom products** even before they have artwork. Choose **Upload artwork** on the product card to preselect its code. **Delete** creates a new guideline version without that product. Existing reviews and earlier guideline versions remain available. Built-in product codes are protected.

In demo mode the confirmation can switch to the original uploader profile. A profile is shared by everyone using that role. In password mode the uploader must sign in, and guests can only see the supplied samples.

## Review the assignment

| What to inspect | Where to find it |
| --- | --- |
| Results for the 12 original artworks | [output/check_results.csv](output/check_results.csv) has 16 findings across nine originals. A01, A08 and A12 each have a `NONE` row. |
| Price correction across versions | In the demo, select A02 and compare v1 with v2. The back panel changes from ₹499 to the master price of ₹449. The revision is excluded from the original-only CSV. |
| Rule references and locations | Select a finding to inspect its evidence. Missing text has a panel reference when no text box exists. Download the CSV for the selected version. |
| Automated checks and human judgment | [Build decisions and limitations](BUILD_LOG.md), [rules](data/rules.md) and [product master](data/product_master.csv) |
| Workflow and permissions | [Review history and decision logic](workflow.py) and [workflow tests](tests/test_review.py) |

## Try a full review

1. Choose **Designer** and upload the [original A02](data/artworks/A02_Rosemary_Hair_Growth_Oil.png) as a new artwork. Select Pilgrim standard v1 and P2, Rosemary Hair Growth Oil. Open the resulting artwork ID and inspect the MRP finding.
2. Switch to **Design lead** and approve. Switch to **Brand manager** and reject with a comment asking for the price correction.
3. Return to **Designer**, select the same ID and use **New version** to upload [A02 v2](data/artworks/A02_v2_Rosemary_Hair_Growth_Oil.png). Compare versions and inspect the earlier comment in History.
4. Approve the new version as Design lead, Brand manager, Regulatory, Quality and Print vendor, in order. Only the fifth approval marks it **Ready to print**. Each step records the selected role, time and elapsed duration. The uploading profile cannot approve its own version.

## Check another artwork

Use a PNG, JPEG, WebP, AVIF or JPEG XL file up to 4 MB and 12 megapixels. For a two-panel proof put the front on the left. Single views receive checks on visible text and a reminder to verify the whole pack. Choose **No master** to review an unknown product manually.

Use **Guidelines** or add supporting files during upload. Choose a starting version, preview the changes, then activate. Each upload retains its chosen version.

| File | Accepted format |
| --- | --- |
| Product master | UTF-8 CSV or the first sheet of an XLSX following [the example](data/product_master.csv). Update selected fields by product code or replace the catalog. Separate ingredients and claims with semicolons. |
| Excel checklist | Use Action and Text columns. Require and Forbid trigger phrase checks. Conditional or unsupported instructions go to human review. |
| Markdown | Use one instruction per line, such as `Require: For external use only` or `Forbid: Miracle`. Other instructions are flagged for a reviewer. |

## Run locally

Install Python 3.13 and uv. From the repository root in PowerShell, run the following commands.

```powershell
uv sync --frozen
$env:APP_DATA = "local/demo"
uv run --frozen uvicorn app:create_test_app --factory --host 127.0.0.1 --port 8002
```

Open [the local demo](http://127.0.0.1:8002). The profile switcher runs on loopback. For password-based local reviews, set `APP_DATA` to a separate folder and run `app:create_app` instead. The app generates a signing key and a `reviewers.json` file there. Keep those files private.

Local OCR, the workflow, exports and tests work without Google credentials. Optionally copy [.env.example](.env.example) to `.env` and set `GEMINI_API_KEY` for unmatched claims. See [deployment and quota settings](DEPLOY.md) for hosted use.

## Reproduce the submission

```powershell
uv run --frozen python batch.py --check
uv run --frozen python batch.py --fresh --check
uv run --frozen python -m unittest discover -s tests -v
```

The first command reuses OCR readings for byte-identical proofs and re-evaluates the rules. The second reads every original image again. Both compare the result against the submitted CSV without writing. Run `uv run --frozen python batch.py` to regenerate the CSV. The batch runs offline and excludes the revised A02. [Additional integration checks](DEPLOY.md#integration-checks) cover the browser controls and PostgreSQL.

## Credits

The exercise supplies the [mock artworks](data/artworks), product data and simplified rule sheet. The wordmark, brand copy and typography are based on [Pilgrim](https://discoverpilgrim.com/). See the [Inter license](web/Inter-LICENSE.txt), [RapidOCR model attribution](models/MODEL_LICENSES.md) and [Apache license](models/LICENSE). This assignment demonstrates a review workflow. Regulatory sign-off remains with the human reviewers.
