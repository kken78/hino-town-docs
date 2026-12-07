"""tools/kozo_senryaku_ichiran.py の検査（DOCS_SCHEMA.md §13.17 の「施策検証結果一覧表の表」・13.10）。
ネットワークと PDF は使わない。

実行: python3 -B -m unittest discover -s tools
見本の原典の文字（text と text_raw）、施策検証シートの表と読みの TSV は、この検査の中で一時の場所に作る（data/ には入れない）。
見本は、施策検証結果一覧表の字の形をまねて作ったもので、原典の値ではない。
"""
import copy
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import htd  # noqa: E402
import kozo  # noqa: E402
import kozo_senryaku as ks  # noqa: E402
import kozo_senryaku_ichiran as ki  # noqa: E402

DOC6 = "hyoka-r6-senryaku-kensho"   # 令和7年度の行が斜線
DOC7 = "hyoka-r7-senryaku-kensho"
KIHON = [("1", 11), ("2", 8), ("3", 6), ("4", 15)]
PER_PAGE = 4


def policies():
    return [(kn, str(no)) for kn, n in KIHON for no in range(1, n + 1)]


def ryo_of(t):
    return "量" + ("S" if t >= 9 else "A" if t >= 7 else "B" if t >= 5 else "C" if t >= 3 else "D")


def kekka_of(g):
    return "S" if g >= 25 else "A" if g >= 19 else "B" if g >= 13 else "C" if g >= 7 else "D"


def values(i, y):
    """施策 i（0から）、年度 y（0〜4）の見本の値。"""
    ten = [10 - (i + y) % 6] + [2 + (i + y + j) % 3 for j in range(4)]
    g = sum(ten)
    return dict(ten1=str(ten[0]), ten2=str(ten[1]), ten3=str(ten[2]), ten4=str(ten[3]), ten5=str(ten[4]),
                gokei=str(g), ryo=ryo_of(ten[0]), shitsu="質B", kekka=kekka_of(g))


