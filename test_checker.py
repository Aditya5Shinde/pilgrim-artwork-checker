import copy
import hashlib
import json
import unittest
from unittest.mock import patch

import httpx

from batch import OUTPUT, SAMPLES
from checker import decode, inspect_pack
from claims import assess


class EvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = next(SAMPLES.glob("A01_*")).read_bytes()
        cls.image = decode(data)
        cls.rows = json.loads((OUTPUT / "readings.json").read_text())[hashlib.sha256(data).hexdigest()]

    def changed(self, before, after, semantic=None):
        rows = copy.deepcopy(self.rows)
        row = next(row for row in rows if before in row[1])
        row[1] = row[1].replace(before, after)
        result = inspect_pack(self.image, rows, "P1", semantic=semantic)
        return result["findings"]

    def test_reordered_ingredients(self):
        findings = self.changed("Aqua, Glycerin", "Glycerin, Aqua")
        self.assertEqual([f["error_type"] for f in findings], ["INGREDIENT_ORDER"])

    def test_claim_review(self):
        for verdict, expected in [("REVIEW","CLAIM_NEEDS_REVIEW"),("DIFFERENT","UNAPPROVED_CLAIM")]:
            findings = self.changed("radiance", "skin glow", lambda *_: verdict)
            self.assertEqual(findings[0]["error_type"], expected)
            self.assertEqual(findings[0]["rule"], "3.1")
        self.assertFalse(self.changed("radiance", "skin glow", lambda *_: "EQUIVALENT"))

    def test_banned_claim_precedes_model(self):
        finding = self.changed("radiance", "miracle results", lambda *_: "EQUIVALENT")[0]
        self.assertEqual(finding["error_type"], "GUARANTEE_CLAIM")

    def test_network_failure_requests_review(self):
        with patch("claims.setting", return_value="test"), patch("claims.time.sleep"), \
                patch("claims.httpx.post", side_effect=httpx.ReadTimeout("timeout")) as post:
            self.assertEqual(assess("test", ["example"]), "REVIEW")
            self.assertEqual(post.call_count, 2)
