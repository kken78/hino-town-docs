"""tools/kozo_senryaku.py の検査（DOCS_SCHEMA.md §13.17・13.10）。ネットワークと PDF は使わない。

実行: python3 -B -m unittest discover -s tools
見本の原典の文字（text と text_raw）と読みの JSON は、この検査の中で一時の場所に作る（data/ には入れない）。
見本は、施策検証シートの字の形をまねて作ったもので、原典の値ではない。
"""
import copy
import json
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

DOC = "hyoka-r7-senryaku-kensho"
DOC1 = "hyoka-r4-senryaku-kensho"   # 1枚が1ページの報告書の見本（13.17 の表）

# 1ページの報告書の data/text_raw。1ページ目は表紙、2ページがシート
PAGES1_RAW = [
    """見本の報告書（1ページの形）
1""",
    """日野町くらし安心ひとづくり総合戦略 施策検証シート
基本目標№ 1 基本目標 見本の基本目標 取り組みの方向 見本の方向
取り組み№ 1 具体的な取り組み 見本の取り組み 担当部署 生涯学習課
指標名 見本の指標
基準値【R2】 27 回
目標値【R7】 60 回
年度 目標 実績 達成率
令和3年度 30 28 93.3%
令和4年度
40 41
回 回 100.0%
KPIの達成度【KPIが複数の場合は、平均点】 ① 96.7%
目標値【R5】 45 回
目標値【R6】 50 回
取り組み状況
・見本の状況。
A
・見本のコメント。
●実施していること
・見本の実施。
●実施できていないこと
・特になし
●実施が困難なこと
・特にありません
●基本目標、基本的方向を踏
まえて
・見本の踏まえて。
●今後の課題
・見本の課題。
・見本の今後。
30""",
]


def yomi1():
    k = dict(shihyo="見本の指標", kijun_midashi="基準値【R2】", kijun="27 回",
             mokuhyochi=[dict(midashi="目標値【R7】", atai="60 回")],
             rows=[dict(nendo="令和3年度", mokuhyo="30", jisseki="28", tasseiritsu="93.3%"),
                   dict(nendo="令和4年度", mokuhyo="40", jisseki="41", tasseiritsu="100.0%")],
             mokuhyochi_shita=[dict(midashi="目標値【R5】", atai="45 回"), dict(midashi="目標値【R6】", atai="50 回")])
    y = dict(pages=[2], kihon_no="1", kihon="見本の基本目標", no="1", name="見本の取り組み", houkou="見本の方向",
             tantou="生涯学習課", tasseido="96.7%", kpi=[k], naibu=empty_naibu(),
             gaibu=dict(kekka="A", comment=["見本のコメント。"]), bunya=[], memo="")
    y["naibu"].update(jokyo=["見本の状況。"], kongo=["見本の今後。"], seika=["見本の実施。"], dekiteinai=["特になし"],
                      konnan=["特にありません"], fumaete=["見本の踏まえて。"], kadai=["見本の課題。"])
    return {2: y}

# data/text_raw（書かれた順）。1ページ目は表紙、2〜3ページと4〜5ページがシート
PAGES_RAW = [
    """見本の報告書
1""",
    """日野町くらし安心ひとづくり総合戦略 施策検証シート
基本目標№ 1 基本目標 見本の基本目標
取り組み№ 1 具体的な取り組み 見本の取り組み
指標名
見本の指標
基準値【R2】 27 回
年度 目標 実績 達成率
令和３年度
32 26 81.3%
令和7年度
52 30
57.7%
KPIの達成度【KPIが複数の場合は、平均点】 ① 57.7%
回 回
10""",
    """取り組みの方向 見本の方向
担当部署 生涯学習課
学校教育課
質的検証
取り組み状況
・見本の取り組み状況の一つめの文で
す。
・見本の二つめ。
B
・見本のコメントです。
●実施したことの成果や効果
・見本の成果。
●実施できていないこと
・特になし
●実施が困難なこと
・特になし
●基本目標、基本的方向を踏まえて
・見本の踏まえて。
●今後の課題
・見本の課題。
・見本の今後の取り組み。
11""",
    """令和３年度
900 950 100.0%
令和7年度
1,000 990
99.0%
日野町くらし安心ひとづくり総合戦略 施策検証シート
基本目標№ 1 基本目標 見本の基本目標
取り組み№ 2 具体的な取り組み 見本の二つめの取り組み
指標名 見本の重さ
基準値【R1】 805
年度 目標 実績 達成率
kg
KPIの達成度【KPIが複数の場合は、平均点】
① 99.0%
kg kg
12""",
    """取り組みの方向 見本の方向
担当部署 図書館
質的検証
取り組み状況
・見本の状況。
A
・見本のコメントの一つめ。
また、続きの文。
●実施していること
・見本の実施。
●実施できていないこと・実施が困難なこと
・見本のできていないこと。
●基本目標、基本的方向を踏まえて
・見本の踏まえて二。
●今後の課題
・見本の課題二。
・見本の今後二。
13""",
]


def text_of(raw_pages):
    """data/text（既定の取り出し）の見本。担当部署の欄の字は、それぞれ1つの行に出る。"""
    out = []
    for p in raw_pages:
        p = p.replace("担当部署 生涯学習課\n学校教育課", "担当部署\n\n生涯学習課\n\n学校教育課")
        p = p.replace("担当部署 図書館", "担当部署\n\n図書館")
        out.append(p)
    return out


def empty_naibu():
    return {k: [] for k in ("jokyo", "kongo", "seika", "dekiteinai", "konnan", "fumaete", "kadai")}


