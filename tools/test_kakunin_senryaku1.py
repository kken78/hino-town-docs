"""tools/kakunin_senryaku1.py の検査（範囲、画面の字、取り込みの止まり方）"""
import glob
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kakunin_senryaku1 as KK  # noqa: E402
import kakunin_senryaku1_basho as B  # noqa: E402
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


def copy_root():
    """取り込みを試すための、リポジトリのデータの写し（台帳・表・読み・資料の台帳と、第1期の報告書の文字）"""
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "data", "text"))
    os.makedirs(os.path.join(d, "data", "text_raw"))
    shutil.copy(os.path.join(KK.ROOT, "data", "sources.tsv"), os.path.join(d, "data", "sources.tsv"))
    shutil.copytree(os.path.join(KK.ROOT, "data", "struct"), os.path.join(d, "data", "struct"))
    for sub in ("text", "text_raw"):
        for f in glob.glob(os.path.join(KK.ROOT, "data", sub, "hyoka-*-senryaku-kensho*.txt")):
            shutil.copy(f, os.path.join(d, "data", sub))
    return d


def make_need(root):
    """写しの台帳で、所が1つだけ（字の欄・決めた字あり・抜き取りのシートの外）の行を1つ、checked を空にする。
    人の確認を取り込んだあとの台帳には checked が空の行が無いので、取り込みを試すために作る"""
    T = K.load_all(root)
    ledger = K.load_ledger(root)
    pts, _ = B.build_points(root, T, ledger)
    items, _, _ = KK.scope(root)
    h4 = {it["a"]["key"] for it in items if it["h4"]}
    lk = {(a["table"], a["row"]): a for a in ledger}
    if any(a["checked"] != "✓" for a in ledger):
        return
    p = next(p for p in pts if len(p["targets"]) == 1 and not p.get("zenhan") and p["cur"] and p["targets"][0][2] == "line"
             and lk[p["targets"][0][:2]]["key"] not in h4
             and sum(1 for q in pts for t in q["targets"] if t[:2] == p["targets"][0][:2]) == 1)
    a = lk[p["targets"][0][:2]]
    a.update(checked="", reviewer="", note=a["note"] + "。要人確認:試し")
    import kozo
    kozo.write_table(K.ledger_path(root), kozo.AUDIT_COLS, ledger)


