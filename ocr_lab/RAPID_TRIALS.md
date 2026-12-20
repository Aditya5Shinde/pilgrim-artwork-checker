# RapidOCR comparison

The experiment is separate from the running hybrid lab and the main app. Open [the offline comparison](../local/ocr-lab/rapid-trials/comparison.html) after scoring. Keep the sibling images folder in place.

## What ran

The study compares four paths on the same 13 original proofs, three generated proofs and 16 photo or label crops. The current RapidOCR v3 pass supplies both a baseline and the geometry for layout classification. For a proof, the RapidOCR paths retain the first-pass pixels and text. For a single view they run a second recognition pass.

- **Existing model with preprocessing** uses v3 again. The second pass converts to grayscale, inverts dark backgrounds, stretches the 1st to 95th percentile contrast range and sharpens. The detector’s box threshold moves from 0.50 to 0.34 and the expansion ratio from 1.60 to 1.40.
- **Tuned RapidOCR** uses those settings with the existing v3 detector and a different recognition model. The first reading selects the small PP-OCRv6 recognizer for ingredient, directions and precaution panels. Other single views use the English PP-OCRv5 mobile recognizer. A weak standalone number gets two wider reads. A suffix is accepted only if both agree, retain the original digits, add no digits and clear confidence thresholds. Inspect the retry log before relying on symbols. These are inference changes with pretrained weights. There was no training on the benchmark.
- **Hybrid lab** runs the previous RapidOCR and Tesseract pipeline with its existing verification and retry steps. Its selected transcript is scored. The separate manual alternatives do not count as matches.
- **RapidOCR + retry** is an exploratory replay developed after seeing the frozen comparison. It reuses the frozen rows on all 32 inputs and triggers a new scan only for suspiciously sparse wide lines. It uses horizontal expansion and two RapidOCR detectors with the v6 recognizer. The second read may replace an overlapping low-confidence line. It never appends alternative transcripts. This method has no held-out test set.

The benchmark also tested a tighter detector on raw images, the darkest colour channel, adaptive thresholding, English v4 and a newer detector on eight development photos. In the tuning CSV, `tight` means the revised box parameters on colour, `ink` means the darkest RGB channel, `graysharp` uses sharpened grayscale, and `d6_` indicates the alternate v6 detector. The tuning sweep excludes the final crop retry. Reusing the first-pass geometry avoids changing the proof checker’s font-size measurements.

## Reproduce locally

Use the environment and test inputs in [the lab guide](README.md). This workspace already has the models under `local/rapid-models`. Both OCR libraries are required to run the comparison. The RapidOCR path itself uses no Tesseract inference or cloud calls. On a fresh machine, recreate the model folder with the commands below. These assets came from RapidOCR 3.10.1 and its default model registry. The runtime stays on the project’s installed RapidOCR ONNX package. The experiment checks the files against the SHA-256 hashes in `rapid_trials.py`.

```powershell
.venv/Scripts/python.exe -m pip download --no-deps --only-binary=:all: --dest local/rapid-models rapidocr==3.10.1
.venv/Scripts/python.exe -c "from pathlib import Path;import zipfile;p=Path('local/rapid-models');z=zipfile.ZipFile(next(p.glob('rapidocr-3.10.1-*.whl')));[(p/(k+'6.onnx')).write_bytes(z.read('rapidocr/models/PP-OCRv6_'+k+'_small.onnx')) for k in ('det','rec')]"
Invoke-WebRequest https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv4/rec/en_PP-OCRv4_rec_mobile.onnx -OutFile local/rapid-models/en4.onnx
Invoke-WebRequest https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv5/rec/en_PP-OCRv5_rec_mobile.onnx -OutFile local/rapid-models/en5.onnx
```

Run from the project root with the original files in the sibling folder named `New folder`. The prior lab benchmark supplies file fingerprints and preview PNGs. These commands write only to the comparison subfolder.

```powershell
.venv/Scripts/python.exe -m ocr_lab.rapid_trials
.venv/Scripts/python.exe -m ocr_lab.rapid_trials en5-graysharp en5-tight en4-graysharp rec6-graysharp rec6-tight d6_en5-graysharp d6_rec6-graysharp
.venv/Scripts/python.exe -m ocr_lab.compare_rapid
.venv/Scripts/python.exe -m ocr_lab.rapid_recovery
.venv/Scripts/python.exe -m ocr_lab.score_rapid
.venv/Scripts/python.exe -m unittest -v ocr_lab.test_rapid_trials
```

## Reading the evidence

The settings were selected using photos 1, 2, 4, 5, 6, 7, 8 and 16 in sorted filename order. The other eight photos were held out from this round. All had been reviewed during earlier work. The comparison records the hash of the settings file before evaluation, checks it again after inference, and checks input fingerprints before scoring.

The photo metric ignores whitespace and case and counts the presence of each preselected string. This allows a correct substring in a longer wrong string. It does not assess every ingredient, hallucinated text, row order or locations. Review the complete transcripts before deciding on deployment. The tests do not establish equivalence of field verification, manual review rates or latency. Diagnostic timings in runs.json include additional verification and image decoding for the hybrid lab. They should not be used as a like-for-like speed benchmark.