def yomi_sheets():
    s1 = dict(pages=[2, 3], kihon_no="1", kihon="見本の基本目標", no="1", name="見本の取り組み", houkou="見本の方向",
              tantou="生涯学習課", tasseido="57.7%",
              kpi=[dict(shihyo="見本の指標", kijun_midashi="基準値【R2】", kijun="27 回",
                        rows=[dict(nendo="令和３年度", mokuhyo="32", jisseki="26", tasseiritsu="81.3%"),
                              dict(nendo="令和7年度", mokuhyo="52", jisseki="30", tasseiritsu="57.7%")])],
              naibu=empty_naibu(), gaibu=dict(kekka="B", comment=["見本のコメントです。"]),
              bunya=[dict(no="①", shisaku="(1)", mayoi="", riyu="")], memo="")
    s1["naibu"].update(jokyo=["見本の取り組み状況の一つめの文です。", "見本の二つめ。"], kongo=["見本の今後の取り組み。"],
                       seika=["見本の成果。"], dekiteinai=["特になし"], konnan=["特になし"],
                       fumaete=["見本の踏まえて。"], kadai=["見本の課題。"])
    s2 = dict(pages=[4, 5], kihon_no="1", kihon="見本の基本目標", no="2", name="見本の二つめの取り組み",
              houkou="見本の方向", tantou="図書館", tasseido="99.0%",
              kpi=[dict(shihyo="見本の重さ", kijun_midashi="基準値【R1】", kijun="805 kg",
                        rows=[dict(nendo="令和３年度", mokuhyo="900", jisseki="950", tasseiritsu="100.0%"),
                              dict(nendo="令和7年度", mokuhyo="1,000", jisseki="990", tasseiritsu="99.0%")])],
              naibu=empty_naibu(), gaibu=dict(kekka="A", comment=["見本のコメントの一つめ。", "また、続きの文。"]),
              bunya=[], memo="")
    s2["naibu"].update(jokyo=["見本の状況。"], kongo=["見本の今後二。"], seika=["見本の実施。"],
                       dekiteinai=["見本のできていないこと。"], fumaete=["見本の踏まえて二。"], kadai=["見本の課題二。"])
    return {2: s1, 4: s2}


TANTOU = {DOC: {2: ["生涯学習課", "学校教育課"], 4: ["図書館"]}, DOC1: {2: ["生涯学習課"]}}


def write_tantou(root, a=None, b=None):
    """担当部署の欄の読み（tantou-a.tsv・tantou-b.tsv）の見本。"""
    for who, t in (("a", a or TANTOU), ("b", b or TANTOU)):
        for doc, pages in t.items():
            rows = [dict(page=str(p), n=str(n), ji=j, memo="") for p, xs in sorted(pages.items())
                    for n, j in enumerate(xs, 1)]
            kozo.write_table(os.path.join(root, "data", "struct", "yomi", "senryaku", doc, f"tantou-{who}.tsv"),
                             ks.TANTOU_YOMI_COLS, rows)


def make_sample(root, raw_pages=None, text_pages=None, yomi_a=None, yomi_b=None):
    raw_pages = raw_pages or PAGES_RAW
    text_pages = text_pages or text_of(raw_pages)
    for d in ("text", "text_raw"):
        os.makedirs(os.path.join(root, "data", d), exist_ok=True)
    os.makedirs(os.path.join(root, "data", "struct", "audit"), exist_ok=True)
    with open(os.path.join(root, "data", "text_raw", DOC + ".txt"), "w", encoding="utf-8") as f:
        f.write("\f".join(raw_pages) + "\f")
    with open(os.path.join(root, "data", "text", DOC + ".txt"), "w", encoding="utf-8") as f:
        f.write("\f".join(text_pages) + "\f")
    yd = os.path.join(root, "data", "struct", "yomi", "senryaku", DOC)
    os.makedirs(yd, exist_ok=True)
    a = yomi_a or yomi_sheets()
    b = yomi_b or yomi_sheets()
    # b は、外部検証のコメントの区切りだけが違う（字は同じ）
    if yomi_b is None:
        b[4]["gaibu"]["comment"] = ["見本のコメントの一つめ。また、続きの文。"]
    for who, ys in (("a", a), ("b", b)):
        for page, y in ys.items():
            with open(os.path.join(yd, f"{who}-p{page:03d}.json"), "w", encoding="utf-8") as f:
                json.dump(y, f, ensure_ascii=False)
    # 1ページの報告書
    with open(os.path.join(root, "data", "text_raw", DOC1 + ".txt"), "w", encoding="utf-8") as f:
        f.write("\f".join(PAGES1_RAW) + "\f")
    with open(os.path.join(root, "data", "text", DOC1 + ".txt"), "w", encoding="utf-8") as f:
        f.write("\f".join(p.replace("担当部署 生涯学習課", "担当部署\n\n生涯学習課") for p in PAGES1_RAW) + "\f")
    yd1 = os.path.join(root, "data", "struct", "yomi", "senryaku", DOC1)
    os.makedirs(yd1, exist_ok=True)
    for who in ("a", "b"):
        for page, y in yomi1().items():
            with open(os.path.join(yd1, f"{who}-p{page:03d}.json"), "w", encoding="utf-8") as f:
                json.dump(y, f, ensure_ascii=False)
    write_tantou(root)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="test-kozo-senryaku-")
        make_sample(self.tmp)
        ks.kian(self.tmp, out=lambda *a: None)
        self.S, self.K, self.B = self.only(DOC, *ks.load_all(self.tmp))
        self.S1, self.K1, self.B1 = self.only(DOC1, *ks.load_all(self.tmp))
        self.T = kozo.load_table(self.tmp, "senryaku-tantou")

    @staticmethod
    def only(doc, S, K, B):
        return [r for r in S if r["doc"] == doc], [r for r in K if r["doc"] == doc], [r for r in B if r["doc"] == doc]

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def res(self, S=None, K=None, B=None, T=None):
        return ks.check((S if S is not None else self.S) + self.S1, (K if K is not None else self.K) + self.K1,
                        (B if B is not None else self.B) + self.B1, ks.Src(self.tmp),
                        T if T is not None else self.T)[0]

    def fails(self, key, **kw):
        return [c for c, _ in self.res(**kw)[key]["fails"]]