class Basho(unittest.TestCase):
    """読みの分かれた所（kakunin_senryaku1_basho.py）"""

    @classmethod
    def setUpClass(cls):
        cls.T = K.load_all(KK.ROOT)
        cls.ledger = K.load_ledger(KK.ROOT)
        cls.pts, cls.info = B.build_points(KK.ROOT, cls.T, cls.ledger)
        cls.rows = B.row_index(cls.T)

    def test_find_between(self):
        # 字の幅と空白の違いは見ない。範囲はもとの字の位置で返す
        v = "子育てや就労（就職）に関しては"
        self.assertEqual(B.find_between(v, "子育てや就労(就", ")に関しては", ["職"]), (8, 9))
        # 空白だけの所
        v = "自主防災組織地区　　1地区"
        s, e = B.find_between(v, "自主防災組織地区", "1地区", ["　　", "　"])
        self.assertEqual(v[s:e], "　　")
        # 項目の頭の所（前の字は前の項目にある）
        v = "県外から来る研修旅行者の見学"
        self.assertEqual(B.find_between(v, "はかりました。", "外から来", ["県", "〓"]), (0, 1))
        # 決まらないときは None
        self.assertIsNone(B.find_between("ああああ", "いい", "うう", ["x"]))

    def test_every_need_row_has_point(self):
        has = {(t, r) for p in self.pts for t, r, *_ in p["targets"]}
        miss = [(a["table"], a["row"]) for a in self.ledger if a["checked"] != "✓" and (a["table"], a["row"]) not in has]
        self.assertEqual(miss, [])

    def test_targets_in_value(self):
        for p in self.pts:
            for t, rid, col, s, e in p["targets"]:
                v = self.rows[(t, rid)][col]
                self.assertTrue(0 <= s <= e <= len(v), (p["src"], t, rid, col, s, e))
            t, rid, col, s, e = p["targets"][0]
            self.assertEqual(self.rows[(t, rid)][col][s:e], p["cur"])

    def test_zenhan(self):
        # 決まり zenkaku-hankaku：全角か半角かだけの違い
        self.assertTrue(K.zenhan_dake("（累計）", "(累計)"))
        self.assertTrue(K.zenhan_dake("２", "2", "２"))
        self.assertFalse(K.zenhan_dake("〜", "~"))          # 波ダッシュとチルダは字が違う
        self.assertFalse(K.zenhan_dake("⑴-９", "(1)-9"))    # 字の数が変わる
        self.assertFalse(K.zenhan_dake("〓", "2"))
        self.assertFalse(K.zenhan_dake("同じ", "同じ"))
        # 確認のページに出さない所は、全部、候補といまの字が全角か半角かだけの違い
        for p in self.pts:
            if p.get("zenhan"):
                xs = [x for _, x in p["cands"]] + [p["cur"]]
                self.assertEqual(len({K.nfkc_ji(x) for x in xs}), 1, p["src"])
        # 台帳の auto:kime の行は、note の c の行が全部、全角か半角かだけの違い
        zen = K.zenhan_c_rows(KK.ROOT)
        rows = {(a["table"], a["row"]): a for a in self.ledger}
        n = 0
        for a in self.ledger:
            if a["reviewer"] != "auto:kime":
                continue
            n += 1
            self.assertEqual(a["checked"], "✓")
            self.assertIn("決まり zenkaku-hankaku", a["note"])
            r = self.rows[(a["table"], a["row"])]
            refs = {(m.group(1), int(m.group(2))) for m in re.finditer(r"c/(c\d)\.tsv の (\d+) 行", r.get("note", ""))}
            if "決まり zenkaku-hankaku：" in r.get("note", ""):    # 表の空の所に決まりで字を入れた行（test_zenhan_kakenai）
                continue
            self.assertTrue(refs and refs <= zen, a["row"])
        self.assertGreater(n, 0)

    def test_zenhan_kakenai(self):
        # 表が空のままで、2人の読みが字の幅だけ違う所は、決まりで字を入れ、確認のページの所にしない
        T = self.T
        rows = [r for r in T["senryaku1-kpi"] if "決まり zenkaku-hankaku：" in r.get("note", "")]
        self.assertTrue(rows)
        for r in rows:
            self.assertNotIn("書いていない", r["note"])
            self.assertTrue(r["tani"] or r["jisseki_ji"])
        self.assertFalse([p for p in self.pts if p["kind"] == "kakenai" and len({K.nfkc_ji(x) for _, x in p["cands"]}) == 1])
        led = {(a["table"], a["row"]): a for a in self.ledger}
        for r in rows:
            a = led[("senryaku1-kpi", K.IDS["senryaku1-kpi"](r))]
            self.assertEqual((a["checked"], a["reviewer"]), ("✓", "auto:kime"))

    def test_c_rows_accounted(self):
        # c の行は、所になったものと、表の字に当たらないものに分かれ、数が合う
        used = {x for p in self.pts for x in p["src"]}
        nashi = {f"{c['file']}:{c['gyo']}" for c in self.info["nashi"]}
        self.assertEqual(len(used) + len(nashi), self.info["stat"]["c の行"])
        self.assertFalse(used & nashi)

    def test_align_and_locate(self):
        lines = [("・既存観光施設や町並み、寺社仏閣等との", 100, 100, 600, 130), ("連携による着地型観光等の推進に取り組む", 100, 135, 600, 165)]
        loc = B.locate_text(lines, "寺社仏閣等との", "", "連携による")
        self.assertIsNotNone(loc)
        self.assertEqual(loc["box"], (100, 100, 600, 165))
        loc = B.locate_text(lines, "観光等の", "推進", "に取り組む")
        self.assertEqual(len(loc["lines"]), 1)
        a, b, y0, y1, kind = loc["mark"]
        self.assertEqual(kind, "waku")
        self.assertTrue(100 + 500 * 9 / 19 - 30 <= a <= b <= 100 + 500 * 13 / 19 + 30, loc["mark"])
        self.assertIsNone(B.locate_text(lines, "まったく", "別の", "ことば"))

    def test_ocr_same(self):
        lines = [("取り組みました。会議", 0, 0, 10, 10)]
        self.assertTrue(B.ocr_same(lines, "取り組み", "ま", "した。"))
        self.assertFalse(B.ocr_same(lines, "取り組み", "ま", "す。"))


