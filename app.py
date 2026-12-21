"""One FastAPI service for the web workspace, uploads, decisions and CSV exports."""
import hashlib
import hmac
import io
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
import guidelines as guides
from tuned_ocr import transcript
from verification import verify
from checker import PRODUCTS, decode, inspect_pack, report_csv
from claims import ClaimReviewer, setting

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
SAMPLES = ROOT / "data" / "artworks"
LIMIT = 4 * 1024 * 1024


def read_upload(file: UploadFile):
    content = file.file.read(LIMIT + 1)
    if len(content) > LIMIT:
        raise HTTPException(413, "Maximum file size is 4 MB.")
    return content


class Profile(BaseModel):
    name: str


class Login(Profile):
    password: str = Field(max_length=150)


class Decision(BaseModel):
    action: Literal["Approved", "Rejected"]
    comment: str = Field(default="", max_length=1200)


class VisibilityChange(BaseModel):
    action: Literal["Deleted", "Restored"]
    version: int = Field(ge=1)
    decisions: int = Field(ge=0)
    changes: int = Field(ge=0)


class ProductRemoval(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    base: int = Field(ge=1)


def private_file(path, value):
    if not path.exists():
        with path.open("x", encoding="utf8") as out:
            out.write(value)
        path.chmod(0o600)
    return path.read_text(encoding="utf8")


def create_test_app():
    """Explicit loopback-only entry point for trying the approval workflow."""
    return create_app(test_profiles=True)


def create_app(folder=None, *, test_profiles=False):
    # A folder override keeps tests isolated even when cloud secrets are set.
    hosted = not folder and bool(setting("DATABASE_URL") or os.environ.get("VERCEL"))
    hosted_demo = hosted and setting("DEMO_MODE") == "1"
    if hosted and test_profiles:
        raise RuntimeError("Use DEMO_MODE=1 for hosted profiles.")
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
    test_profiles = test_profiles or hosted_demo
    key = secret.encode()
    if hosted_demo:
        key = hmac.digest(key, b"pilgrim-hosted-demo-v1", "sha256")

    def connect(*, write=True, initialize=False):
        return wf.transaction(path, write=write, initialize=initialize, demo=hosted_demo)

    reviewer = ClaimReviewer(path, key) if setting("GEMINI_API_KEY") else None
    cookie = "review_test" if test_profiles else "review"
    sessions = URLSafeTimedSerializer(key, salt="test-profiles" if test_profiles else "review-login")
    passwords = json.loads(credentials)
    if (set(passwords) != set(wf.USERS) or len(set(passwords.values())) != len(wf.USERS)
            or any(len(pw) < 12 for pw in passwords.values())):
        raise RuntimeError("Configure one strong password per role.")
    readings = json.loads((ROOT / "data/readings.json").read_text(encoding="utf8"))
    if not hosted:
        with closing(sqlite3.connect(path)) as db:
            wf.schema(db)
    with connect(initialize=True) as db:
        guides.initialize(db, key)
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
        if test_profiles and not hosted_demo and (
            not request.client or request.client.host not in ("127.0.0.1", "::1")
            or request.url.hostname not in ("127.0.0.1", "localhost", "::1")
            or "x-forwarded-for" in request.headers or "forwarded" in request.headers
        ):
            return JSONResponse({"detail": "Test profiles require a local connection."}, status_code=403)
        if request.method == "POST":
            if request.headers.get("x-review") != "1":
                return JSONResponse({"detail": "Missing request header."}, status_code=403)
            extra = LIMIT + 128000 if request.url.path.startswith("/api/guidelines/") else 0
            if int(request.headers.get("content-length") or 0) > LIMIT + 65536 + extra:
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
            name = sessions.loads(request.cookies.get(cookie, ""), max_age=8*3600)
            return name if name in wf.USERS else None
        except BadSignature:
            return None

    def require_user(request: Request):
        name = identity(request)
        if not name:
            raise HTTPException(401, "Sign in to continue.")
        return name

    def visible(name, deleted=None):
        with connect(write=False) as db:
            events = wf.history(db, key)
        # Shared demos are public. Private deployments keep guest access sample-only.
        if not name and not test_profiles:
            events = [e for e in events if e["actor"] == "Sample import"]
        active = {}
        for pack, versions in wf.replay(events).items():
            last = versions[-1]
            if not last.get("deleted"):
                active[pack] = versions
            elif deleted is not None and name == versions[0]["actor"]:
                product = last["report"].get("product") or {}
                deleted.append(dict(pack=pack, name=product.get("product_name", "Unmatched artwork"),
                                    version=len(versions), decisions=len(last["decisions"]),
                                    changes=len(last["changes"]), at=last["changes"][-1]["at"]))
        return active

    def version(pack, number, name):
        versions = visible(name).get(pack, [])
        if not 1 <= number <= len(versions):
            raise HTTPException(404, "Unknown version.")
        return versions[number-1]

    @api.get("/api/health")
    def health():
        with connect(write=False) as db:
            wf.history(db, key)
            guides.history(db, key)
        return {"ok": True, "storage": "postgres" if hosted else "sqlite"}

    @api.get("/")
    def index():
        return FileResponse(WEB / "index.html")

    def sign_in(name, response, request):
        response.set_cookie(cookie, sessions.dumps(name), httponly=True, samesite="strict",
                            secure=hosted or request.url.scheme == "https" or setting("SECURE_COOKIE") == "1",
                            max_age=8*3600)
        return {"name": name}

    if test_profiles:
        @api.post("/api/test-profile")
        def switch_profile(body: Profile, response: Response, request: Request):
            if body.name not in wf.USERS:
                raise HTTPException(400, "Choose a listed demo profile.")
            return sign_in(body.name, response, request)
    else:
        @api.post("/api/login")
        def login(body: Login, response: Response, request: Request):
            if body.name not in passwords or not hmac.compare_digest(
                    passwords[body.name].encode(), body.password.encode()):
                raise HTTPException(401, "Check your reviewer name and password.")
            return sign_in(body.name, response, request)

    @api.post("/api/logout")
    def logout(response: Response):
        response.delete_cookie(cookie)
        return {"signed_out": True}

    @api.get("/api/workspace")
    def workspace(request: Request):
        name = identity(request)
        deleted = []
        packs = visible(name, deleted)
        for versions in packs.values():
            for v in versions:
                report = v["report"]
                if "ocr" not in report and v["digest"] in readings:
                    report["ocr"] = transcript(readings[v["digest"]])
        with connect(write=False) as db:
            history = guides.history(db, key)
        if not name and not test_profiles:
            history = history[:1]
        return dict(user=name, users=wf.USERS, test_profiles=test_profiles,
                    gemini_enabled=reviewer is not None,
                    steps=wf.STEPS, products=PRODUCTS, packs=packs,
                    guidelines=history, standard=guides.BASE, deleted=deleted,
                    custom_owners=guides.custom_owners(history))

    @api.post("/api/products/remove")
    def remove_product(body: ProductRemoval, actor: str = Depends(require_user)):
        with connect() as db:
            try:
                saved = guides.remove_product(db, key, actor, body.code, body.base)
            except PermissionError as exc:
                raise HTTPException(403, str(exc)) from exc
            return {"version": saved["version"]}

    @api.post("/api/packs/{pack}/visibility")
    def visibility(pack: str, body: VisibilityChange, actor: str = Depends(require_user)):
        with connect() as db:
            try:
                return wf.change_visibility(db, key, pack, actor, body.action, body.version,
                                            body.decisions, body.changes)
            except PermissionError as exc:
                raise HTTPException(403, str(exc)) from exc

    @api.post("/api/guidelines/{operation}")
    def guidelines(operation: Literal["preview", "activate"], parent: int = Form(),
                   title: str = Form(""), master: UploadFile | None = File(None),
                   checklist: UploadFile | None = File(None),
                   rules: UploadFile | None = File(None), replace_master: bool = Form(False),
                   replace_rules: bool = Form(False), token: str = Form(""),
                   actor: str = Depends(require_user)):
        files = (("master", master), ("checklist", checklist), ("rules", rules))
        uploads = [(kind, file.filename, read_upload(file))
                   for kind, file in files if file and file.filename]
        with connect(write=False) as db:
            versions = guides.history(db, key)
        try:
            draft = guides.preview(versions, actor, parent, title, uploads, replace_master, replace_rules)
        except Exception as exc:
            if isinstance(exc, ValueError) and not isinstance(exc, UnicodeError):
                raise HTTPException(422, str(exc)) from exc
            raise HTTPException(422, "Cannot read this file. Use UTF-8 text or a valid Excel workbook.") from exc
        signature = guides.token(key, draft)
        if operation == "preview":
            return dict(draft=draft, token=signature)
        if not hmac.compare_digest(token.encode(), signature.encode()):
            raise wf.Conflict("Files or versions changed. Preview again before activating.")
        with connect() as db:
            if len(guides.history(db, key)) != len(versions):
                raise wf.Conflict("A newer version is available. Preview again.")
            return guides.save(db, key, draft)

    @api.get("/api/packs/{pack}/{number}/image")
    def image(pack: str, number: int, request: Request):
        digest = version(pack, number, identity(request))["digest"]
        with connect(write=False) as db:
            row = db.execute("SELECT content FROM images WHERE digest=?", (digest,)).fetchone()
        if not row or hashlib.sha256(row[0]).hexdigest() != digest:
            raise wf.IntegrityError()
        content = row[0]
        if content.startswith(b"\xff\xd8"):
            return Response(content, media_type="image/jpeg")
        if not content.startswith(b"\x89PNG"):
            preview = io.BytesIO()
            decode(content).save(preview, format="PNG")
            content = preview.getvalue()
        return Response(content, media_type="image/png")

    @api.get("/api/packs/{pack}/{number}/report")
    def report(pack: str, number: int, request: Request):
        v = version(pack, number, identity(request))
        snapshot = {"guideline_version": 1, **v["report"]}
        return Response(report_csv([(pack, snapshot)]), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{pack}_v{number}.csv"'})

    @api.post("/api/upload", status_code=201)
    def upload(file: UploadFile = File(), code: str = Form(), pack: str = Form(""),
               base: int = Form(0), guideline_version: int | None = Form(None),
               actor: str = Depends(require_user)):
        with connect(write=False) as db:
            versions = guides.history(db, key)
        try:
            guide = guides.select(versions, len(versions) if guideline_version is None else guideline_version)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if code != "_unmatched" and code not in guide["products"]:
            raise HTTPException(400, "Choose a product in this guideline version.")
        # Reject stale revisions before spending OCR time or a Gemini request.
        # wf.upload checks again in the write transaction to handle racing uploads.
        versions = visible(actor).get(pack) if pack else []
        if versions is None:
            raise HTTPException(404, "Unknown artwork.")
        wf.check_revision(versions, base, code)
        data = read_upload(file)
        try:
            image = decode(data)
            rows = readings.get(hashlib.sha256(data).hexdigest())
            result = verify(image, rows, code, guide, reviewer)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        with connect() as db:
            return wf.upload(db, key, actor, data, result, pack or None, base)

    @api.post("/api/packs/{pack}/{number}/decision")
    def decision(pack: str, number: int, body: Decision, actor: str = Depends(require_user)):
        with connect() as db:
            return wf.decide(db, key, pack, number, actor, body.action, body.comment)

    return api