class TestKian(Base):
    def test_counts(self):
        self.assertEqual(len(self.S), 2)
        self.assertEqual(len(self.K), 6)
        self.assertEqual([r["nendo"] for r in self.K[:3]], ["基準値【R2】", "令和３年度", "令和7年度"])
        self.assertEqual([r["shu"] for r in self.K[:3]], ["kijun", "nendo", "nendo"])
        self.assertEqual(self.K[0]["jisseki"], "27 回")
        self.assertEqual(len([r for r in self.B if r["page"] == "2"]), 9)

    def test_sheet(self):
        s1, s2 = self.S
        self.assertNotIn("tantou", s1)
        self.assertEqual([(r["page"], r["n"], r["ji"]) for r in self.T if r["doc"] == DOC],
                         [("2", "1", "生涯学習課"), ("2", "2", "学校教育課"), ("4", "1", "図書館")])
        self.assertEqual((s1["insatsu_page"], s2["insatsu_page"]), ("10", "12"))
        self.assertEqual((s1["kekka"], s2["kekka"], s2["tasseido"]), ("B", "A", "99.0%"))
        self.assertEqual(s1["note"], "")
        self.assertIn("欄の見出しが決まりと違う：「●実施していること」・「●実施できていないこと・実施が困難なこと」", s2["note"])
        # まとめた見出しが表す2つの決まりの見出しは「決まりの見出しが無い」に挙げない
        self.assertIn("決まりの見出しが無い：「●実施したことの成果や効果」", s2["note"])
        self.assertNotIn("「●実施が困難なこと」", s2["note"])

    def test_tani(self):
        got = [(r["page"], r["nendo"], r["tani"]) for r in self.K if r["tani"]]
        self.assertEqual(got, [("2", "令和7年度", "回"), ("4", "令和7年度", "kg")])
        self.assertIn("基準値の数と単位は data/text_raw で離れている", self.K[3]["note"])

    def test_tani_rule(self):
        self.assertEqual(ks.tani_of("27 回", {"回"}), ("回", ""))
        t, n = ks.tani_of("16 自治会(累計)", {"自治会", "人"})
        self.assertEqual(t, "自治会")
        self.assertEqual(n, "基準値の字の単位「自治会(累計)」の、括弧の字を除いた「自治会」が、単位の字の行にある")
        t, n = ks.tani_of("0 社・団体（累計）", {"件", "社・団体"})
        self.assertEqual(t, "社・団体")
        self.assertEqual(ks.tani_of("16 自治会(累計)", {"自治会(累計)"}), ("自治会(累計)", ""))
        t, n = ks.tani_of("16 自治会(累計)", {"人"})
        self.assertEqual(t, "")
        self.assertIn("単位の字の行に無い", n)
        t, n = ks.tani_of("5 (累計)", {"人"})
        self.assertEqual(t, "")

    def test_split_comment(self):
        c = [r for r in self.B if r["page"] == "4" and r["ran"] == "comment"]
        self.assertEqual([r["line"] for r in c], ["見本のコメントの一つめ。", "また、続きの文。"])
        self.assertIn("項目の区切りは2人の読みで違う（a の 2、b の 1）", c[0]["note"])
        # まとめた見出しのシートは、項目を dekiteinai と konnan の両方に入れ、注を書く
        de = [r for r in self.B if r["page"] == "4" and r["ran"] == "dekiteinai"]
        ko = [r for r in self.B if r["page"] == "4" and r["ran"] == "konnan"]
        self.assertEqual([r["line"] for r in de], ["見本のできていないこと。"])
        self.assertEqual([r["line"] for r in ko], ["見本のできていないこと。"])
        for r in de + ko:
            self.assertEqual(r["note"], "原典では、見出し「●実施できていないこと・実施が困難なこと」の下に、ひとまとめに書かれている")
        self.assertFalse([r for r in self.B if r["page"] == "2" and "ひとまとめ" in r["note"]])

    def test_matome_check(self):
        """まとめた見出しの注を消す・片方の欄の項目を変えると、段1 で合わない。"""
        B = copy.deepcopy(self.B)
        ko = next(r for r in B if r["page"] == "4" and r["ran"] == "konnan")
        ko["note"] = ""
        self.assertIn("note", self.fails(ks.bid(ko), B=B))
        B = copy.deepcopy(self.B)
        ko = next(r for r in B if r["page"] == "4" and r["ran"] == "konnan")
        ko["line"] = "見本の課題二。"
        self.assertTrue(self.fails(ks.bid(ko), B=B))
        # まとめた見出しでないシートに注を付けると合わない
        B = copy.deepcopy(self.B)
        r2 = next(r for r in B if r["page"] == "2" and r["ran"] == "dekiteinai")
        r2["note"] = "原典では、見出し「●実施できていないこと・実施が困難なこと」の下に、ひとまとめに書かれている"
        self.assertIn("note", self.fails(ks.bid(r2), B=B))

    def test_dup_note(self):
        """同じ欄に同じ字の項目があるシートは、シートの note に注を書き、段1 で確かめる。"""
        self.assertEqual(ks.dup_note([("kongo", 1, "あ"), ("kongo", 2, "い"), ("kongo", 3, "あ"), ("kongo", 4, "い")]),
                         "同じ欄に同じ字の項目がある：kongo 1・3、kongo 2・4")
        self.assertEqual(ks.dup_note([("kongo", 1, "あ"), ("kadai", 1, "あ")]), "")
        S = copy.deepcopy(self.S)
        S[0]["note"] = "同じ欄に同じ字の項目がある：kongo 1・2"
        self.assertIn("note", self.fails(ks.sid(S[0]), S=S))

    def test_disagreement_not_written(self):
        b = yomi_sheets()
        b[4]["gaibu"]["comment"] = ["見本のコメントの一つめ。また、続きの文。"]
        b[2]["kpi"][0]["rows"][1]["jisseki"] = "31"
        b[2]["naibu"]["kadai"] = ["見本の課題とは違う字。"]
        make_sample(self.tmp, yomi_b=b)
        ks.kian(self.tmp, out=lambda *a: None)
        S, K, B = self.only(DOC, *ks.load_all(self.tmp))
        r = next(x for x in K if x["page"] == "2" and x["nendo"] == "令和7年度")
        self.assertEqual(r["jisseki"], "")
        self.assertIn("jisseki は2人の読みが違う（a「30」、b「31」）。書いていない", r["note"])
        k = next(x for x in B if x["page"] == "2" and x["ran"] == "kadai")
        self.assertEqual(k["line"], "")
        res, _ = ks.check(S + self.S1, K + self.K1, B + self.B1, ks.Src(self.tmp))
        self.assertIn("note", [c for c, _ in res[ks.kid(r)]["fails"]])
        self.assertIn("note", [c for c, _ in res[ks.bid(k)]["fails"]])

    def test_human_decided_kept(self):
        """2人の読みが違って空にした値に人が値を入れると、動かし直しても保ち、段1 で合わないとしない（13.17 の「人が決めた値」）。"""
        b = yomi_sheets()
        b[4]["gaibu"]["comment"] = ["見本のコメントの一つめ。また、続きの文。"]
        b[2]["kpi"][0]["rows"][1]["jisseki"] = "31"
        b[2]["naibu"]["kadai"] = ["見本の課題とは違う字。"]
        make_sample(self.tmp, yomi_b=b)
        ks.kian(self.tmp, out=lambda *a: None)
        sd = kozo.struct_dir(self.tmp)
        S, K, B = ks.load_all(self.tmp)
        r = next(x for x in K if x["doc"] == DOC and x["page"] == "2" and x["nendo"] == "令和7年度")
        k = next(x for x in B if x["doc"] == DOC and x["page"] == "2" and x["ran"] == "kadai")
        # note の「人が画像で決めた：」が無ければ、表に書いた値は動かし直しで空に戻る
        r["jisseki"] = "30"
        kozo.write_table(os.path.join(sd, "senryaku-kpi.tsv"), ks.KPI_COLS, K)
        ks.kian(self.tmp, out=lambda *a: None)
        _, K, _ = ks.load_all(self.tmp)
        r = next(x for x in K if ks.kid(x) == ks.kid(r))
        self.assertEqual(r["jisseki"], "")
        # 人が決めた値と note を書く
        r["jisseki"] = "30"
        r["note"] += "。人が画像で決めた：jisseki はページの字（2026-11-29、someone）"
        k["line"] = "見本の課題。"
        k["note"] += "。人が画像で決めた：line は a の読みの字（2026-11-29、someone）"
        kozo.write_table(os.path.join(sd, "senryaku-kpi.tsv"), ks.KPI_COLS, K)
        kozo.write_table(os.path.join(sd, "senryaku-bun.tsv"), ks.BUN_COLS, B)
        with open(os.path.join(sd, "senryaku-kpi.tsv"), encoding="utf-8") as f:
            kpi_before = f.read()
        with open(os.path.join(sd, "senryaku-bun.tsv"), encoding="utf-8") as f:
            bun_before = f.read()
        ks.kian(self.tmp, out=lambda *a: None)
        with open(os.path.join(sd, "senryaku-kpi.tsv"), encoding="utf-8") as f:
            self.assertEqual(f.read(), kpi_before)
        with open(os.path.join(sd, "senryaku-bun.tsv"), encoding="utf-8") as f:
            self.assertEqual(f.read(), bun_before)
        S, K, B = ks.load_all(self.tmp)
        res, _ = ks.check(S, K, B, ks.Src(self.tmp))
        self.assertEqual(res[ks.kid(r)]["fails"], [])
        self.assertFalse(res[ks.kid(r)]["agree"])
        self.assertEqual(res[ks.bid(k)]["fails"], [])
        # 人が入れた値も、原典の文字との照合（(2)・(3)）は受ける
        k2 = next(x for x in B if ks.bid(x) == ks.bid(k))
        k2["line"] = "見本の課題とは違う字。"
        res, _ = ks.check(S, K, B, ks.Src(self.tmp))
        self.assertIn("line", [c for c, _ in res[ks.bid(k2)]["fails"]])
        # 人の確認の印は、key が同じなら動かし直しても保つ
        k2["line"] = "見本の課題。"
        ks.senryaku_check(self.tmp, out=lambda *a: None, today="2026-11-28")
        path = os.path.join(sd, "audit", "senryaku.tsv")
        rows = htd.read_tsv(path, kozo.AUDIT_COLS)
        for x in rows:
            if x["row"] in (ks.kid(r), ks.bid(k)):
                self.assertEqual(x["checked"], "" if x["table"] == "senryaku-kpi" else "✓")
                x["checked"], x["reviewer"], x["date"] = "✓", "someone", "2026-11-29"
                x["note"] = "人が確認：値を入れた（2026-11-29）"
        kozo.write_table(path, kozo.AUDIT_COLS, rows)
        with open(path, encoding="utf-8") as f:
            before = f.read()
        ks.kian(self.tmp, out=lambda *a: None)
        ks.senryaku_check(self.tmp, out=lambda *a: None, today="2026-11-30")
        with open(path, encoding="utf-8") as f:
            self.assertEqual(f.read(), before)

    def test_head_in_line(self):
        """行の途中にある見出しも見出しとして読む（13.17 の「見出しの読み方」）。"""
        raw = list(PAGES_RAW)
        raw[2] = raw[2].replace("・見本のコメントです。\n●実施したことの成果や効果", "・見本のコメントです。●実施したことの成果や効果")
        self.assertIn("。●実施したこと", raw[2])
        make_sample(self.tmp, raw_pages=raw)
        ks.kian(self.tmp, out=lambda *a: None)
        S, K, B = self.only(DOC, *ks.load_all(self.tmp))
        self.assertEqual(S[0]["note"], "")
        self.assertIn("●実施したことの成果や効果", ks.heads(ks.Pages(self.tmp, DOC), 2))
        res, _ = ks.check(S + self.S1, K + self.K1, B + self.B1, ks.Src(self.tmp))
        self.assertEqual({k: v["fails"] for k, v in res.items() if v["fails"]}, {})

    def test_tantou_disagree(self):
        # 欄の字が2人で違う欄は空にして note に書く。欄の数が違うシートは行を書かず、シートの note に書く
        write_tantou(self.tmp, b={DOC: {2: ["生涯学習課", "学校教育館"], 4: ["図書館", "見本課"]}, DOC1: TANTOU[DOC1]})
        ks.kian(self.tmp, out=lambda *a: None)
        S, K, B = ks.load_all(self.tmp)
        T = kozo.load_table(self.tmp, "senryaku-tantou")
        t2 = [r for r in T if r["doc"] == DOC and r["page"] == "2"]
        self.assertEqual([r["ji"] for r in t2], ["生涯学習課", ""])
        self.assertIn("ji は2人の読みが違う（a「学校教育課」、b「学校教育館」）", t2[1]["note"])
        self.assertFalse([r for r in T if r["doc"] == DOC and r["page"] == "4"])
        s4 = next(r for r in S if r["doc"] == DOC and r["page"] == "4")
        self.assertIn("担当部署の欄の数は2人の読みが違う（a 1、b 2）", s4["note"])
        res, _ = ks.check(S, K, B, ks.Src(self.tmp), T)
        self.assertIn("ji", [c for c, _ in res[ks.tid(t2[1])]["fails"]])
        self.assertIn("tantou", [c for c, _ in res[ks.sid(s4)]["fails"]])
        # 人が画像で決めた値は、動かし直しても保つ（欄の数が違うシートも）
        path = os.path.join(kozo.struct_dir(self.tmp), "senryaku-tantou.tsv")
        hn = "人が画像で決めた：ji はページの字（2026-11-29、someone）"
        for r in T:
            if r is t2[1]:
                r["ji"], r["note"] = "学校教育課", ks.join_note(r["note"], hn)
        T.append(dict(doc=DOC, page="4", n="1", ji="図書館", note=hn))
        kozo.write_table(path, ks.TANTOU_COLS, T)
        ks.kian(self.tmp, out=lambda *a: None)
        T2 = kozo.load_table(self.tmp, "senryaku-tantou")
        self.assertEqual([(r["page"], r["ji"]) for r in T2 if r["doc"] == DOC], [("2", "生涯学習課"), ("2", "学校教育課"),
                                                                                 ("4", "図書館")])
        S, K, B = ks.load_all(self.tmp)
        res, _ = ks.check(S, K, B, ks.Src(self.tmp), T2)
        bad = {k: v["fails"] for k, v in res.items() if v["fails"] and k.startswith(DOC + "/")}
        self.assertEqual(bad, {})

    def test_tantou_place(self):
        out = os.path.join(self.tmp, "out")
        os.makedirs(out)
        for who in "ab":
            with open(os.path.join(out, f"{who}-taba-1.tsv"), "w", encoding="utf-8") as f:
                f.write("doc\tpage\tn\tji\tmemo\n")
                f.write(f"{DOC}\t2\t1\t生涯学習課\t\n{DOC}\t2\t2\t学校教育課\t\n{DOC}\t4\t\t\t字のある欄が無い\n")
                f.write(f"{DOC1}\t2\t1\t生涯学習課\t\n")
        ks.place_tantou_yomi(self.tmp, out, out=lambda *a: None)
        rows = htd.read_tsv(os.path.join(ks.yomi_dir(self.tmp, DOC), "tantou-b.tsv"), ks.TANTOU_YOMI_COLS)
        self.assertEqual([(r["page"], r["n"], r["ji"]) for r in rows], [("2", "1", "生涯学習課"), ("2", "2", "学校教育課")])
        # 束のシートが抜けていれば止まる
        with open(os.path.join(out, "a-taba-1.tsv"), "w", encoding="utf-8") as f:
            f.write("doc\tpage\tn\tji\tmemo\n" + f"{DOC}\t2\t1\t生涯学習課\t\n{DOC1}\t2\t1\t生涯学習課\t\n")
        with self.assertRaises(kozo.Stop):
            ks.place_tantou_yomi(self.tmp, out, out=lambda *a: None)

    def test_tantou_leak(self):
        # 2人とも同じ欄を読み落とすと、漏れの照らし合わせで合わない
        T = [r for r in self.T if not (r["doc"] == DOC and r["page"] == "2" and r["n"] == "2")]
        write_tantou(self.tmp, a={DOC: {2: ["生涯学習課"], 4: ["図書館"]}, DOC1: TANTOU[DOC1]},
                     b={DOC: {2: ["生涯学習課"], 4: ["図書館"]}, DOC1: TANTOU[DOC1]})
        res = self.res(T=T)
        t = next(r for r in T if r["doc"] == DOC and r["page"] == "2")
        self.assertTrue(any("学校教育課" in m for _, m in res[ks.tid(t)]["fails"]))