class TorikumiForm2(unittest.TestCase):
    """新しい確認のページ（所ごとの確認）の書き出しの取り込み"""

    def setUp(self):
        self.root = copy_root()
        make_need(self.root)

    def tearDown(self):
        shutil.rmtree(self.root)

    def run_json(self, obj):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)
        try:
            return KK.torikumi(f.name, root=self.root, out=lambda s: None)
        finally:
            os.unlink(f.name)

    def test_form2(self):
        T = K.load_all(self.root)
        ledger = K.load_ledger(self.root)
        pts, _ = B.build_points(self.root, T, ledger)
        rows = B.row_index(T)
        lk = {(a["table"], a["row"]): a for a in ledger}
        items, _, _ = KK.scope(self.root)
        ins = {it["a"]["key"] for it in items}
        # 確認が要る行で、所が1つだけで、決めた字のある行：一致
        need_p = next(p for p in pts if len(p["targets"]) == 1 and lk[p["targets"][0][:2]]["checked"] != "✓" and p["cur"]
                      and sum(1 for q in pts if q["targets"][0][:2] == p["targets"][0][:2]) == 1)
        a_need = lk[need_p["targets"][0][:2]]
        # 範囲の外（✓ の行）の所：字を直す
        out_p = next(p for p in pts if len(p["targets"]) == 1 and lk[p["targets"][0][:2]]["key"] not in ins and p["cur"]
                     and p["targets"][0][2] == "line")
        t, rid, col, s, e = out_p["targets"][0]
        v = rows[(t, rid)][col]
        nv = v[:s] + "〓" + v[e:]
        a_out = lk[(t, rid)]
        # 範囲の外の行の「一致」は止まる
        with self.assertRaises(Stop):
            self.run_json({"kind": "senryaku1-kakunin", "form": 2, "reviewer": "test",
                           "rows": [{"key": a_out["key"], "kekka": "itchi", "date": "2026-12-13"}], "basho": []})
        code = self.run_json({"kind": "senryaku1-kakunin", "form": 2, "reviewer": "test", "basho": [{"id": "x", "kekka": "ok"}],
                              "rows": [{"key": a_need["key"], "kekka": "itchi", "date": "2026-12-13"},
                                       {"key": a_out["key"], "kekka": "chigau", "ji": {col: nv}, "date": "2026-12-13"}]})
        self.assertEqual(code, 0)
        L2 = {a["key"]: a for a in K.load_ledger(self.root)}
        self.assertEqual(L2[a_need["key"]]["checked"], "✓")
        self.assertEqual(L2[a_need["key"]]["reviewer"], "test")
        self.assertIn("人が確認：一致（2026-12-13）", L2[a_need["key"]]["note"])
        hito = K.load_hito(self.root)
        self.assertTrue(any(h["row"] == rid and h["col"] == col and h["ji"] == nv for h in hito))
        T2 = K.load_all(self.root)
        self.assertEqual(B.row_index(T2)[(t, rid)][col], nv)
        # 字が変わると key も変わる。行は table と row で引く
        L3 = {(a["table"], a["row"]): a for a in K.load_ledger(self.root)}
        self.assertEqual(L3[(t, rid)]["checked"], "✓")
        self.assertEqual(L3[(t, rid)]["reviewer"], "test")
        self.assertIn("人が確認：違う", L3[(t, rid)]["note"])


