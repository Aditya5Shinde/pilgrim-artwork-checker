"""Run only against the disposable database created by postgres-smoke.cjs."""
import os
import json
import secrets
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path.cwd()))
from fastapi.testclient import TestClient
from psycopg.errors import RaiseException

from app import SAMPLES, create_app
from claims import ClaimReviewer
from tests.test_claims import answer
import workflow as wf

passwords = {u: secrets.token_hex(20) for u in wf.USERS}
url = "postgresql://postgres@127.0.0.1:55473/postgres?sslmode=disable"
os.environ.update(DATABASE_URL=url, APP_SECRET=secrets.token_hex(32),
                  REVIEW_USERS=json.dumps(passwords), VERCEL="1",DEMO_MODE="0",GEMINI_API_KEY="")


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

os.environ['DEMO_MODE']='1'
demo = TestClient(create_app(),base_url='https://testserver',headers={'x-review':'1'})
assert demo.get('/api/workspace').json()['test_profiles']
for who in wf.USERS:
    demo.post('/api/test-profile',json={'name':who}).raise_for_status()
    ws=demo.get('/api/workspace').json()
    assert ws['user']==who and len(ws['packs'])==12 and pack not in ws['packs'] and len(ws['guidelines'])==1
assert demo.get(route+'image').status_code==404
demo.post('/api/test-profile',json={'name':'designer'}).raise_for_status()
uploaded=demo.post('/api/upload', data={'code':'P2'},files={'file':('test.png',sample)}).json()
guest=TestClient(create_app(),base_url='https://testserver')
assert uploaded['pack'] in guest.get('/api/workspace').json()['packs']
visibility=f"/api/packs/{uploaded['pack']}/visibility"
payload=dict(version=1,decisions=0,changes=0,action='Deleted')
demo.post(visibility,json=payload).raise_for_status()
assert uploaded['pack'] not in guest.get('/api/workspace').json()['packs']
assert demo.get('/api/workspace').json()['deleted'][0]['name']
demo.post(visibility,json=dict(payload,changes=1,action='Restored')).raise_for_status()
assert guest.get(route+'image').content==sample
print("PASS: shared guest queue and reversible upload deletion across PostgreSQL sessions")
os.environ['DEMO_MODE']='0'
private=TestClient(create_app(),base_url='https://testserver',headers={'x-review':'1'})
private.cookies.update(demo.cookies)
assert not private.get('/api/workspace').json()['user']
assert pack in client('designer').get('/api/workspace').json()['packs']
print("PASS: separate database schemas and sessions, six demo profiles and private records isolated")

with patch.dict(os.environ, {"GEMINI_API_KEY": "dummy"}), patch("claims.httpx.post", return_value=answer(claim1="REVIEW")) as post:
    for i in range(10):
        assert ClaimReviewer(url, b"demo")([str(i)], ["approved"])[1] == "live"
    assert ClaimReviewer(url, b"demo")(["0"], ["approved"])[1] == "cache"
    assert ClaimReviewer(url, b"private")(["0"], ["approved"])[1] == "limit"
    assert post.call_count == 10
print("PASS: shared PostgreSQL request budget and separate verdict caches")
