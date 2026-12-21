import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from fastapi.testclient import TestClient
from openpyxl import Workbook

from app import SAMPLES, create_app
import workflow
from verification import check_phrases


class PhraseTests(unittest.TestCase):
    def test_allow_line_wraps_within_a_panel_only(self):
        lines = [{"text": "Apply to", "panel": "Front"}, {"text": "skin", "panel": "Front"},
                 {"text": "avoid eyes", "panel": "Back"}]
        checks = [{"kind": "require", "text": "Apply to skin"},
                  {"kind": "forbid", "text": "skin avoid"}]
        flag = Mock()
        check_phrases(lines, checks, True, flag)
        flag.assert_not_called()
        check_phrases(lines, checks, False, flag)
        flag.assert_called_once()
        self.assertEqual(flag.call_args.args[:2], ("FORBIDDEN_TEXT", "G2"))


class GuidelineTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.client = TestClient(create_app(self.path), headers={"x-review": "1"})
        pw = json.loads((self.path / "reviewers.json").read_text())["designer"]
        self.client.post("/api/login", json={"name": "designer", "password": pw}).raise_for_status()
        self.art = next(SAMPLES.glob("A01_*")).read_bytes()

    def guides(self):
        return self.client.get("/api/workspace").json()["guidelines"]

    def submit(self, files, parent=1, token=None, **params):
        action = "preview" if token is None else "activate"
        return self.client.post("/api/guidelines/" + action, files=files,
                                data=dict(parent=parent, token=token or "", **params))

    def activate(self, files, **params):
        preview = self.submit(files, **params)
        self.assertEqual(preview.status_code, 200, preview.text[:150])
        response = self.submit(files, token=preview.json()["token"], **params)
        self.assertEqual(response.status_code, 200, response.text[:150])
        return response.json()

    def upload(self, version, code="P1", **params):
        return self.client.post("/api/upload",
                                data=dict(code=code, guideline_version=version, **params),
                                files={"file": ("a.png", self.art)})

    def test_excel_and_markdown_preview_and_version_pinning(self):
        book = Workbook()
        book.active.append(["SKU", "MRP (INR)", "Unused"])
        book.active.append(["P1", 999, "N/A"])
        stream = io.BytesIO()
        book.save(stream)
        files = {"master": ("products.xlsx", stream.getvalue()),
                 "rules": ("rules.md", b"# Label\n- Require: Aqua\n- Forbid: Glycerin\n- Check logo placement")}
        result = self.submit(files).json()
        self.assertEqual(len(self.guides()), 1)
        self.assertEqual(result["draft"]["updated"], ["P1"])
        self.assertEqual(result["draft"]["files"][0]["ignored"], ["Unused"])
        self.assertEqual(self.submit(files, token="").status_code, 409)
        self.assertEqual(self.submit(files, token=result["token"], title="altered").status_code, 409)
        self.assertEqual(self.submit(files, token=result["token"]).status_code, 200)
        self.assertEqual(self.submit(files, token=result["token"]).status_code, 409)
        self.assertEqual(self.upload(1).json()["report"]["findings"], [])
        report = self.upload(2).json()["report"]
        self.assertEqual([f["error_type"] for f in report["findings"]],
                         ["MRP_MISMATCH", "FORBIDDEN_TEXT", "MANUAL_REVIEW"])
        self.assertEqual(report["product"]["mrp_inr"], "999")
        self.assertIn("Guidelines v2", self.client.get("/api/packs/P-002/1/report").text)
        version = self.activate({"rules": ("new.md", b"Require: Missing phrase")}, parent=2,
                                replace_rules=True)
        self.assertEqual(version["products"], self.guides()[1]["products"])
        self.assertEqual(len(version["checks"]), 1)
        self.assertEqual(self.upload(3).json()["report"]["findings"][-1]["error_type"],
                         "REQUIRED_TEXT_UNCONFIRMED")
        self.assertEqual(self.client.get("/api/workspace").json()["packs"]["P-002"][0]["report"], report)
        self.client.post("/api/logout")
        self.assertEqual(len(self.guides()), 1)
        self.assertEqual(self.submit(files).status_code, 401)

    def test_new_master_and_unmatched_revision(self):
        files = {"master": ("data.csv", b"SKU,Name,Net Qty,MRP,Ingredients\nABC,Test,20ml,100,Aqua;Oil")}
        item = self.activate(files, replace_master=True)
        self.assertEqual(set(item["products"]), {"ABC"})
        self.assertEqual(item["products"]["ABC"]["net_quantity"], "20 ml")
        self.assertEqual(self.upload(2).status_code, 400)
        self.assertEqual(self.upload(1, "ABC").status_code, 400)
        self.assertEqual(self.upload(0).status_code, 400)
        rec = self.upload(1, "_unmatched").json()
        self.assertIsNone(rec["report"]["product"])
        self.assertEqual(self.upload(2, "ABC", pack=rec["pack"], base=1).status_code, 201)
        self.assertEqual(self.upload(1, "P1", pack=rec["pack"], base=2).status_code, 409)

    def test_delete_custom_product_preserves_existing_reviews(self):
        files = {"master": ("new.csv", b"SKU,Name,Net Qty,MRP,Ingredients\nABC,Test,20ml,100,Aqua;Oil")}
        self.activate(files)
        self.activate({"rules": ("extra.md", b"Require: Sample")}, parent=2)
        before = self.upload(3, "ABC").json()
        workspace = lambda: self.client.get("/api/workspace").json()
        self.assertEqual(workspace()["custom_owners"], {"ABC": "designer"})
        endpoint = "/api/products/remove"
        self.assertEqual(self.client.post(endpoint, json={"code":"P1","base":3}).status_code, 403)
        self.assertEqual(self.client.post(endpoint, json={"code":"ABC","base":2}).status_code, 409)
        body = {"code":"ABC","base":3}
        self.client.post("/api/logout")
        self.assertEqual(self.client.post(endpoint, json=body).status_code, 401)
        passwords = json.loads((self.path / "reviewers.json").read_text())
        for actor, status in (("design",403), ("designer",200)):
            self.client.post("/api/login", json={"name":actor,"password":passwords[actor]}).raise_for_status()
            self.assertEqual(self.client.post(endpoint, json=body).status_code, status)
        state = workspace()
        self.assertEqual(state["custom_owners"], {})
        self.assertEqual(state["guidelines"][-1]["removed"], ["ABC"])
        self.assertEqual(state["guidelines"][-1]["checks"], state["guidelines"][-2]["checks"])
        self.assertIn("ABC", state["guidelines"][-2]["products"])
        self.assertEqual(state["packs"][before["pack"]][0]["report"], before["report"])
        self.assertEqual(self.upload(4, "ABC").status_code, 400)

    def test_combo_checklist_and_markdown(self):
        book = Workbook()
        book.active.append(["Action", "Text", "Notes"])
        book.active.append(["Forbid", "Aqua"])
        book.active.append(["Require", "Test", "Only if using the new label"])
        file = io.BytesIO()
        book.save(file)
        guide = self.activate({"checklist": ("labels.xlsx", file.getvalue()),
                               "rules": ("rules.md", b"Require: Glycerin"),
                               "master": ("prices.csv", b"SKU,MRP\nP1,649")}, replace_rules=True)
        self.assertEqual([c["kind"] for c in guide["checks"]], ["forbid", "review", "require"])
        self.assertIn("Only if", guide["checks"][1]["text"])

    def test_bad_files_and_tampering(self):
        for name, content in [("a.xlsx", b"bad"), ("x.csv", b"sku,mrp\nP1,10\nP1,11"),
                              ("x.csv", b"SKU,mrp,mrp_inr\nP1,1,2"), ("x.csv", b"sku,mrp\nP1,-1"),
                              ("x.csv", b"sku,net_qty\nX1,30")]:
            with self.subTest(name=name, content=content):
                self.assertEqual(self.submit({"master": (name, content)}).status_code, 422)
        self.assertEqual(self.submit({"rules": ("empty.md", b"")}).status_code, 422)
        self.assertEqual(len(self.guides()), 1)
        with workflow.transaction(self.path/"review.sqlite3") as db:
            db.execute("UPDATE guidelines SET body='{}' WHERE id=1")
        self.assertEqual(self.client.get("/api/workspace").status_code, 503)
