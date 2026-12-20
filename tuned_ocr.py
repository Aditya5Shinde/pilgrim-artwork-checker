"""RapidOCR for two-panel proofs and product photos."""

import hashlib
import math
import re
from functools import lru_cache
from pathlib import Path
from threading import Lock

import cv2
import numpy as np
from rapidocr_onnxruntime import RapidOCR

from ocr_layout import classify, compact

LOCK = Lock()
MODEL_DIR = Path(__file__).resolve().parent / "models"
LOW_CONFIDENCE = 0.80
MODELS = {
    "det6": "090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f",
    "en5": "c3461add59bb4323ecba96a492ab75e06dda42467c9e3d0c18db5d1d21924be8",
    "rec6": "6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884",
}


def verified_model(name):
    path = MODEL_DIR / (name + ".onnx")
    if hashlib.sha256(path.read_bytes()).hexdigest() != MODELS[name]:
        raise ValueError(f"Model hash mismatch for {name}")
    return str(path)


def make_engine(model, *, curved=False):
    options = {"rec_model_path": verified_model(model)}
    if curved:
        options["det_model_path"] = verified_model("det6")
    engine = RapidOCR(**options)
    if curved:
        # The v6 detector normalizes channels differently from the default detector.
        transform = engine.text_detector.preprocess_op[1]
        transform.mean.fill(0.5)
        transform.std.fill(0.5)
    return engine


def bgr(image):
    return np.asarray(image)[:, :, ::-1].copy()


def stretch(gray):
    """Improve contrast for white-on-colour lettering."""
    if np.median(gray) < 155:
        gray = 255 - gray
    low, high = np.percentile(gray, [1, 95])
    if high - low > 18:
        gray = np.clip((gray.astype(np.float32) - low) * (255 / (high - low)), 0, 255).astype(np.uint8)
    return gray


def sharpen(gray):
    return cv2.addWeighted(gray, 1.65, cv2.GaussianBlur(gray, (0, 0), 1.4), -0.65, 0)


def enhanced(image):
    gray = cv2.cvtColor(bgr(image), cv2.COLOR_BGR2GRAY)
    return cv2.cvtColor(sharpen(stretch(gray)), cv2.COLOR_GRAY2BGR)


def detect(engine, pixels):
    # Set every threshold explicitly because the engine retains prior settings.
    rows, _ = engine(pixels, box_thresh=0.34, unclip_ratio=1.4, text_score=0.5)
    return [[p, s, round(float(conf), 5)] for p, s, conf in rows or []]


def recognizer_for(rows):
    text = compact(" ".join(r[1] for r in rows))
    dense = any(word in text for word in ("ingredients", "directions", "precaution"))
    return "rec6" if dense else "en5"


def numeric_retry(engine, im, rows):
    """Look for a clipped suffix on a weak numeric token, without guessing one."""
    retries = 0
    out = list(rows)
    for i, (poly, word, score) in enumerate(rows):
        if score >= LOW_CONFIDENCE or not re.fullmatch(r"\d{1,4}", word) or retries >= 6:
            continue
        xs, ys = zip(*poly)
        left, top, right, bottom = map(int, (min(xs), min(ys), max(xs), max(ys)))
        h = bottom - top
        if h < 8:
            continue
        x = max(0, left - round(h * 0.10))
        widths = [min(im.width, right + round(h * f)) for f in (0.32, 0.46)]
        if widths[0] == widths[1]:
            continue
        crops = [bgr(im.crop((x, top, end, bottom))) for end in widths]
        (t1, c1), (t2, c2) = engine.text_recognizer(crops)[0]
        accept = (
            t1 == t2
            and t1.startswith(word)
            and len(t1) > len(word)
            and not any(c.isdigit() for c in t1[len(word) :])
            and min(c1, c2) > 0.68
            and min(c1, c2) > score
        )
        retries += 1
        if accept:
            out[i] = [
                [[x, top], [widths[0], top], [widths[0], bottom], [x, bottom]],
                t1,
                float(min(c1, c2)),
            ]
    return out, retries


@lru_cache(maxsize=2)
def recognizer(model):
    return make_engine(model)


def tuned(im, first_pass, is_proof):
    # The proof checker measures the original RapidOCR boxes in image pixels.
    if is_proof:
        return first_pass, "base", 0
    model = recognizer_for(first_pass)
    eng = recognizer(model)
    rows = detect(eng, enhanced(im))
    if not rows:
        return first_pass, "base", 0
    result, retries = numeric_retry(eng, im, rows)
    return result, model + "-graysharp", retries


def sparse_reading(row):
    p, text, conf = row
    # A very wide box yielding only a few characters is a warning sign.
    width = math.dist(p[0], p[1])
    height = max(1, math.dist(p[0], p[3]))
    return conf < LOW_CONFIDENCE and width / height > max(8, len(compact(text)))


def coverage(rows):
    return sum(len(compact(text)) for _, text, conf in rows if conf >= LOW_CONFIDENCE)


def overlap(a, b):
    def rect(poly):
        x, y = zip(*poly)
        return min(x), min(y), max(x), max(y)

    left, top, right, bottom = rect(a)
    x, y, u, v = rect(b)
    inter = max(0, min(right, u) - max(left, x)) * max(0, min(bottom, v) - max(top, y))
    return inter / max(1, (right - left) * (bottom - top) + (u - x) * (v - y) - inter)


@lru_cache(maxsize=1)
def alternate():
    return make_engine("rec6", curved=True)


def recover(im, rows, is_proof):
    if is_proof or not any(sparse_reading(r) for r in rows):
        return rows, "skipped"
    # Counter horizontal compression on a curved surface. Keep original coordinates.
    scaled = cv2.resize(enhanced(im), None, fx=1.6, fy=1, interpolation=cv2.INTER_CUBIC)

    def infer(eng):
        detected, _ = eng(scaled, box_thresh=0.28, unclip_ratio=1.25, text_score=0.5)
        return [
            [[[x * im.width / scaled.shape[1], y] for x, y in points], text, float(conf)]
            for points, text, conf in detected or []
        ]

    candidate = infer(alternate())
    if coverage(candidate) < max(60, 1.4 * coverage(rows)):
        return rows, "rejected"
    # Substitute only overlapping, higher-confidence lines, never concatenate passes.
    if any(r[2] < LOW_CONFIDENCE for r in candidate):
        second = infer(recognizer("rec6"))
        for i, (points, _, conf) in enumerate(candidate):
            if conf >= LOW_CONFIDENCE:
                continue
            same_line = [r for r in second if r[2] > 0.85 and overlap(points, r[0]) > 0.55]
            if len(same_line) == 1:
                candidate[i] = same_line[0]
    return candidate, "accepted"


def transcript(rows, layout="Two-panel proof", method="base"):
    return dict(
        layout=layout,
        method=method,
        text="\n".join(row[1] for row in rows),
        uncertain=[text for _, text, confidence in rows if float(confidence) < LOW_CONFIDENCE],
    )


@lru_cache(maxsize=1)
def base_engine():
    return RapidOCR()


def recognize(image, cached=None):
    # RapidOCR changes detector parameters on the engine during inference.
    with LOCK:
        initial = cached or base_engine()(bgr(image))[0] or []
        kind = classify(image.width, initial)
        proof = kind == "Two-panel proof"
        rows, method, retries = tuned(image, initial, proof)
        rows, retry = recover(image, rows, proof)
        if not rows:
            raise ValueError("No text detected. Try a clearer image.")
        if not proof:
            kind = classify(image.width, rows)
        info = transcript(rows, kind, method)
        info.update(recovery=retry, numeric_retries=retries)
        return rows, info
