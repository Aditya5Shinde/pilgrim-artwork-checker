"""One FastAPI service for the web workspace, uploads, decisions and CSV exports."""
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from itsdangerous import BadSignature, URLSafeTimedSerializer
from pydantic import BaseModel, Field

import workflow as wf
from batch import OUTPUT, SAMPLES
from checker import PRODUCTS, decode, inspect_pack, report_csv, scan
from claims import assess, setting

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
LIMIT = 4 * 1024 * 1024


class Login(BaseModel):
    name: str
    password: str = Field(max_length=150)


class Decision(BaseModel):
    action: Literal["Approved", "Rejected"]
    comment: str = Field(default="", max_length=1200)


def private_file(path, value):
    if not path.exists():
        with path.open("x", encoding="utf8") as out:
            out.write(value)
        path.chmod(0o600)
    return path.read_text(encoding="utf8")


def create_app(folder=None):
    # A folder override keeps tests isolated even when cloud secrets are set.
    hosted = not folder and bool(setting("DATABASE_URL") or os.environ.get("VERCEL"))
    if hosted:
        path, secret, credentials = (setting(k) for k in ("DATABASE_URL", "APP_SECRET", "REVIEW_USERS"))
        if not path.startswith(("postgresql://", "postgres://")) or len(secret) < 32 or not credentials:
            raise RuntimeError("Set DATABASE_URL, APP_SECRET and REVIEW_USERS before hosting.")
    else:
        local = Path(folder or os.environ.get("APP_DATA", ROOT / "local"))
        local.mkdir(parents=True, exist_ok=True)
        path = local / "review.sqlite3"
        secret = (not folder and setting("APP_SECRET")) or private_file(local / "signing.key", secrets.token_hex(32))
        credentials = (not folder and setting("REVIEW_USERS")) or private_file(local / "reviewers.json",
            json.dumps({name: secrets.token_urlsafe(16) for name in wf.USERS}, indent=2))
    key = secret.encode()
    sessions = URLSafeTimedSerializer(key, salt="review-login")
    passwords = json.loads(credentials)
    if (set(passwords) != set(wf.USERS) or len(set(passwords.values())) != len(wf.USERS)
            or any(len(pw) < 12 for pw in passwords.values())):
        raise RuntimeError("Configure one strong password per role.")
    readings = json.loads((OUTPUT / "readings.json").read_text(encoding="utf8"))
    if not hosted:
        with closing(sqlite3.connect(path)) as db:
            wf.schema(db)
    with wf.transaction(path, initialize=True) as db:
        if not wf.history(db, key):
            for file in sorted(SAMPLES.glob("*.png")):
                data = file.read_bytes()
                rows = readings[hashlib.sha256(data).hexdigest()]
                report = inspect_pack(decode(data), rows)
                wf.upload(db, key, "Sample import", data, report,
                          file.stem.split("_")[0], int("_v2_" in file.stem))

    api = FastAPI(title="Pilgrim artwork review")
    api.mount("/web", StaticFiles(directory=WEB), name="web")

    @api.middleware("http")
    async def protect(request: Request, call_next):
        if request.method == "POST":
            if request.headers.get("x-review") != "1":
                return JSONResponse({"detail": "Missing request header."}, status_code=403)
            if int(request.headers.get("content-length") or 0) > LIMIT + 65536:
                return JSONResponse({"detail": "Maximum file size is 4 MB."}, status_code=413)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"
        return response

    @api.exception_handler(wf.Conflict)
    async def conflict(request, error):
        return JSONResponse({"detail": str(error)}, status_code=409)

    @api.exception_handler(wf.IntegrityError)
    async def integrity(request, error):
        return JSONResponse({"detail": "Integrity check failed. Review is locked."}, status_code=503)

    def identity(request: Request):
        try:
            name = sessions.loads(request.cookies.get("review", ""), max_age=8*3600)
            return name if name in wf.USERS else None
        except BadSignature:
            return None

    def require_user(request: Request):
        name = identity(request)
        if not name:
            raise HTTPException(401, "Sign in to continue.")
        return name

    def visible(name):
        with wf.transaction(path, write=False) as db:
            events = wf.history(db, key)
        # Public visitors see only the mock files, never reviewer notes or uploads.
        return wf.replay(events if name else [e for e in events if e["actor"] == "Sample import"])

    def version(pack, number, name):
        versions = visible(name).get(pack, [])
        if not 1 <= number <= len(versions):
            raise HTTPException(404, "Unknown version.")
        return versions[number-1]

    @api.get("/api/health")
    def health():
        with wf.transaction(path, write=False) as db:
            wf.history(db, key)
        return {"ok": True, "storage": "postgres" if hosted else "sqlite"}

    @api.get("/")
    def index():
        return FileResponse(WEB / "index.html")

    @api.post("/api/login")
    def login(body: Login, response: Response, request: Request):
        if body.name not in passwords or not hmac.compare_digest(
                passwords[body.name].encode(), body.password.encode()):
            raise HTTPException(401, "Check your reviewer name and password.")
        response.set_cookie("review", sessions.dumps(body.name), httponly=True, samesite="strict",
                            secure=hosted or request.url.scheme == "https" or setting("SECURE_COOKIE") == "1",
                            max_age=8*3600)
        return {"name": body.name}

    @api.post("/api/logout")
    def logout(response: Response):
        response.delete_cookie("review")
        return {"signed_out": True}

    @api.get("/api/workspace")
    def workspace(request: Request):
        name = identity(request)
        return dict(user=name, users=wf.USERS, steps=wf.STEPS, products=PRODUCTS, packs=visible(name))

    @api.get("/api/packs/{pack}/{number}/image")
    def image(pack: str, number: int, request: Request):
        digest = version(pack, number, identity(request))["digest"]
        with wf.transaction(path, write=False) as db:
            row = db.execute("SELECT content FROM images WHERE digest=?", (digest,)).fetchone()
        if not row or hashlib.sha256(row[0]).hexdigest() != digest:
            raise wf.IntegrityError()
        mime = "image/png" if row[0].startswith(b"\x89PNG") else "image/jpeg"
        return Response(row[0], media_type=mime)

    @api.get("/api/packs/{pack}/{number}/report")
    def report(pack: str, number: int, request: Request):
        v = version(pack, number, identity(request))
        return Response(report_csv([(pack, v["report"])]), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{pack}_v{number}.csv"'})

    @api.post("/api/upload", status_code=201)
    def upload(file: UploadFile = File(), code: str = Form(), pack: str = Form(""),
               base: int = Form(0), actor: str = Depends(require_user)):
        if code not in PRODUCTS:
            raise HTTPException(400, "Select a product.")
        if pack and pack not in visible(actor):
            raise HTTPException(404, "Unknown artwork.")
        data = file.file.read(LIMIT+1)
        if len(data) > LIMIT:
            raise HTTPException(413, "Maximum file size is 4 MB.")
        try:
            image = decode(data)
            rows = readings.get(hashlib.sha256(data).hexdigest()) or scan(image)
            result = inspect_pack(image, rows, code, semantic=assess)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        with wf.transaction(path) as db:
            return wf.upload(db, key, actor, data, result, pack or None, base)

    @api.post("/api/packs/{pack}/{number}/decision")
    def decision(pack: str, number: int, body: Decision, actor: str = Depends(require_user)):
        with wf.transaction(path) as db:
            return wf.decide(db, key, pack, number, actor, body.action, body.comment)

    return api
