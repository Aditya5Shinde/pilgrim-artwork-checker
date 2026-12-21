import csv
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import workflow as wf
from app import SAMPLES, create_app
from batch import export


class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.local = Path(temp.name)
        self.client = TestClient(create_app(self.local), headers={"x-review": "1"})
        self.logins = json.loads((self.local / "reviewers.json").read_text())

    def login(self, user):
        result = self.client.post("/api/login", json={"name": user, "password": self.logins[user]})
        self.assertEqual(result.status_code, 200)

    def upload(self, base=0, image="A02_v2"):
        data = {"code": "P2", "base": str(base)}
        if base:
            data["pack"] = "P-001"
        content = sorted(SAMPLES.glob(image + "*.png"))[0].read_bytes()
        return self.client.post("/api/upload", data=data, files={"file": ("renamed.png", content)})

    def decide(self, user, version=1, action="Approved", comment=""):
        self.login(user)
        return self.client.post(f"/api/packs/P-001/{version}/decision",
                                json={"action": action, "comment": comment})

    def packs(self):
        return self.client.get("/api/workspace").json()["packs"]

    def test_report(self):
        packs = self.packs()
        self.assertEqual(len(packs), 12)
        self.assertEqual([len(v["report"]["findings"]) for v in packs["A02"]], [1, 0])
        self.assertEqual([len(packs[f"A{i:02}"][0]["report"]["findings"]) for i in range(1,13)],
                         [0,1,1,2,1,2,3,0,1,3,2,0])
        with (Path(__file__).resolve().parents[1] / "output/check_results.csv").open(encoding="utf8", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 19)
        self.assertEqual(list(csv.DictReader(export().splitlines())), rows)
        for key in packs:
            self.assertEqual([r["error_type"] for r in rows if r["artwork"] == key],
                             [f["error_type"] for f in packs[key][0]["report"]["findings"]] or ["NONE"])

    def test_storage_mode_and_fail_closed_deployment(self):
        self.assertEqual(self.client.get("/api/health").json(), {"ok": True, "storage": "sqlite"})
        with patch.dict("os.environ", {"VERCEL": "1", "DATABASE_URL": ""}):
            with self.assertRaisesRegex(RuntimeError, "DATABASE_URL"):
                create_app()
            with self.assertRaisesRegex(RuntimeError, "DEMO_MODE"):
                create_app(test_profiles=True)

    def test_profile_switching_is_local_and_separate(self):
        app = create_app(self.local, test_profiles=True)
        c = TestClient(app, base_url="http://127.0.0.1:8002", client=("127.0.0.1", 12345),
                       headers={"x-review": "1"})
        route = "/api/test-profile"
        self.assertTrue(c.get("/api/workspace").json()["test_profiles"])
        self.assertEqual(c.post(route, json={"name": "invalid"}).status_code, 400)
        self.assertEqual(c.post(route, json={"name": "designer"}).status_code, 200)
        self.assertEqual(c.post(route, headers={"Host": "other.example"},
                                json={"name": "design"}).status_code, 403)
        remote = TestClient(app, base_url="http://127.0.0.1", client=("192.0.2.1", 12345))
        self.assertEqual(remote.get("/api/workspace").status_code, 403)
        self.assertEqual(self.client.post(route, json={"name": "designer"}).status_code, 404)
        self.assertEqual(self.client.post("/api/login", json={"name": "designer"}).status_code, 422)
        self.client.cookies.set("review", c.cookies["review_test"])
        self.assertIsNone(self.client.get("/api/workspace").json()["user"])
        art = next(SAMPLES.glob("A02_v2*")).read_bytes()
        result = c.post("/api/upload", data={"code": "P2"}, files={"file": ("test.png", art)})
        pack = result.json()["pack"]
        endpoint = f"/api/packs/{pack}/1/decision"
        self.assertEqual(c.post(endpoint, json={"action": "Approved"}).status_code, 409)
        for role in ("design", "brand", "regulatory", "quality", "vendor"):
            self.assertEqual(c.post(route, json={"name": role}).json()["name"], role)
            self.assertEqual(c.post(endpoint, json={"action": "Approved"}).status_code, 200)
        item = c.get("/api/workspace").json()["packs"][pack][0]
        self.assertEqual(item["status"], "Ready to print")
        c.post("/api/logout")
        # Demo visitors can see shared uploads before opening the upload dialog.
        public = c.get("/api/workspace").json()
        self.assertIsNone(public["user"])
        self.assertIn(pack, public["packs"])
        self.assertEqual(c.get(f"/api/packs/{pack}/1/image").content, art)
        self.assertEqual(c.post(endpoint, json={"action": "Approved"}).status_code, 401)

    def test_delete_and_restore_upload(self):
        endpoint = "/api/packs/P-001/visibility"
        payload = dict(action="Deleted", version=1, decisions=0, changes=0)
        self.assertEqual(self.client.post(endpoint, json=payload).status_code, 401)
        self.login("designer")
        self.assertEqual(self.client.post("/api/packs/A01/visibility", json=payload).status_code, 403)
        self.upload(image="A02_R").raise_for_status()
        self.decide("design", action="Rejected", comment="Fix MRP").raise_for_status()
        self.assertEqual(self.client.post(endpoint, json=payload).status_code, 403)
        self.login("designer")
        self.assertEqual(self.client.post(endpoint, json=payload).status_code, 409)
        self.upload(1).raise_for_status()
        self.assertEqual(self.client.post(endpoint, json=payload).status_code, 409)
        payload["version"] = 2
        self.client.post(endpoint, json=payload).raise_for_status()
        self.assertEqual(self.client.post(endpoint, json=payload).status_code, 409)
        self.assertNotIn("P-001", self.packs())
        self.assertEqual(self.client.get("/api/packs/P-001/1/report").status_code, 404)
        self.assertEqual(self.client.get("/api/packs/P-001/2/image").status_code, 404)
        self.assertEqual(self.upload(2).status_code, 404)
        self.assertEqual(self.upload().json()["pack"], "P-002")
        self.assertEqual(self.decide("design", 2).status_code, 409)
        self.assertFalse(self.client.get("/api/workspace").json()["deleted"])
        restore = dict(payload, action="Restored", changes=1)
        self.assertEqual(self.client.post(endpoint, json=restore).status_code, 403)
        self.login("designer")
        self.assertEqual(self.client.get("/api/workspace").json()["deleted"][0]["pack"], "P-001")
        self.client.post(endpoint, json=restore).raise_for_status()
        self.assertEqual(self.client.post(endpoint, json=payload).status_code, 409)
        old, latest = self.packs()["P-001"]
        self.assertEqual(old["decisions"][0]["comment"], "Fix MRP")
        self.assertEqual(latest["waiting"], "Design lead")
        self.assertEqual([e["action"] for e in latest["changes"]], ["Deleted", "Restored"])
        self.decide("design", 2).raise_for_status()

    def test_limit_and_private_files(self):
        self.login("designer")
        r = self.client.post("/api/upload", data={"code":"P2"},
                             files={"file":("large.png", b"0" * (4 * 1024 * 1024 + 1))})
        self.assertEqual(r.status_code, 413)
        for filename in ["/.env", "/local/hosting.env", "/local/hosted-reviewers.json"]:
            self.assertEqual(self.client.get(filename).status_code, 404)

    def test_workflow(self):
        self.assertEqual(self.upload().status_code, 401)
        self.login("designer")
        self.assertEqual(self.upload(image="A02_R").status_code, 201)
        self.assertEqual(self.decide("brand").status_code, 409)
        self.assertEqual(self.decide("design").status_code, 200)
        self.assertEqual(self.decide("design").status_code, 409)
        self.assertEqual(self.decide("brand", 1, "Rejected", "  ").status_code, 409)
        self.assertEqual(self.decide("brand", 1, "Rejected", "Fix MRP").status_code, 200)
        self.login("designer")
        self.assertEqual(self.upload(1).status_code, 201)
        self.assertEqual(self.upload(1).status_code, 409)
        self.assertEqual(self.decide("design", 1).status_code, 409)
        self.assertEqual(self.decide("quality", 2).status_code, 409)
        for role in ["design","brand","regulatory","quality","vendor"]:
            self.assertEqual(self.decide(role, 2).status_code, 200)
        old, new = self.packs()["P-001"]
        self.assertEqual(old["decisions"][-1]["comment"], "Fix MRP")
        self.assertTrue(all(d["seconds"] >= 0 for d in new["decisions"]))
        self.assertEqual(new["status"], "Ready to print")
        self.assertIn("NONE", self.client.get("/api/packs/P-001/2/report").text)
        self.assertEqual(self.upload(2).status_code, 201)
        self.assertEqual(self.packs()["P-001"][1]["status"], "Superseded")
        self.client.post("/api/logout")
        self.assertNotIn("P-001", self.packs())
        self.assertEqual(self.client.get("/api/packs/P-001/1/image").status_code, 404)

    def test_uploader_and_bad_file(self):
        self.login("design")
        r = self.client.post("/api/upload", data={"code": "P2"}, files={"file": ("x.png", b"bad")})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(self.upload().status_code, 201)
        self.assertEqual(self.decide("design").status_code, 409)

    def test_tamper(self):
        with wf.transaction(self.local / "review.sqlite3") as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE events SET body='{}' WHERE id=1")
            db.execute("DROP TRIGGER no_edit")
            db.execute("UPDATE events SET body='{}' WHERE id=1")
        self.assertEqual(self.client.get("/api/workspace").status_code, 503)