def layout():
    """[(page, (kihon_no, no), i)]。2ページから、1ページに施策を4つ。"""
    return [(2 + i // PER_PAGE, k, i) for i, k in enumerate(policies())]


def yomi_rows(doc):
    fy = ks.fiscal_year(doc)
    rows = []
    for page, (kn, no), i in layout():
        for y, nd in enumerate(ki.NENDO):
            r = dict(page=str(page), kihon_no=kn, no=no, nendo=nd, note="")
            if int(nd[1:]) > fy:
                r.update({c: "" for c in ki.VAL}, note="斜線")
            else:
                r.update(values(i, y))
            rows.append(r)
    return rows


def raw_pages(doc):
    fy = ks.fiscal_year(doc)
    pages = {1: "見本の報告書\n1"}
    for page, (kn, no), i in layout():
        p = pages.setdefault(page, "①ＫＰＩ\n②施策\n量的検証 検証結果")
        for y, nd in enumerate(ki.NENDO):
            if int(nd[1:]) > fy:
                p += "\n0\n量D D"
            else:
                v = values(i, y)
                p += "\n" + " ".join(v[c] for c in ki.TEN + ["gokei"]) + f"\n{v['ryo']} {v['kekka']}"
        pages[page] = p
    for page in list(pages)[1:]:
        pages[page] += "\n令和3年度～令和7年度\n日野町くらし安心ひとづくり総合戦略 施策検証結果一覧表\nR\n3\n質B\nR\n4\n質B"
    pages[max(pages) + 1] = "見本の終わり"
    return [pages[k] for k in sorted(pages)]


def sheet_rows(doc):
    fy = ks.fiscal_year(doc)
    rows = []
    tas = dict(S="95.0%", A="80.0%", B="60.0%", C="40.0%", D="10.0%")
    for _, (kn, no), i in layout():
        v = values(i, fy - 3)
        rows.append(dict(doc=doc, page=str(100 + 2 * i), insatsu_page="", kihon_no=kn, kihon="見本", no=no, name="見本",
                         houkou="見本", tasseido=tas[v["ryo"][1]], kekka=v["kekka"], note=""))
    return rows


def write_yomi(root, doc, a=None, b=None):
    d = ks.yomi_dir(root, doc)
    os.makedirs(d, exist_ok=True)
    for who, rows in (("a", a), ("b", b)):
        rows = rows if rows is not None else yomi_rows(doc)
        kozo.write_table(os.path.join(d, f"ichiran-{who}.tsv"), ki.YOMI_COLS, rows)


def make_sample(root, docs=(DOC6, DOC7)):
    for d in ("text", "text_raw"):
        os.makedirs(os.path.join(root, "data", d), exist_ok=True)
    os.makedirs(os.path.join(root, "data", "struct", "audit"), exist_ok=True)
    S = []
    for doc in docs:
        pages = raw_pages(doc)
        for d in ("text", "text_raw"):
            with open(os.path.join(root, "data", d, doc + ".txt"), "w", encoding="utf-8") as f:
                f.write("\f".join(pages) + "\f")
        write_yomi(root, doc)
        S += sheet_rows(doc)
    kozo.write_table(os.path.join(root, "data", "struct", "senryaku-sheet.tsv"), ks.SHEET_COLS, S)


def quiet(*a):
    pass


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="test-kozo-senryaku-ichiran-")
        make_sample(self.tmp)
        ki.kian(self.tmp, out=quiet)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def table(self):
        return kozo.load_table(self.tmp, ki.TABLE)

    def res(self, I=None, S=None):
        return ki.check(I if I is not None else self.table(), S if S is not None else ks.load_old_sheet(self.tmp),
                        ki.Src(self.tmp))

    def row(self, I, key):
        return next(r for r in I if ki.rid(r) == key)

    def rekian(self, doc, a=None, b=None):
        write_yomi(self.tmp, doc, a, b)
        return ki.kian(self.tmp, out=quiet)


class TestKian(Base):
    def test_counts(self):
        I = self.table()
        self.assertEqual(len(I), 400)
        self.assertEqual(sum(1 for r in I if ki.is_shasen(r)), 40)
        self.assertTrue(all(r["nendo"] == "R7" for r in I if ki.is_shasen(r)))
        self.assertTrue(all(r["doc"] == DOC6 for r in I if ki.is_shasen(r)))
        self.assertEqual(I[0], dict(doc=DOC6, page="2", kihon_no="1", no="1", nendo="R3", note="", **values(0, 0)))

    def test_disagree_and_human(self):
        b = yomi_rows(DOC7)
        b[0]["ten2"] = "4"
        self.rekian(DOC7, b=b)
        r = self.row(self.table(), f"{DOC7}/1-1/R3")
        self.assertEqual(r["ten2"], "")
        self.assertIn("ten2 は2人の読みが違う（a「2」、b「4」）", r["note"])
        self.assertIn("note", [c for c, _ in self.res()[f"{DOC7}/1-1/R3"]["fails"]])
        # 人が画像で決めた値は、動かし直しても保つ
        path = os.path.join(kozo.struct_dir(self.tmp), "senryaku-ichiran.tsv")
        I = self.table()
        x = self.row(I, f"{DOC7}/1-1/R3")
        x["ten2"] = "2"
        x["note"] = kozo.join_note(x["note"], "人が画像で決めた：ten2 はページの字（2026-12-08、someone）")
        kozo.write_table(path, ki.ICHIRAN_COLS, I)
        ki.kian(self.tmp, out=quiet)
        r = self.row(self.table(), f"{DOC7}/1-1/R3")
        self.assertEqual(r["ten2"], "2")
        self.assertFalse(self.res()[f"{DOC7}/1-1/R3"]["fails"])
        self.assertFalse(self.res()[f"{DOC7}/1-1/R3"]["agree"])

    def test_shasen_disagree(self):
        b = yomi_rows(DOC6)
        k = next(i for i, r in enumerate(b) if r["nendo"] == "R7")
        b[k]["note"] = ""
        self.rekian(DOC6, b=b)
        r = self.row(self.table(), f"{DOC6}/1-1/R7")
        self.assertFalse(ki.is_shasen(r))
        self.assertIn("shasen は2人の読みが違う", r["note"])
        self.assertTrue(self.res()[f"{DOC6}/1-1/R7"]["fails"])

    def test_row_only_in_one(self):
        b = [r for r in yomi_rows(DOC7) if (r["kihon_no"], r["no"], r["nendo"]) != ("1", "2", "R4")]
        self.rekian(DOC7, b=b)
        r = self.row(self.table(), f"{DOC7}/1-2/R4")
        self.assertIn("行は a の読みにだけある", r["note"])
        self.assertEqual(r["ten1"], "")
        self.assertTrue(self.res()[f"{DOC7}/1-2/R4"]["fails"])

    def test_missing_yomi_skipped(self):
        os.remove(ki.yomi_paths(self.tmp, DOC7)[1])
        code, rows = ki.kian(self.tmp, out=quiet)
        self.assertEqual(code, 0)
        self.assertEqual(len(rows), 400)   # 表にあった行を保つ
        shutil.rmtree(ks.yomi_dir(self.tmp, DOC7))
        os.remove(os.path.join(kozo.struct_dir(self.tmp), "senryaku-ichiran.tsv"))
        code, rows = ki.kian(self.tmp, out=quiet)
        self.assertEqual(len(rows), 200)

    def test_bad_yomi(self):
        b = yomi_rows(DOC7)
        b[0]["nendo"] = "令和3年度"
        write_yomi(self.tmp, DOC7, b=b)
        got = []
        code, _ = ki.kian(self.tmp, out=got.append)
        self.assertEqual(code, 1)
        self.assertTrue(any("飛ばした" in x for x in got))


class TestCheck(Base):
    def test_clean(self):
        res = self.res()
        self.assertFalse([k for k, v in res.items() if v["fails"]])
        self.assertTrue(all(v["agree"] for v in res.values()))

    def fails(self, key, I):
        return [c for c, _ in self.res(I)[key]["fails"]]

    def test_kensan(self):
        I = self.table()
        x = self.row(I, f"{DOC7}/2-1/R5")
        x["gokei"] = str(int(x["gokei"]) + 1)
        f = self.fails(f"{DOC7}/2-1/R5", I)
        self.assertIn("gokei", f)
        self.assertIn("ten1〜gokei", f)

    def test_genten(self):
        """検算が合わない行は、原典の誤りの記録にあれば通す（13.11）。"""
        I = self.table()
        x = self.row(I, f"{DOC7}/2-1/R5")
        x["gokei"] = str(int(x["gokei"]) + 1)
        p = os.path.join(kozo.struct_dir(self.tmp), "issues")
        os.makedirs(p, exist_ok=True)
        kozo.write_table(os.path.join(p, f"{DOC7}.tsv"), kozo.ISSUE_COLS, [dict(
            no="1", kind="原典の食い違い", page="20", where=f"senryaku-ichiran {DOC7}/2-1/R5", issue="見本",
            evidence="見本", confidence="高", status="未判断", action="")])
        res = self.res(I)[f"{DOC7}/2-1/R5"]
        self.assertFalse([m for _, m in res["fails"] if "の和" in m])
        self.assertEqual(res["genten"], [f"段1 不一致（原典）：issues/{DOC7}.tsv no.1"])

    def test_presence(self):
        I = self.table()
        x = self.row(I, f"{DOC7}/1-3/R3")
        x["ten1"], x["gokei"] = str(int(x["ten1"]) - 1), str(int(x["gokei"]) - 1)
        self.assertIn("ten1〜gokei", self.fails(f"{DOC7}/1-3/R3", I))

    def test_shasen_rules(self):
        I = self.table()
        x = self.row(I, f"{DOC6}/1-1/R6")
        for c in ki.VAL:
            x[c] = ""
        x["note"] = "斜線"
        self.assertIn("note", self.fails(f"{DOC6}/1-1/R6", I))
        I = self.table()
        self.row(I, f"{DOC6}/1-1/R7")["ten1"] = "0"
        self.assertIn("値", self.fails(f"{DOC6}/1-1/R7", I))

    def test_shape(self):
        I = [r for r in self.table() if ki.rid(r) != f"{DOC7}/3-2/R4"]
        self.assertIn("nendo", self.fails(f"{DOC7}/3-2/R3", I))
        I = [r for r in self.table() if (r["doc"], r["kihon_no"], r["no"]) != (DOC7, "3", "2")]
        self.assertIn("形", self.fails(f"{DOC7}/1-1/R3", I))
        self.assertFalse(self.fails(f"{DOC6}/1-1/R3", I))

    def test_form(self):
        I = self.table()
        self.row(I, f"{DOC7}/1-1/R3")["shitsu"] = "B"
        self.assertIn("shitsu", self.fails(f"{DOC7}/1-1/R3", I))

    def test_page(self):
        I = self.table()
        for r in I:
            if (r["doc"], r["kihon_no"], r["no"]) == (DOC7, "1", "1"):
                r["page"] = "1"
        self.assertIn("page", self.fails(f"{DOC7}/1-1/R3", I))


class TestShogo(Base):
    def test_none(self):
        items, marks, _ = ki.shogo(self.table(), ks.load_old_sheet(self.tmp))
        self.assertEqual(items, [])

    def test_a_and_c(self):
        S = ks.load_old_sheet(self.tmp)
        s = next(r for r in S if (r["doc"], r["kihon_no"], r["no"]) == (DOC7, "1", "2"))
        s["kekka"] = "D" if s["kekka"] != "D" else "C"
        s["tasseido"] = "0.0%" if s["tasseido"] != "10.0%" else "95.0%"
        items, marks, _ = ki.shogo(self.table(), S)
        self.assertEqual(sorted(x["shogo"] for x in items), ["a", "c"])
        self.assertEqual(len(marks[f"{DOC7}/1-2/R7"]), 2)

    def test_b(self):
        I = self.table()
        x = self.row(I, f"{DOC7}/4-3/R4")
        x["shitsu"] = "質A"
        items, marks, _ = ki.shogo(I, ks.load_old_sheet(self.tmp))
        self.assertEqual([(i["shogo"], i["cols"]) for i in items], [("b", "shitsu")])
        self.assertIn(f"{DOC6}/4-3/R4", marks)
        self.assertIn(f"{DOC7}/4-3/R4", marks)
        # 斜線の行は比べない
        self.assertFalse([k for k in marks if k.endswith("/R7")])

    def test_kubun(self):
        self.assertEqual([ki.ryo_kubun(x) for x in ("100.0%", "90.0%", "89.9%", "70.0%", "50.0%", "30.0%", "0.0%",
                                                     "", "120.0%")],
                         ["S", "S", "A", "A", "B", "C", "D", None, None])


class TestAudit(Base):
    def test_audit_and_rerun(self):
        path = os.path.join(kozo.struct_dir(self.tmp), "audit", "senryaku.tsv")
        other = dict(key="0123456789abcdef", table="senryaku-sheet", row=f"{DOC7}/32", cols="kekka", value="B", unit="",
                     source=f"{DOC7} p.32-33", checked="✓", reviewer="someone", date="2026-11-29", note="人が確認：一致")
        kozo.write_table(path, kozo.AUDIT_COLS, [other])
        code, _, led, stats, items = ki.ichiran_check(self.tmp, out=quiet, today="2026-12-08")
        self.assertEqual(code, 0)
        rows = htd.read_tsv(path, kozo.AUDIT_COLS)
        self.assertEqual(rows[0], other)
        self.assertEqual(len(rows), 401)
        self.assertEqual(stats["ng"], 0)
        self.assertEqual(stats["ai"], 400)
        self.assertTrue(all(r["reviewer"] == "auto:ai" and r["checked"] == "✓" for r in led))
        r = next(x for x in led if x["row"] == f"{DOC6}/1-1/R7")
        self.assertEqual((r["cols"], r["value"], r["source"]), (",".join(ki.AUDIT), "R7|||||||||", f"{DOC6} p.2"))
        # H4：違いの無い冊は、基本目標1・2・4 の最初の施策
        h4 = sorted({x["row"].rsplit("/", 1)[0] for x in led if "要人確認:H4" in x["note"] and x["row"].startswith(DOC7)})
        self.assertEqual(h4, [f"{DOC7}/1-1", f"{DOC7}/2-1", f"{DOC7}/4-1"])
        self.assertEqual(sum(1 for x in led if "要人確認:H4" in x["note"]), 30)
        # 人の印は保つ。動かし直しても変わらない
        rows = htd.read_tsv(path, kozo.AUDIT_COLS)
        rows[1]["reviewer"], rows[1]["date"], rows[1]["note"] = "someone", "2026-12-09", "H4 0点 基本目標1の最初の施策。人が確認：一致"
        kozo.write_table(path, kozo.AUDIT_COLS, rows)
        with open(path, encoding="utf-8") as f:
            before = f.read()
        ki.kian(self.tmp, out=quiet)
        ki.ichiran_check(self.tmp, out=quiet, today="2026-12-10")
        with open(path, encoding="utf-8") as f:
            after = f.read()
        self.assertEqual(after.split("\n")[:2], before.split("\n")[:2])
        led2 = htd.read_tsv(path, kozo.AUDIT_COLS)
        # 人の印のある H4 の施策を持つ冊は、選び直さない
        h4b = sorted({x["row"].rsplit("/", 1)[0] for x in led2 if "要人確認:H4" in x["note"] and x["row"].startswith(DOC6)})
        self.assertEqual(h4b, [f"{DOC6}/1-1"])

    def test_h4_shogo(self):
        S = ks.load_old_sheet(self.tmp)
        s = next(r for r in S if (r["doc"], r["kihon_no"], r["no"]) == (DOC7, "3", "4"))
        s["kekka"] = "D" if s["kekka"] != "D" else "C"
        kozo.write_table(os.path.join(kozo.struct_dir(self.tmp), "senryaku-sheet.tsv"), ks.SHEET_COLS, S)
        out_path = os.path.join(self.tmp, "shogo.tsv")
        _, _, led, stats, items = ki.ichiran_check(self.tmp, out=quiet, shogo_path=out_path)
        self.assertEqual(len(htd.read_tsv(out_path, ki.SHOGO_COLS)), 1)
        self.assertEqual(stats["shogo"], 1)
        r = next(x for x in led if x["row"] == f"{DOC7}/3-4/R7")
        self.assertIn("要人確認:照合 (a) kekka", r["note"])
        self.assertIn("要人確認:H4 2点 照合で違いが出た施策", r["note"])

    def test_senryaku_check_keeps_ichiran(self):
        """施策検証シートの senryaku-check は、台帳の senryaku-ichiran の行を変えない。"""
        import test_kozo_senryaku as tks
        tmp = tempfile.mkdtemp(prefix="test-kozo-senryaku-ichiran-ks-")
        try:
            tks.make_sample(tmp)
            ks.kian(tmp, out=quiet)
            ks.senryaku_check(tmp, out=quiet, today="2026-11-28")
            path = os.path.join(kozo.struct_dir(tmp), "audit", "senryaku.tsv")
            rows = htd.read_tsv(path, kozo.AUDIT_COLS)
            x = dict(rows[0], key="fedcba9876543210", table=ki.TABLE, row=f"{DOC7}/1-1/R3", note="見本")
            kozo.write_table(path, kozo.AUDIT_COLS, rows + [x])
            ks.senryaku_check(tmp, out=quiet, today="2026-11-30")
            rows2 = htd.read_tsv(path, kozo.AUDIT_COLS)
            self.assertEqual(rows2, rows + [x])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_selftest(self):
        self.assertEqual(ki.selftest(self.tmp, out=quiet), 0)

    def test_selftest_sample(self):
        empty = tempfile.mkdtemp(prefix="test-kozo-senryaku-ichiran-empty-")
        try:
            self.assertEqual(ki.selftest(empty, out=quiet), 0)
        finally:
            shutil.rmtree(empty, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
