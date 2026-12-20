import unittest
from unittest.mock import Mock,patch

import numpy as np
from PIL import Image

from .rapid_trials import (compact, detect, normalized, numeric_retry,
                           recognizer_for, tuned)
from .rapid_recovery import recover, sparse_reading


def token(text="30",conf=.61):
    return [[[10,10],[44,10],[44,34],[10,34]],text,conf]


class RapidTrialsTest(unittest.TestCase):
    def setUp(self):
        self.im=Image.new("RGB",(150,100),"white")

    def test_preprocess_dimensions_and_flat_inputs(self):
        for mode in ["tight","ink","inksharp","graysharp","inkbinary"]:
            arr=normalized(self.im,mode)
            self.assertEqual(arr.shape,(100,150,3))
            self.assertEqual(arr.dtype,np.uint8)

    def test_reset_detection_settings(self):
        run=Mock(return_value=([],[]))
        detect(run,self.im,"graysharp")
        detect(run,self.im,"base")
        self.assertEqual(run.call_args.kwargs,dict(box_thresh=.5,unclip_ratio=1.6,text_score=.5))

    def test_proof_preserves_raw_evidence(self):
        first=[token("DIRECTIONS")]
        with patch("ocr_lab.rapid_trials.recognizer") as engine:
            self.assertEqual(tuned(self.im,first,True),(first,"base",[]))
            engine.assert_not_called()

    def test_photo_routes(self):
        self.assertEqual(recognizer_for([token("I N G R E D I E N T S")]),"rec6")
        self.assertEqual(recognizer_for([token("Other words")]),"en5")

    def test_empty_photo_retry(self):
        first=[token("Other words")]
        with patch("ocr_lab.rapid_trials.recognizer"),patch("ocr_lab.rapid_trials.detect",return_value=[]):
            self.assertEqual(tuned(self.im,first,False),(first,"base",[]))

    def test_retry_two_readings(self):
        for word1,word2,conf,expected in [
            ("30+","30+",.83,"30+"), ("30+","30",.9,"30"),
            ("30+","30+",.62,"30"), ("300","300",.95,"30"), ("40+","40+",.95,"30")
        ]:
            with self.subTest(word1=word1,word2=word2,conf=conf):
                eng=Mock()
                eng.text_recognizer.return_value=([(word1,conf),(word2,conf)],0)
                original=token()
                rows,log=numeric_retry(eng,self.im,[original])
                self.assertEqual(rows[0][1],expected)
                self.assertEqual(original[1],"30")
                self.assertEqual(log[0]["accepted"],expected=="30+")

    def test_scoring_preserves_symbols(self):
        self.assertEqual(compact("P A + + + +"),"pa++++")
        self.assertNotEqual(compact("D-X"),compact("D X"))
        self.assertNotEqual(compact("50 +"),compact("50"))
        self.assertNotEqual(compact("C0S"),compact("COS"))

    def test_wide_retry_skips_proofs_and_rejects_weak_replacements(self):
        weak=[[[2,5],[144,5],[144,16],[2,16]],"word",.62]
        self.assertTrue(sparse_reading(weak))
        self.assertFalse(sparse_reading(token("word")))
        with patch("ocr_lab.rapid_recovery.alternate") as other:
            self.assertEqual(recover(self.im,[weak],True)[1],"skipped")
            other.assert_not_called()
            other.return_value.return_value=([],None)
            self.assertEqual(recover(self.im,[weak],False),([weak],"rejected"))