class Atsukai(unittest.TestCase):
    """扱いの表を当てた取り込み（DOCS_SCHEMA.md 13.18 の「依頼者の入力が原典の誤字を直したものだった所」）"""

    def test_row_result_kasanari(self):
        v = {"line": "図書館の〓〓〓〓〓〓〓〓では"}
        ps = [("p1", "line", 4, 8), ("p2", "line", 4, 12)]
        S = {"p": {"p1": {"k": "ji", "v": "蔵書を選ぶ"}, "p2": {"k": "ji", "v": "蔵書を選ぶ選書会議"}}}
        nv, yom, kas = KK.row_result(v, ps, S)
        self.assertEqual(nv["line"], "図書館の蔵書を選ぶ選書会議では")
        self.assertTrue(kas)
        self.assertFalse(yom)
        # 含まれる所の字が、広いほうの所の字の中に無ければ止める
        with self.assertRaises(Stop):
            KK.row_result(v, ps, {"p": {"p1": {"k": "ji", "v": "別の字"}, "p2": {"k": "ji", "v": "蔵書を選ぶ選書会議"}}})
        # 広いほうが「表示のとおり」で、含まれるほうが字を選んだときは止める
        with self.assertRaises(Stop):
            KK.row_result(v, ps, {"p": {"p1": {"k": "ji", "v": "蔵書"}, "p2": {"k": "ok"}}})
        # 範囲の一部だけが重なるときは止める
        with self.assertRaises(Stop):
            KK.row_result(v, [("p1", "line", 4, 8), ("p2", "line", 6, 12)], {"p": {"p1": {"k": "ok"}, "p2": {"k": "ok"}}})
        # 重ならない所は、後ろから入れる（字の数が変わっても位置がずれない）
        nv, _, kas = KK.row_result({"line": "あ〓い〓う"}, [("p1", "line", 1, 2), ("p2", "line", 3, 4)],
                                   {"p": {"p1": {"k": "ji", "v": "かか"}, "p2": {"k": "ji", "v": "きき"}}})
        self.assertEqual(nv["line"], "あかかいききう")
        self.assertFalse(kas)
        # まだ選んでいない所があれば None
        self.assertIsNone(KK.row_result(v, ps, {"p": {"p1": {"k": "ok"}}}))

    def setUp(self):
        self.root = copy_root()
        make_need(self.root)

    def tearDown(self):
        shutil.rmtree(self.root)

    def make(self):
        """所を全部「表示のとおり」にし、確認が要る行で所が1つだけの行の所に、字を1つ足した字を選んだ結果"""
        T = K.load_all(self.root)
        ledger = K.load_ledger(self.root)
        items, _, _ = KK.scope(self.root)
        pp = KK.page_points(self.root, T, ledger)
        led = {a["key"]: a for a in ledger}
        cnt = {}
        for pid, keys in pp:
            for k, *_ in keys:
                cnt[k] = cnt.get(k, 0) + 1
        pid, keys = next((pid, keys) for pid, keys in pp if len(keys) == 1 and led[keys[0][0]]["checked"] != "✓"
                         and cnt[keys[0][0]] == 1 and keys[0][1] == "line")
        k, col, s0, e0 = keys[0]
        a = led[k]
        cur = B.row_index(T)[(a["table"], a["row"])][col][s0:e0]
        S = {"p": {p: {"k": "ok", "date": "2026-12-13"} for p, _ in pp}, "r": {}}
        S["p"][pid] = {"k": "ji", "v": cur + "ヰ", "date": "2026-12-13"}
        rows, _, _ = KK.rows_from_hozon(self.root, S, items, T, ledger)
        res = {"kind": "senryaku1-kakunin", "form": 2, "reviewer": "test", "rows": [dict(x, date="2026-12-13") for x in rows], "hozon": S}
        at = dict(basho=pid, doc=a["source"].split(" ")[0], page=a["source"].split("p.")[1], table=a["table"], row=a["row"], col=col,
                  hyo=cur, irai=cur + "ヰ", ichi="hyo", ni="hyo", atsukai="hyoji", ji="", konkyo="試し")
        return res, at, k, a

    def run_at(self, res, at):
        d = tempfile.mkdtemp()
        try:
            jp = os.path.join(d, "kekka.json")
            with open(jp, "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False)
            ap = os.path.join(d, "atsukai.tsv")
            import kozo
            kozo.write_table(ap, KK.ATSUKAI_COLS, [at])
            return KK.torikumi(jp, root=self.root, out=lambda s: None, atsukai=ap)
        finally:
            shutil.rmtree(d)

    def test_hyoji(self):
        res, at, k, a = self.make()
        self.assertTrue(any(x["key"] == k and x["kekka"] == "chigau" for x in res["rows"]))
        self.assertEqual(self.run_at(res, at), 0)
        L = {x["key"]: x for x in K.load_ledger(self.root)}
        self.assertEqual(L[k]["checked"], "✓")
        self.assertEqual(L[k]["reviewer"], "test")
        self.assertIn("人が確認：一致（2026-12-13）", L[k]["note"])
        self.assertIn(f"所 {at['basho']}：表は原典の印刷", L[k]["note"])
        self.assertFalse(any(h["row"] == a["row"] for h in K.load_hito(self.root)))

    def test_okikae(self):
        res, at, k, a = self.make()
        at.update(atsukai="okikae", ji=at["hyo"] + "ヱ")
        self.assertEqual(self.run_at(res, at), 0)
        h = [x for x in K.load_hito(self.root) if x["row"] == a["row"]]
        self.assertEqual(len(h), 1)
        self.assertIn(at["hyo"] + "ヱ", h[0]["ji"])
        self.assertNotIn("ヰ", h[0]["ji"])
        L = {(x["table"], x["row"]): x for x in K.load_ledger(self.root)}
        self.assertIn(f"所 {at['basho']}：依頼者の入力の字を、取り込みのときに", L[(a["table"], a["row"])]["note"])

    def test_irai_chigau(self):
        res, at, k, a = self.make()
        at["irai"] = "違う字"
        before = open(K.ledger_path(self.root), encoding="utf-8").read()
        with self.assertRaises(Stop):
            self.run_at(res, at)
        self.assertEqual(before, open(K.ledger_path(self.root), encoding="utf-8").read())

    def test_rows_chigau(self):
        res, at, k, a = self.make()
        res["rows"] = [x for x in res["rows"] if x["key"] != k]
        with self.assertRaises(Stop):
            self.run_at(res, at)


if __name__ == "__main__":
    unittest.main()