class TestOnePage(Base):
    def test_sheet(self):
        self.assertEqual(len(self.S1), 1)
        s = self.S1[0]
        self.assertEqual((s["houkou"], s["tasseido"], s["kekka"], s["insatsu_page"]), ("見本の方向", "96.7%", "A", "30"))
        self.assertEqual([r["ji"] for r in self.T if r["doc"] == DOC1], ["生涯学習課"])
        self.assertEqual(s["note"], "")   # 令和4年度の seika の決まりの字は「●実施していること」。⑤の見出しの折り返しはつなぐ

    def test_kpi_rows(self):
        got = [(r["shu"], r["nendo"], r["mokuhyo"], r["jisseki"], r["tani"]) for r in self.K1]
        self.assertEqual(got, [("kijun", "基準値【R2】", "", "27 回", ""), ("mokuhyochi", "目標値【R7】", "60 回", "", ""),
                               ("nendo", "令和3年度", "30", "28", ""), ("nendo", "令和4年度", "40", "41", "回"),
                               ("mokuhyochi_shita", "目標値【R5】", "45 回", "", ""),
                               ("mokuhyochi_shita", "目標値【R6】", "50 回", "", "")])

    def test_clean_and_source(self):
        res = self.res()
        self.assertEqual({k: v["fails"] for k, v in res.items() if v["fails"]}, {})
        code, _, led, _ = ks.senryaku_check(self.tmp, out=lambda *a: None, today="2026-11-28")
        self.assertEqual({r["source"] for r in led if r["row"].startswith(DOC1)}, {f"{DOC1} p.2"})
        self.assertTrue(all(r["checked"] == "✓" for r in led if r["row"].startswith(DOC1)))

    def test_moku_change(self):
        K1 = copy.deepcopy(self.K1)
        K1[1]["mokuhyo"] = "61 回"
        res = ks.check(self.S + self.S1, self.K + K1, self.B + self.B1, ks.Src(self.tmp))[0]
        self.assertTrue(res[ks.kid(K1[1])]["fails"])


