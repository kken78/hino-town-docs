"""tools/kakunin_senryaku1.py の検査（範囲、画面の字、取り込みの止まり方）"""
import json
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kakunin_senryaku1 as KK  # noqa: E402
import kozo_senryaku1 as K  # noqa: E402
from kozo import Stop  # noqa: E402


class T(unittest.TestCase):
    def test_sents(self):
        self.assertEqual(KK.sents("A（x。y）B。C「p。q」。"), ["A（x。y）B", "C「p。q」"])

    def test_bold_diff(self):
        a, b = KK.bold_diff("目指ます", "目指します")
        self.assertIn("<b>（無し）</b>", a)
        self.assertIn("<b>し</b>", b)

    def test_scope(self):
        items, h4, _ = KK.scope()
        ledger = K.load_ledger(KK.ROOT)
        self.assertEqual(sum(1 for it in items if it["need"]), sum(1 for a in ledger if a["checked"] != "✓"))
        self.assertEqual(len(h4), 18)
        # 担当部署の欄の行も、H4 のシートの範囲に入る
        self.assertTrue(any(it["h4"] and it["a"]["table"] == "senryaku1-tantou" for it in items))

    def test_words(self):
        items, _, _ = KK.scope()
        for it in items:
            for x in KK.why_list(it["a"]["note"], it["h4"]) + KK.ronten(it["r"].get("note", "")):
                self.assertIsNone(KK.BAD_WORDS.search(re.sub(r"<[^>]+>", "", x)), x)

    def test_torikumi_out_of_scope(self):
        ledger = K.load_ledger(KK.ROOT)
        items, _, _ = KK.scope()
        ins = {it["a"]["key"] for it in items}
        out = next(a["key"] for a in ledger if a["key"] not in ins)
        before = open(K.ledger_path(KK.ROOT), encoding="utf-8").read()
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump({"kind": "senryaku1-kakunin", "reviewer": "test", "rows": [{"key": out, "kekka": "itchi", "date": "2026-12-13"}]}, f)
        try:
            with self.assertRaises(Stop):
                KK.torikumi(f.name, out=lambda s: None)
        finally:
            os.unlink(f.name)
        self.assertEqual(before, open(K.ledger_path(KK.ROOT), encoding="utf-8").read())


if __name__ == "__main__":
    unittest.main()
