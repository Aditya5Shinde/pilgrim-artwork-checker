"""Local OCR only. No requests to the production service or cloud providers."""
import hashlib
import io
import json
import os
from pathlib import Path
import sys
from threading import Lock

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / "local"
OUT = LOCAL / "ocr-lab"
TESS = LOCAL / "tess-test"
sys.path[:0] = [str(TESS), str(LOCAL / "ocr-test-deps")]
os.environ.setdefault("OMP_THREAD_LIMIT", "1")

import cv2
import numpy as np
import pillow_jxl  # Registers the JPEG XL decoder.
from PIL import Image, ImageOps
import tesserocr as tess
from checker import scan

LIMIT = 12 * 1024**2
LOCK = Lock()
api = None


def decode_image(data):
    if len(data) > LIMIT:
        raise ValueError("Choose a file up to 12 MB.")
    try:
        with Image.open(io.BytesIO(data), formats=("PNG", "JPEG", "AVIF", "JXL", "WEBP")) as src:
            if min(src.size) < 100 or max(src.size) > 8000 or src.width * src.height > 12_000_000:
                raise ValueError("Choose an image from 100 to 8000 pixels per side, up to 12 megapixels.")
            return ImageOps.exif_transpose(src).convert("RGB")
    except (OSError, RuntimeError, Image.DecompressionBombError, SyntaxError) as exc:
        raise ValueError("Could not read this image. Try a PNG, JPEG, WebP, AVIF or JPEG XL file.") from exc


def rapid(image):
    try:
        rows = scan(image)
    except ValueError as error:
        if "No text detected" not in str(error):
            raise
        return []
    return [[p, s, round(float(c), 5)] for p, s, c in rows]


def tesseract(image, mode=11):
    global api
    if api is None:
        api = tess.PyTessBaseAPI(path=str(TESS), lang="eng", oem=tess.OEM.LSTM_ONLY, psm=mode)
    api.SetPageSegMode(mode)
    api.SetImage(image)
    lines = []
    try:
        if not api.GetUTF8Text().strip():
            return []
        it = api.GetIterator()
        level = tess.RIL.TEXTLINE
        while it:
            s = (it.GetUTF8Text(level) or "").strip()
            if s:
                x, y, r, b = it.BoundingBox(level)
                lines.append([[[x,y],[r,y],[r,b],[x,b]], s, round(it.Confidence(level)/100, 5)])
            if not it.Next(level):
                break
    finally:
        api.Clear()
    return lines


def retry(image, rect, mode):
    """Enhance an OCR input in memory. Return boxes in the original coordinates."""
    x, y, r, b = rect
    gray = cv2.cvtColor(np.asarray(image.crop(rect)), cv2.COLOR_RGB2GRAY)
    scale = min(3, 2200 / max(gray.shape))
    gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    if np.median(gray) < 145:
        gray = 255 - gray
    contrast = cv2.createCLAHE(clipLimit=2, tileGridSize=(8, 8)).apply(gray)
    sharp = cv2.addWeighted(contrast, 1.65, cv2.GaussianBlur(contrast, (0,0), 1.3), -0.65, 0)
    rows = tesseract(Image.fromarray(sharp), mode)
    for row in rows:
        row[0] = [[x+round(u*(r-x)/sharp.shape[1]), y+round(v*(b-y)/sharp.shape[0])] for u,v in row[0]]
    return rows


def read_pair(image, cache=None):
    if cache and cache.exists():
        return json.loads(cache.read_text(encoding="utf8"))
    raw = {"RapidOCR": rapid(image), "Tesseract": tesseract(image)}
    if cache:
        cache.parent.mkdir(exist_ok=True, parents=True)
        cache.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf8")
    return raw


def sources(folder=None):
    for group, path in [("Original",ROOT/"data/artworks"), ("Generated",ROOT/"output/upload-proofs"),
                        ("Photo",Path(folder) if folder else ROOT.parent/"New folder")]:
        for file in sorted(path.iterdir()):
            if file.suffix.lower() in (".png",".jpg",".jpeg",".avif",".jxl",".webp"):
                yield group, file


def cache_key(data):
    return OUT / "raw" / (hashlib.sha256(data).hexdigest()+".json")


if __name__ == "__main__":
    for group, file in sources():
        data = file.read_bytes()
        im = decode_image(data)
        result = read_pair(im, cache_key(data))
        print(group, file.name, *(len(x) for x in result.values()), flush=True)
