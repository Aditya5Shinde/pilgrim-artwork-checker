"""Run only against the disposable database created by postgres-smoke.cjs."""
import os
import json
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from psycopg.errors import RaiseException

from app import create_app
from batch import SAMPLES
import workflow as wf

passwords = {u: secrets.token_hex(20) for u in wf.USERS}
url = "postgresql://postgres@127.0.0.1:55473/postgres?sslmode=disable"
os.environ.update(DATABASE_URL=url, APP_SECRET=secrets.token_hex(32),
                  REVIEW_USERS=json.dumps(passwords), VERCEL="1")


def client(user):
    c = TestClient(create_app(), base_url="https://testserver", headers={"x-review":"1"})
    assert c.get("/api/health").json()["storage"] == "postgres"
    assert c.post("/api/login", json={"name":user, "password":passwords[user]}).status_code == 200
    return c


c = client("designer")
info = c.get("/api/workspace").json()
assert len(info["packs"]) == 12
assert info["test_profiles"] is False
assert c.post("/api/test-profile", json={"name":"design"}).status_code == 404
assert c.post("/api/login", json={"name":"design"}).status_code == 422
files = {"rules": ("extra.md", b"Require: Rosemary")}
preview = c.post("/api/guidelines/preview", data={"parent":1}, files=files)
preview.raise_for_status()
activated = c.post("/api/guidelines/activate", files=files,
                   data={"parent":1, "token":preview.json()["token"]})
assert activated.json()["version"] == 2
c = client("designer")
assert len(c.get("/api/workspace").json()["guidelines"]) == 2
sample = next(SAMPLES.glob("A02_v2*")).read_bytes()
upload = c.post("/api/upload", data={"code":"P2"}, files={"file":("demo.png",sample)})
assert upload.status_code == 201, upload.text
assert upload.json()["report"]["guideline_version"] == 2
pack = upload.json()["pack"]
route = f"/api/packs/{pack}/1/"
assert c.get(route+"image").content == sample
for actor in ["design", "brand", "regulatory", "quality", "vendor"]:
    c = client(actor)
    result = c.post(route+"decision", json={"action":"Approved"})
    assert result.status_code == 200, result.text
assert client("designer").get("/api/workspace").json()["packs"][pack][-1]["status"] == "Ready to print"
try:
    with wf.transaction(url) as db:
        db.execute("UPDATE events SET body='changed' WHERE id=1")
except RaiseException:
    pass
else:
    raise AssertionError("Missing edit protection")
print("PASS: PostgreSQL upload, file round trip, five roles across app restarts, immutable history")
