import io
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image
from .pipeline import analyze, classify, extract, verify
from .server import app


def line(text, x=5, y=10, h=15, confidence=.94):
    return [[[x,y],[x+100,y],[x+100,y+h],[x,y+h]],text,confidence]


class LabTests(unittest.TestCase):
    def setUp(self):
        self.image=Image.new("RGB",(640,480),"white")
        blank=io.BytesIO()
        self.image.save(blank,format="PNG")
        self.data=blank.getvalue()
        self.left=[line("Unknown lotion",h=45),line("with Oil",y=70),line("Light",y=110),line("200 ml",y=310)]
        self.right=[line(text,x=400,y=30*i) for i,text in enumerate(["Directions","Apply","Ingredients","Test","Caution"])]

    def test_layout_without_labels(self):
        self.assertEqual(classify(640,self.left+self.right)[0],"Two-panel proof")
        self.assertNotEqual(classify(640,self.left+self.right+[line("bridge",275)])[0],"Two-panel proof")

    def test_unmatched_pack_and_no_text(self):
        for rows in [self.left+self.right,[]]:
            with patch("ocr_lab.pipeline.read_pair",return_value={"RapidOCR":rows,"Tesseract":rows}),patch("ocr_lab.pipeline.retry",return_value=[]):
                _,result=analyze(self.data)
                self.assertIsNone(result["code"])
                self.assertIsNone(result["report"])
                self.assertTrue(result["reasons"])

    def test_retry_conflict_preserves_both(self):
        raw={"RapidOCR":[line("400ml13.52fl.oz.")],"Tesseract":[line("40 ml")]}
        fields=verify(self.image,raw,False,lambda *_:[line("400 ml")])
        self.assertEqual(fields[0]["status"],"Conflict")
        self.assertEqual(fields[0]["retry"],["400 ml"])
        self.assertEqual(fields[0]["tess"],["40 ml"])

    def test_weak_reading_retries(self):
        a=[line("MRP Rs 499",confidence=.65)]
        fields=verify(self.image,{"RapidOCR":a,"Tesseract":a},True,lambda *_:[line("MRP Rs 499")])
        self.assertEqual(fields[1]["status"],"Low confidence")
        self.assertEqual(fields[1]["retry"],["499.00"])

    def test_crimp_not_price(self):
        rows=[line("MRP: 2"),line("See On"),line("Tax"),line("Crimp")]
        fields=verify(self.image,{"RapidOCR":rows,"Tesseract":[]},False,lambda *_:[])
        self.assertEqual(fields[1]["status"],"See crimp")
        self.assertFalse(fields[1]["rapid"])
        self.assertEqual(list(extract([line("400ml|13.52l,oz")])["Net quantity"]),["400 ml"])

    def test_upload_guards(self):
        c=TestClient(app)
        self.assertEqual(c.post("/read").status_code,403)
        self.assertEqual(c.post("/read",headers={"X-OCR-Lab":"1"},files={"file":("bad.png",b"fake")}).status_code,422)
        self.assertEqual(c.get("/.env").status_code,404)
        self.assertEqual(c.get("/images/private.png").status_code,404)

    def test_blank_real_ocr(self):
        c=TestClient(app)
        r=c.post("/read",headers={"X-OCR-Lab":"1"},files={"file":("blank.png",self.data)})
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()["text"],"")
        self.assertTrue(r.json()["reasons"])