class TestCheck(Base):
    def test_clean(self):
        self.assertEqual({k: v["fails"] for k, v in self.res().items() if v["fails"]}, {})

    def test_tantou_drop(self):
        T = [r for r in self.T if not (r["doc"] == DOC and r["page"] == "2" and r["n"] == "2")]
        t = next(r for r in T if r["doc"] == DOC and r["page"] == "2")
        self.assertIn("n", [c for c, _ in self.res(T=T)[ks.tid(t)]["fails"]])

    def test_tantou_text(self):
        T = copy.deepcopy(self.T)
        t = next(r for r in T if r["doc"] == DOC)
        t["ji"] = "生涯学習館"
        f = self.res(T=T)[ks.tid(t)]["fails"]
        self.assertTrue(any("text_raw に無い" in m for _, m in f))

    def test_swap(self):
        K = copy.deepcopy(self.K)
        K[1]["mokuhyo"], K[1]["jisseki"] = K[1]["jisseki"], K[1]["mokuhyo"]
        f = self.fails(ks.kid(K[1]), K=K)
        self.assertIn("mokuhyo", f)

    def test_bun_drop(self):
        B = [r for r in self.B if not (r["page"] == "2" and r["ran"] == "jokyo" and r["n"] == "1")]
        r = next(x for x in B if x["page"] == "2" and x["ran"] == "jokyo")
        self.assertTrue(self.fails(ks.bid(r), B=B))

    def test_bun_text(self):
        B = copy.deepcopy(self.B)
        B[0]["line"] = B[0]["line"] + "あ"
        self.assertIn("line", self.fails(ks.bid(B[0]), B=B))

    def test_sheet_count(self):
        S = self.S[:1]
        self.assertIn("page", self.fails(ks.sid(S[0]), S=S))


