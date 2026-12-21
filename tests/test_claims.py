"""Quota, cache and failure tests. All Google calls here use a mock transport."""
import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app import SAMPLES, create_app
from claims import DAY_CAP, MINUTE_CAP, WINDOW, ClaimReviewer
from database import transaction


def answer(**values):
    return httpx.Response(200, json={"candidates": [
        {"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(values)}]}}
    ]})


class BudgetTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.path = self.folder / "review.sqlite3"
        self.enterContext(patch.dict("os.environ", {"GEMINI_API_KEY": "dummy"}))
        self.post = self.enterContext(patch("claims.httpx.post", return_value=answer(claim1="DIFFERENT")))
        self.review = ClaimReviewer(self.path, b"demo")

    def test_batched_and_scoped_cache(self):
        texts = ["Boosts glow", "Treats a condition", "A vague claim"]
        values = ["EQUIVALENT", "DIFFERENT", "REVIEW"]
        self.post.return_value = answer(**{f"claim{i}": v for i, v in enumerate(values, 1)})
        allowed = ["Improves radiance"]
        self.assertEqual(self.review(texts, allowed), (dict(zip(texts, values)), "live"))
        restarted = ClaimReviewer(self.path, b"demo")
        self.assertEqual(restarted(texts, allowed)[1], "cache")
        self.post.assert_called_once()
        self.assertEqual(restarted(texts, ["Different master"])[1], "live")
        self.assertEqual(ClaimReviewer(self.path, b"private")(texts, allowed)[1], "live")
        self.assertEqual(self.post.call_count, 3)
        self.assertNotIn(texts[0].encode(), self.path.read_bytes())

    def test_concurrent_workers_share_budget(self):
        def upload(i):
            return ClaimReviewer(self.path, b"demo")([str(i)], ["Approved"])[1]
        with ThreadPoolExecutor(max_workers=8) as workers:
            outcomes = list(workers.map(upload, range(MINUTE_CAP + 5)))
        self.assertEqual(outcomes.count("limit"), 5)
        self.assertEqual(self.post.call_count, MINUTE_CAP)
        self.assertEqual(outcomes.count("live"), MINUTE_CAP)

    def test_concurrent_duplicate(self):
        def in_flight(*args, **kwargs):
            self.assertEqual(ClaimReviewer(self.path, b"demo")(["X"], ["Y"])[1], "busy")
            return answer(claim1="REVIEW")
        self.post.side_effect = in_flight
        self.assertEqual(self.review(["X"], ["Y"])[1], "live")
        self.post.assert_called_once()

    def test_daily_limit_expiry_and_cached_result(self):
        with patch("claims.time.time", return_value=200000):
            self.review(["X"], ["Y"])
            with transaction(self.path) as db:
                for n in range(DAY_CAP - 1):
                    db.execute("INSERT INTO gemini_attempts(ticket,digest,started) VALUES(?,?,?)",
                               (str(n), str(n), 199000))
            self.assertEqual(self.review(["Z"], ["Y"])[1], "limit")
            self.assertEqual(self.review(["X"], ["Y"])[1], "cache")
        with patch("claims.time.time", return_value=200001 + WINDOW):
            self.assertEqual(self.review(["Z"], ["Y"])[1], "live")
        self.assertEqual(self.post.call_count, 2)

    def test_429_stops_all_workers_until_retry_after(self):
        self.post.return_value = httpx.Response(429, headers={"Retry-After": "120"})
        with patch("claims.time.time", return_value=1000):
            self.assertEqual(self.review(["X"], ["Y"]), ({}, "limit"))
        with patch("claims.time.time", return_value=1100):
            self.assertEqual(ClaimReviewer(self.path, b"private")(["Z"], ["Y"])[1], "cooldown")
        self.post.assert_called_once()
        self.post.return_value = answer(claim1="EQUIVALENT")
        with patch("claims.time.time", return_value=1122):
            self.assertEqual(self.review(["Z"], ["Y"])[1], "live")

    def test_fail_closed_without_network(self):
        self.assertEqual(self.review(["X"], ["A" * 12000])[1], "oversize")
        with patch("claims.transaction", side_effect=sqlite3.OperationalError()):
            self.assertEqual(self.review(["X"], ["Y"])[1], "unavailable")
        self.post.assert_not_called()

    def test_timeout_and_incomplete_batch(self):
        self.post.side_effect = [httpx.ReadTimeout("network timeout"), answer(claim1="EQUIVALENT")]
        self.assertEqual(self.review(["X"], ["Y"]), ({}, "unavailable"))
        with patch("claims.time.time", return_value=4000000000):
            self.assertEqual(self.review(["X", "Z"], ["Y"]), ({}, "unavailable"))
        self.assertEqual(self.post.call_count, 2)

    def test_upload_and_export_during_quota_failure(self):
        self.post.return_value = httpx.Response(429)
        c = TestClient(create_app(self.folder), headers={"x-review": "1"})
        pw = json.loads((self.folder / "reviewers.json").read_text())["designer"]
        c.post("/api/login", json={"name": "designer", "password": pw}).raise_for_status()
        proof = next(SAMPLES.glob("A01_*")).read_bytes()
        files = {"file": ("proof.png", proof)}
        c.post("/api/upload", data={"code": "P1"}, files=files).raise_for_status()
        stale = c.post("/api/upload", data={"code": "P2", "pack": "A02", "base": 1}, files=files)
        self.assertEqual(stale.status_code, 409)
        self.post.assert_not_called()
        response = c.post("/api/upload", data={"code": "P2"}, files=files)
        self.assertEqual(response.status_code, 201)
        self.post.assert_called_once()
        row = response.json()
        self.assertEqual(len(row["report"]["claim_checks"]), 3)
        self.assertTrue(all(v["source"] == "limit" for v in row["report"]["claim_checks"]))
        report = c.get("/api/packs/" + row["pack"] + "/1/report").text
        self.assertIn("CLAIM_NEEDS_REVIEW", report)
        self.assertIn("MRP_MISMATCH", report)
        self.assertIn("Rule 3.1", report)
        self.assertEqual(c.get("/api/workspace").json()["packs"][row["pack"]][0]["status"], "In review")
