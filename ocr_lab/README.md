# Pilgrim OCR lab

This prototype runs independently of the review app. It imports the existing OCR and rule functions and reads the product master. It has no approval flow, database writes, cloud calls or production upload endpoint.

## Try an image

Open [the local lab](http://127.0.0.1:8764/) and select **Test images**. Pick one or more PNG, JPEG, JXL, AVIF or WebP files. Each must be 12 MB or smaller, at most 12 megapixels, and between 100 and 8000 pixels per side. The lab reads files sequentially. It has no per-use fee or count quota.

- **Review** shows rule findings separately from OCR uncertainty. Expand a field and click a reading to highlight its location. A disagreement can reflect poor recognition or multiple printed values. Compare the original before recording a correction.
- **Text** shows the selected transcript, regions and both engines' raw readings. Click individual lines to locate them.
- **Checks** explains layout cues, product matches and any benchmark discrepancies. New uploads have no benchmark labels.
- Enter notes, select a decision and save. Decisions are browser-local and keyed to the file bytes. **Export JSON** saves a copy of the current review, including OCR evidence. Uploaded images disappear from the list on reload. Re-uploading the same file restores saved notes in that browser.

The lab is for single-user testing on loopback. Anyone with local access to the port can see the test set. Do not expose it publicly. The cached benchmark and offline report are under `local/ocr-lab`. The offline HTML needs its adjacent images directory. New uploads require the server.

## Run from the project root

The current workspace already has the Python environment, plugins and English model. To restart a stopped server, run the first command. Stop a foreground server with Ctrl+C.

```powershell
.venv/Scripts/python.exe -m ocr_lab.server
.venv/Scripts/python.exe -m unittest -v ocr_lab.test_lab
node ocr_lab/screen_test.cjs
.venv/Scripts/python.exe -m ocr_lab.benchmark --fresh
```

The benchmark reads `data/artworks`, `output/upload-proofs` and the sibling `New folder`. Use `--photos PATH` to specify the original photo folder. It uses the previous CSVs only for scoring. Omit `--fresh` to reuse locally cached raw OCR by image SHA-256. Run fresh after changing engines, models or decoding. The earlier photo CSV associates sample text with the original file names. Never replace those files with different images under the same names for scoring.

To recreate the optional dependencies in another checkout with the project environment installed, use the following setup. The simulated UI test also uses the existing jsdom installation under `local/node_modules`.

```powershell
.venv/Scripts/python.exe -m pip install --only-binary=:all: --no-deps --target local/tess-test tesserocr==2.13.0
.venv/Scripts/python.exe -m pip install --only-binary=:all: --no-deps --target local/ocr-test-deps pillow-jxl-plugin==1.3.8
Invoke-WebRequest https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/main/eng.traineddata -OutFile local/tess-test/eng.traineddata
```

## Interpretation

The classifier uses box distribution, a central gap, larger front text and right-side headings. It ignores explicit FRONT and BACK markers. Only a two-panel proof with a strong, distinct title match goes to the existing rule checker. It assumes front left and back right. Other views allow extraction without forcing any product code. “Not visible” means the engines found no evidence in this view. It cannot establish that the pack lacks the field.

RapidOCR keeps the original proof geometry. Tesseract sparse text handles dense sections in single views. Closely aligned headings and contact crops can use Tesseract when it has clear readings. The lab compares quantity, price, batch, dates, licence, customer email and SPF. Weaker or disputed values trigger a local crop retry with contrast adjustment, sharpening and resampling. The weakest three qualifying lines per region also get a retry. Alternative readings are available for reviewers and do not silently overwrite a transcript or a rule decision. Confidence thresholds are heuristics. Model scores are not calibrated probabilities.

The 32 examples informed the design. The original reference is the project's reviewed result set, with no independent answer key. Photo samples ignore case and whitespace, preserve punctuation, and test substring presence. The trial does not measure full-page character accuracy or predict performance on new artwork. Test fresh layouts before integrating, especially rotated packs, merged panels, curved labels, tiny text and unfamiliar products.