class TestAudit(Base):
    def test_audit_and_rerun(self):
        code, _, led, stats = ks.senryaku_check(self.tmp, out=lambda *a: None, today="2026-11-28")
        self.assertEqual(code, 0)
        self.assertEqual(len(led), len(self.S + self.S1) + len(self.K + self.K1) + len(self.B + self.B1) + len(self.T))
        self.assertEqual(stats["ng"], 0)
        self.assertEqual(stats["ai"], len(self.K + self.K1) + len(self.T))
        ai = ("senryaku-kpi", "senryaku-tantou")
        self.assertTrue(all(r["reviewer"] == "auto:ai" for r in led if r["table"] in ai))
        self.assertTrue(all(r["reviewer"] == "auto:pdftext" for r in led if r["table"] not in ai))
        self.assertIn(f"{DOC}/2/1", [r["row"] for r in led if r["table"] == "senryaku-tantou"])
        # 担当部署の欄：欄が2つ以上のシートを報告書ごとに1枚
        h4t = sorted({r["row"] for r in led if "要人確認:H4 担当部署の欄 欄が2つ以上" in r["note"]})
        self.assertEqual(h4t, [f"{DOC}/2/1", f"{DOC}/2/2"])
        # H4：指標の数が同じなので点の大きいほう（担当部署2つ）、残りの1枚は見出しが違うシート
        h4 = sorted({r["row"].split("/")[1] for r in led if "要人確認:H4" in r["note"] and r["row"].startswith(DOC)})
        self.assertEqual(h4, ["2", "4"])
        self.assertEqual(next(r for r in led if r["row"].startswith(DOC))["source"], f"{DOC} p.2-3")
        path = os.path.join(kozo.struct_dir(self.tmp), "audit", "senryaku.tsv")
        rows = htd.read_tsv(path, kozo.AUDIT_COLS)
        rows[0]["reviewer"], rows[0]["date"], rows[0]["note"] = "someone", "2026-11-29", "人が確認：一致"
        kozo.write_table(path, kozo.AUDIT_COLS, rows)
        with open(path, encoding="utf-8") as f:
            before = f.read()
        ks.kian(self.tmp, out=lambda *a: None)
        ks.senryaku_check(self.tmp, out=lambda *a: None, today="2026-11-30")
        with open(path, encoding="utf-8") as f:
            self.assertEqual(f.read(), before)

    def test_h4_kept_after_human(self):
        """H4 のシートに人の確認の印が付いた報告書は、選び直さない（13.17 の段4）。"""
        S, K, B = ks.load_all(self.tmp)
        res, sp = ks.check(S, K, B, ks.Src(self.tmp))
        led, _, h4 = ks.audit(S, K, B, res, sp, [], "2026-11-28")
        self.assertEqual(sorted(p for d, p in h4 if d == DOC), [2, 4])
        for r in led:
            if r["row"] == f"{DOC}/4":
                r["checked"], r["reviewer"], r["date"] = "✓", "someone", "2026-11-29"
                r["note"] = "H4 9点 欄の見出しが決まりと違う（指標 1）。人が確認：一致（2026-11-29）"
        led2, _, h4b = ks.audit(S, K, B, res, sp, led, "2026-11-30")
        self.assertEqual(sorted(p for d, p in h4b if d == DOC), [4])
        self.assertEqual(h4b[(DOC, 4)][0], "欄の見出しが決まりと違う")
        self.assertEqual(sorted(p for d, p in h4b if d == DOC1), sorted(p for d, p in h4 if d == DOC1))
        self.assertFalse([r for r in led2 if r["row"].startswith(f"{DOC}/2") and "H4" in r["note"]])
        # 人が追加で確認したシート（「H4 追加 <枠の種類>」）も保つ
        for r in led2:
            if r["row"] == f"{DOC}/2":
                r["checked"], r["reviewer"], r["date"] = "✓", "someone", "2026-11-29"
                r["note"] = "H4 追加 指標が最も多い（見本）。人が確認：一致（2026-11-29）"
        _, _, h4c = ks.audit(S, K, B, res, sp, led2, "2026-11-30")
        self.assertEqual(sorted(p for d, p in h4c if d == DOC), [2, 4])
        self.assertEqual(h4c[(DOC, 2)][0], "指標が最も多い")

    def test_tantou_h4_jiki(self):
        T = copy.deepcopy(self.T)
        next(r for r in T if r["doc"] == DOC and r["page"] == "4")["ji"] = "R3：図書館"
        h4t = ks.pick_tantou_h4(T, ks.Src(self.tmp), [])
        self.assertEqual(h4t[(DOC, 4)], "時期の字がある")
        self.assertEqual(h4t[(DOC, 2)], "欄が2つ以上")

    def test_carry_over_without_tantou(self):
        """列 tantou のある前の台帳のシートの行の人の印を、tantou を除いた key で引き継ぐ（13.17）。"""
        S, K, B = ks.load_all(self.tmp)
        res, sp = ks.check(S, K, B, ks.Src(self.tmp), self.T)
        led, _, _ = ks.audit(S, K, B, res, sp, [], "2026-11-28", self.T)
        r = next(x for x in led if x["row"] == f"{DOC}/2")
        cols = r["cols"].split(",")
        vals = r["value"].split("|")
        i = cols.index("tasseido")
        oc, ov = cols[:i] + ["tantou"] + cols[i:], vals[:i] + ["生涯学習課・学校教育課"] + vals[i:]
        old = dict(r, cols=",".join(oc), value="|".join(ov), checked="✓", reviewer="someone", date="2026-11-29",
                   note="人が確認：一致（2026-11-29）")
        old["key"] = kozo.row_key(old["table"], old["row"], old["cols"], old["value"], old["unit"], old["source"])
        auto = dict(old, row=f"{DOC}/4", reviewer="auto:pdftext")
        led2, _, _ = ks.audit(S, K, B, res, sp, [old, auto], "2026-11-30", self.T)
        n2 = next(x for x in led2 if x["row"] == f"{DOC}/2")
        self.assertEqual((n2["reviewer"], n2["note"]), ("someone", "人が確認：一致（2026-11-29）"))
        self.assertEqual(next(x for x in led2 if x["row"] == f"{DOC}/4")["reviewer"], "auto:pdftext")
        self.assertFalse([x for x in led2 if x["table"] == "senryaku-tantou" and x["reviewer"] == "someone"])

    def test_old_sheet_table(self):
        """列 tantou のある前の形の senryaku-sheet も読み、書くときは tantou を外す。"""
        path = os.path.join(kozo.struct_dir(self.tmp), "senryaku-sheet.tsv")
        rows = htd.read_tsv(path, ks.SHEET_COLS)
        for r in rows:
            r["tantou"] = "見本課"
        kozo.write_table(path, ks.OLD_SHEET_COLS, rows)
        self.assertEqual(len(ks.load_all(self.tmp)[0]), len(rows))
        ks.kian(self.tmp, out=lambda *a: None)
        with open(path, encoding="utf-8") as f:
            self.assertEqual(f.readline().rstrip("\n").split("\t"), ks.SHEET_COLS)

    def test_selftest(self):
        self.assertEqual(ks.selftest(self.tmp, out=lambda *a: None), 0)



class TestHumanTani(unittest.TestCase):
    """人が決めた単位（13.17）：単位の字の行に数字が混じり、道具が tani を空にする行。"""

    def setUp(self):
        global PAGES1_RAW
        self.tmp = tempfile.mkdtemp(prefix="test-kozo-senryaku-tani-")
        save = PAGES1_RAW
        PAGES1_RAW = [x.replace("回 回 100.0%", "回 0 100.0%") for x in save]
        try:
            make_sample(self.tmp)
        finally:
            PAGES1_RAW = save
        ks.kian(self.tmp, out=lambda *a: None)
        self.sd = kozo.struct_dir(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def row(self, K):
        return next(x for x in K if x["doc"] == DOC1 and x["shu"] == "nendo" and x["nendo"] == "令和4年度")

    def put(self, tani, extra):
        S, K, B = ks.load_all(self.tmp)
        r = self.row(K)
        r["tani"] = tani
        r["note"] = ks.join_note(r["note"], extra)
        kozo.write_table(os.path.join(self.sd, "senryaku-kpi.tsv"), ks.KPI_COLS, K)
        return r

    def fails(self, r):
        S, K, B = ks.load_all(self.tmp)
        T = kozo.load_table(self.tmp, "senryaku-tantou")
        return [c for c, _ in ks.check(S, K, B, ks.Src(self.tmp), T)[0][ks.kid(r)]["fails"]]

    def test_blank_by_tool(self):
        _, K, _ = ks.load_all(self.tmp)
        r = self.row(K)
        self.assertEqual(r["tani"], "")
        self.assertIn("基準値の字の単位「回」が、単位の字の行に無い", r["note"])
        self.assertEqual(self.fails(r), [])

    def test_human_tani_kept_and_checked(self):
        hn = "人が画像で決めた：tani は目標と実績の数の下の字（2026-12-07、someone）"
        r = self.put("回", hn)
        with open(os.path.join(self.sd, "senryaku-kpi.tsv"), encoding="utf-8") as f:
            before = f.read()
        ks.kian(self.tmp, out=lambda *a: None)
        with open(os.path.join(self.sd, "senryaku-kpi.tsv"), encoding="utf-8") as f:
            self.assertEqual(f.read(), before)
        self.assertEqual(self.fails(r), [])
        _, _, led, _ = ks.senryaku_check(self.tmp, out=lambda *a: None, today="2026-12-07")
        x = next(x for x in led if x["row"] == ks.kid(r))
        self.assertEqual((x["checked"], x["unit"]), ("", "回"))
        self.assertTrue(x["note"].startswith("要人確認:段2 tani は人が画像で決めた値"))
        # 人の確認を書けば、動かし直しても保つ
        path = os.path.join(self.sd, "audit", "senryaku.tsv")
        with open(path, encoding="utf-8") as f:
            lines = f.read().split("\n")
        lines = [ln if ln.split("\t")[0] != x["key"] else "\t".join(ln.split("\t")[:7] + ["✓", "someone", "2026-12-07", "人が確認"])
                 for ln in lines]
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        _, _, led, _ = ks.senryaku_check(self.tmp, out=lambda *a: None, today="2026-12-08")
        x = next(x for x in led if x["row"] == ks.kid(r))
        self.assertEqual((x["checked"], x["reviewer"], x["note"]), ("✓", "someone", "人が確認"))

    def test_human_tani_with_other_char(self):
        # 目標と実績の数の下の字が違うときも、依頼者が決めた単位を書く（13.17。2026-12-07）
        hn = "人が画像で決めた：tani は目標の数の下の字で、実績の数の下の字は「0」（2026-12-07、someone）"
        r = self.put("回", hn)
        ks.kian(self.tmp, out=lambda *a: None)
        _, K, _ = ks.load_all(self.tmp)
        self.assertEqual(self.row(K)["tani"], "回")
        self.assertTrue(self.row(K)["note"].endswith(hn))
        self.assertEqual(self.fails(r), [])

    def test_human_tani_not_in_text(self):
        r = self.put("件", "人が画像で決めた：tani は目標と実績の数の下の字（2026-12-07、someone）")
        self.assertEqual(self.fails(r), ["tani"])

    def test_tani_without_human_note(self):
        r = self.put("回", "")
        self.assertEqual(self.fails(r), ["tani"])

    def test_kakunin_note_kept(self):
        hn = "人が画像で確かめた：数の下の字は、目標が「回」、実績が「0」で、単位が1つに決まらない（2026-12-07、someone）"
        r = self.put("", hn)
        ks.kian(self.tmp, out=lambda *a: None)
        _, K, _ = ks.load_all(self.tmp)
        self.assertEqual(self.row(K)["tani"], "")
        self.assertTrue(self.row(K)["note"].endswith(hn))
        self.assertEqual(self.fails(r), [])


if __name__ == "__main__":
    unittest.main()
