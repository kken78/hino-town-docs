"""tools/kozo_senryaku1.py の検査（DOCS_SCHEMA.md §13.18・13.10）。ネットワークと PDF は使わない。

実行: python3 -B -m unittest discover -s tools
見本のページの字は、第1期の施策検証シートの text_raw の字の形をまねて作ったもので、原典の値ではない。
data/struct/ に第1期の表があれば、表がページの画像の読み（data/struct/yomi/senryaku1/）から作り直した表と同じこと、
段1 の道具の selftest も確かめる。
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import kozo  # noqa: E402
import kozo_senryaku1 as k1  # noqa: E402
import kozo_senryaku1_yomi as y1  # noqa: E402

R2_PAGE = """日野町くらし安心ひとづくり総合戦略
施
策
検
証
シ
ー
ト
基本目標№
基本目標
基本的方向
施策№
施策内容
指標名
基準値
（H26)
0
人
担当部署
達成率
達成率
達成率
施策
②
・創業塾を実施し、創業に必要な知識の習得に努め
ました。
・情報提供しました。
③
・支援体制の充実に努めます。
基本目標
基本的方向
を踏まえて
の状況
④
《実施していること》
・創業塾を開催しました。
《実施できていないこと》
・検討ができていません。
《実施が困難なこと》
・特にありません。
⑤
《基本目標、基本的方向を踏まえて》
・情報発信していきます。
《今後の課題》
・検討する必要があります。
B
・講座のあり方を見直してくださ
い。
R2
60
人（累
計）
35
人（累
計）
58.3%
R1
60
人（累
計）
33
人（累
計）
55.0%
H30
60
人（累
計）
30
人（累
計）
50.0%
H29
60
人（累
計）
28
人（累
計）
46.7%
H28
40
人（累
計）
26
人（累
計）
65.0%
H27
20
人（累
計）
20
人（累
計）
100.0%
①重要業績評価指標（ＫＰＩ）
内部検証
外部検証
創業塾等の受講者数
【取り組み状況】
【今後の取り組み】
⑥検証
結果
コメント
商工観光課
目標
実績
目標
実績
目標
実績
1
まちの「たから」である「地域資源」を活かし、雇用の創出をめざします。
まちのたからで雇用を創る
○「地域資源」を活用し、創業と雇用に結びつけます。
1
施策
創業・第２創業の促進
・ワンストップ窓口を設置します。
32""".split("\n")

H27_PAGE = """日野町くらし安心ひとづくり総合戦略 施 策 検 証 シ ー ト
基本目標№
基本目標
基本的方向
施策№
施策内容
指標名
基準値
（H26)
544 人
担当部署
達成率 達成率 達成率
施策 ②
・商工会と連携しました。
③
・継続して取り組みます。
目標値
（H31） 550 人 532 人 96.7%
H31 550 人
H30 549 人
H29 547 人
H28 546 人
H27 545 人 532 人 97.6%
【取り組み状況】 【今後の取り組み】
⑥検証
結果 コメント
商工観光課
目標 実績 目標 実績 目標 実績
商工会会員数
1
4 施策 魅力ある商店づくりの促進
・商工会による経営指導を支援します。
①重要業績評価指標（ＫＰＩ） 内部検証 外部検証
まちのたからで雇用を創る
まちの「たから」である「地域資源」を活かし、雇用の創出をめざしま
す。
○「地域資源」を活用し、創業と雇用に結びつけます。
《基本目標、基本的方向を踏まえて》
・情報発信に努めていきます。
《今後の課題》
・付加価値を高める必要がありま
す。
B
・商店街の活性化に向けた意識啓発が必要です。
基本目標
基本的方
向を踏ま
えての状
況
④
《実施していること》
・経営指導を行いました。
《実施できていないこと》
・特にありません。
《実施が困難なこと》
・特にありません。
⑤
33""".split("\n")


class TestParts(unittest.TestCase):
    def test_tokens(self):
        t = k1.tokens(["R2", "60", "人（累", "計）", "35", "人（累", "計）", "58.3%"])
        self.assertEqual(t, [("Y", "R2"), ("N", "60"), ("U", "人（累計）"), ("N", "35"), ("U", "人（累計）"), ("R", "58.3%")])
        t = k1.tokens(["（H31） 21", "団体", "（累", "計）", "11", "団体", "（累", "計）", "52.4%"])
        self.assertEqual([k for k, _ in t], ["M", "N", "U", "N", "U", "R"])
        self.assertEqual(t[2][1], "団体（累計）")

    def test_kpi_groups(self):
        g = k1.kpi_groups(["H31 550 人", "H27 545 人 532 人 97.6%"])
        self.assertEqual(sorted(g), ["H27", "H31"])
        self.assertIsInstance(k1.kpi_groups(["H27 545 人 532 人"]), str)    # 達成率が無い
        self.assertIsInstance(k1.kpi_groups(["550 人", "H27 545 人"]), str)   # 年度の字の前に数
        self.assertIsInstance(k1.kpi_groups(["H27 1 人", "H27 2 人"]), str)   # 同じ年度が2回

    def test_kijun(self):
        self.assertEqual(k1.kijun_values(["3,789 人 327,000 千円"]), [("3,789", "人"), ("327,000", "千円")])
        self.assertEqual(k1.kijun_values(["8", "件（累計）"]), [("8", "件（累計）")])
        self.assertIsNone(k1.kijun_values(["小学３年生"]))

    def test_rate(self):
        self.assertTrue(k1.rate_ok("60", "35", "58.3%"))
        self.assertTrue(k1.rate_ok("18", "22", "122.2%"))       # 頭を打たない書き方
        self.assertTrue(k1.rate_ok("18", "22", "100.0%"))       # 100.0% で頭を打つ書き方
        self.assertFalse(k1.rate_ok("35", "60", "58.3%"))       # 目標と実績の入れ替え
        self.assertTrue(k1.rate_ok("0", "0", "0.0%"))
        self.assertFalse(k1.rate_ok("0", "3", "0.0%"))
        self.assertTrue(k1.rate_ok("1,300", "865", "66.5%"))

    def test_rate_gyaku(self):
        # 減らす指標の求め方（13.18 の (rg)）
        self.assertEqual(k1.rate_gyaku("13", "15", "84.6%"), ["sa"])             # (目標×2−実績)÷目標
        self.assertEqual(k1.rate_gyaku("0", "15", "0.0%"), ["gyaku"])             # 目標÷実績
        self.assertIn("gyaku", k1.rate_gyaku("133", "128", "100.0%"))             # 100.0% で頭を打つ
        self.assertIn("gyaku", k1.rate_gyaku("16", "0", "100.0%"))                # 実績が0
        self.assertEqual(k1.rate_gyaku("12.9", "12.6", "98.0%"), [])
        rows = [dict(shu="kijun", jisseki="32", mokuhyo=""), dict(shu="nendo", mokuhyo="30", jisseki="29"),
                dict(shu="mokuhyochi", mokuhyo="25", jisseki="29")]
        self.assertTrue(k1.herasu_of(rows)[0])
        rows[0]["jisseki"] = "20"
        self.assertFalse(k1.herasu_of(rows)[0])

    def test_ten1(self):
        self.assertEqual([k1.ten1_of(x) for x in ("100.0%", "99.9%", "58.3%", "9.9%", "0.0%", "122.2%")],
                         [10, 9, 5, 0, 0, 10])

    def test_kazoe(self):
        self.assertEqual(k1.kazoe_of("創業塾等の受講者数", ["人", "人（累計）"])[0], "ruikei")
        self.assertEqual(k1.kazoe_of("町営バス年間利用者数", ["人"])[0], "nenkan")
        self.assertEqual(k1.kazoe_of("乳幼児健診受診率", ["%"])[0], "wariai")
        self.assertEqual(k1.kazoe_of("消防団員数", ["人"])[0], "kimaranai")
        self.assertEqual(k1.kazoe_of("年間の数", ["人（累計）"])[0], "kimaranai")

    def test_items(self):
        self.assertEqual(k1.split_items(["・あい", "うえ", "・お"]), ["あいうえ", "お"])
        self.assertEqual(k1.split_items(["はじめの文", "つづき", "・次"]), ["はじめの文つづき", "次"])
        self.assertEqual(k1.split_items(["■見出し", "・項目"]), ["■見出し", "項目"])

    def test_head(self):
        self.assertEqual(k1.head_ran("《実施していること》"), ("seika", ""))
        self.assertEqual(k1.head_ran("≪今後の課題≫"), ("kadai", ""))
        self.assertEqual(k1.head_ran("実施していること》"), ("seika", "実施していること》"))
        self.assertEqual(k1.head_ran("《実施ができていないこと》"), ("dekiteinai", "《実施ができていないこと》"))
        self.assertIsNone(k1.head_ran("（所得制限なし）"))


class TestSheet(unittest.TestCase):
    def test_r2(self):
        o = k1.read_sheet(R2_PAGE, "r2")
        self.assertEqual(o["err"], [])
        self.assertEqual((o["kihon_no"], o["kihon"], o["no"], o["name"]), ("1", k1.KIHON["1"], "1", "創業・第２創業の促進"))
        self.assertEqual(o["kekka"], ["B"])
        self.assertEqual(o["tantou"], ["商工観光課"])
        self.assertEqual(o["shihyo_lines"], ["創業塾等の受講者数"])
        self.assertEqual(o["insatsu_page"], "32")
        self.assertEqual(o["stray"], [])
        self.assertEqual(k1.split_items(o["blocks"]["jokyo"]), ["創業塾を実施し、創業に必要な知識の習得に努めました。", "情報提供しました。"])
        self.assertEqual(k1.split_items(o["blocks"]["comment"]), ["講座のあり方を見直してください。"])
        g = k1.kpi_groups(o["kpi"])
        self.assertEqual(sorted(g), sorted(["R2", "R1", "H30", "H29", "H28", "H27"]))
        self.assertEqual([v for _, v in g["R2"]], ["60", "人（累計）", "35", "人（累計）", "58.3%"])

    def test_h27(self):
        o = k1.read_sheet(H27_PAGE, "h27")
        self.assertEqual(o["err"], [])
        self.assertEqual((o["kihon_no"], o["no"], o["name"]), ("1", "4", "魅力ある商店づくりの促進"))
        self.assertEqual(o["kekka"], ["B"])
        self.assertEqual(o["shihyo_lines"], ["商工会会員数"])
        self.assertEqual(o["insatsu_page"], "33")
        self.assertEqual(o["stray"], [])
        self.assertEqual(k1.split_items(o["blocks"]["kadai"]), ["付加価値を高める必要があります。"])
        self.assertEqual(k1.split_items(o["blocks"]["seika"]), ["経営指導を行いました。"])
        g = k1.kpi_groups(o["kpi"])
        self.assertEqual(sorted(g), sorted(["（H31）", "H31", "H30", "H29", "H28", "H27"]))
        self.assertTrue(k1.rate_ok("545", "532", "97.6%"))

    def test_r2_not_sheet(self):
        self.assertEqual(k1.read_sheet(["別のページ"], "r2")["err"], ["シートの題の行"])


class FakeK:
    """3人めの読みの見本（Kettei と同じ形）"""
    def __init__(self, rows):
        self.rows = rows
        self.used = set()

    def find(self, doc, page, mae, a, b, ato):
        for r in self.rows:
            if (r["a"], r["b"]) == (a, b):
                return r
        return None


class TestYomi(unittest.TestCase):
    def test_ran(self):
        self.assertEqual(y1.ran_of("②【取り組み状況】"), "jokyo")
        self.assertEqual(y1.ran_of("【取り組み状況】", "②"), "jokyo")
        self.assertEqual(y1.ran_of("③"), "kongo")
        self.assertEqual(y1.ran_of("④≪実施できていないこと≫"), "dekiteinai")
        self.assertEqual(y1.ran_of("《実施ができていないこと》"), "dekiteinai")
        self.assertEqual(y1.ran_of("実施していること》"), "seika")
        self.assertEqual(y1.ran_of("外部検証 コメント"), "comment")
        self.assertEqual(y1.ran_of("【担当課からのコメント】"), "tantouka")
        self.assertEqual(y1.ran_of("【評価が下がったことに対しての懇話会からの再コメント】"), "sai_sagatta")
        self.assertEqual(y1.ran_of("⑤（見出し無し）"), "n5")
        self.assertEqual(y1.ran_of("（KPIの見直し内容）見直した理由"), "minaoshi")
        self.assertEqual(y1.head_of("④≪実施していること≫"), "《実施していること》")

    def test_row_label(self):
        self.assertEqual(y1.row_label("kijun", ""), ("kijun", "基準値（H26）"))
        self.assertEqual(y1.row_label("基準値(H26)", ""), ("kijun", "基準値（H26）"))
        self.assertEqual(y1.row_label("年度", "H28"), ("nendo", "H28"))
        self.assertEqual(y1.row_label("nendo", "R2"), ("nendo", "R2"))
        self.assertEqual(y1.row_label("目標値（H31）", "H31"), ("mokuhyochi", "目標値（H31）"))
        self.assertEqual(y1.row_label("目標値（R2）", ""), ("mokuhyochi", "目標値（R2）"))
        self.assertIsNone(y1.row_label("目標・実績・達成率", ""))

    def test_cell(self):
        self.assertEqual(y1.cell_of("20 人（累計）"), ("20", "人（累計）"))
        self.assertEqual(y1.cell_of("98.0 %"), ("98.0", "%"))
        self.assertEqual(y1.cell_of("100.0%"), ("100.0%", ""))
        self.assertEqual(y1.cell_of("327〓000"), ("327〓000", ""))
        self.assertEqual(y1.cell_of("小学6年生"), ("小学6年生", ""))
        self.assertEqual(y1.cell_of("20", "人"), ("20", "人"))

    def test_merge_item(self):
        P = "x" * 30
        # 同じ字
        self.assertEqual(y1.merge_item("d", 1, "あいう", "あいう", P, 0, P, 0, FakeK([])), ("あいう", ""))
        # 違う字を c が決めた
        k = FakeK([dict(a="善", b="革", kettei="b", ji="革", _file="c/c1.tsv", _gyo="9")])
        line, note = y1.merge_item("d", 1, "改善です。", "改革です。", P, 0, P, 0, k)
        self.assertEqual(line, "改革です。")
        self.assertIn("3人めの読みで決めた", note)
        # c が読めないとした
        k = FakeK([dict(a="善", b="革", kettei="yomenai", ji="", _file="c/c1.tsv", _gyo="9")])
        self.assertEqual(y1.merge_item("d", 1, "改善です。", "改革です。", P, 0, P, 0, k)[0], "改〓です。")
        # c に無い
        self.assertEqual(y1.merge_item("d", 1, "改善です。", "改革です。", P, 0, P, 0, FakeK([]))[0], "")
        # 全角と半角だけが違う（c に渡した一覧では違いにならない）
        line, note = y1.merge_item("d", 1, "１地区", "1地区", P, 0, P, 0, FakeK([]))
        self.assertEqual(line, "")
        self.assertIn("全角と半角", note)

    def test_genten_ws(self):
        # 原典の文字の字に、読みの空白を同じ所に入れる（13.18 の「原典の文字の層を使える2冊の字の欄」）
        self.assertEqual(y1.with_ws("１会場４回開催参加者２６人", "1会場4回開催\u3000参加者26人"), "１会場４回開催\u3000参加者２６人")
        self.assertEqual(y1.with_ws("目指ます。", "目指します。"), "目指ます。")
        self.assertEqual(y1.nmap("７ ％")[0], "7%")

    def test_drop_notes(self):
        n = "mokuhyo は2人の読みが違う（a「-」、b「－」）。書いていない。jisseki は2人の読みが違う（a「1」、b「2」）。書いていない"
        self.assertEqual(y1.drop_notes(n, "mokuhyo_ji"), "jisseki は2人の読みが違う（a「1」、b「2」）。書いていない")
        n = "2人の読みが、全角と半角か、空白か、「・」で違う（a「１地」、b「1地」）。書いていない"
        self.assertEqual(y1.drop_notes(n, "line"), "")

    def test_apply_c3(self):
        # 2人の読みが同じ所を、OCR の下書きとの違いの候補として画像で確かめたもの（13.18 の c3）
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "c"))
            with open(os.path.join(d, "c", "c3.tsv"), "w", encoding="utf-8") as f:
                f.write("doc\tpage\tbasho\ta\tb\tkettei\tji\triyu\n"
                        "x\t1\tkadai 1：mae「づくりに」ato「めます」\t努\t務\tb\t務\t\n"
                        "x\t1\tkadai 2：mae「地域内経済」ato「環の」\t循\t\ta\t循\t\n")
            T = {"bun": [dict(doc="x", page="1", ran="kadai", n="1", line="基盤づくりに努めます。", note=""),
                         dict(doc="x", page="1", ran="kadai", n="2", line="地域内経済循環の推進", note="")]}
            L = []
            cnt = y1.apply_c3(T, type("Y", (), {"d": d})(), lambda *a: L.append(a))
            self.assertEqual(cnt, {"b": 1, "a": 1})
            self.assertEqual(T["bun"][0]["line"], "基盤づくりに務めます。")
            self.assertEqual(k1.yomi_status(T["bun"][0]["note"]), "c")
            self.assertEqual(T["bun"][1]["line"], "地域内経済循環の推進")
            self.assertEqual(k1.yomi_status(T["bun"][1]["note"]), "ok")
            self.assertEqual(L, [])

    def test_f_c5(self):
        # 読み手 f の直さずに写す読みと表の字を比べ、c/c5.tsv で決めた所を当てる（13.18）
        import json
        import tempfile
        doc = "hyoka-h29-senryaku-kensho-2"
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "c"))
            os.makedirs(os.path.join(d, "f"))
            with open(os.path.join(d, "f", f"{doc}-p4.json"), "w", encoding="utf-8") as f:
                json.dump(dict(doc=doc, page=4, shurui="シート", name="施策A", shihyo=["指標｜人(累計)"],
                               tantou=["商工観光課"],
                               bun=[dict(ran="⑤《今後の課題》", n=1, line="誘致に務めます。"),
                                    dict(ran="⑤《今後の課題》", n=2, line="同じ字の項目"),
                                    dict(ran="コメント", n=1, line="まちの〓")]), f, ensure_ascii=False)
            with open(os.path.join(d, "c", "c5.tsv"), "w", encoding="utf-8") as f:
                f.write("doc\tpage\tbasho\ta\tb\tkettei\tji\triyu\n"
                        f"{doc}\t4\tkadai：mae「誘致に」ato「めます」\t努\t務\tb\t務\t\n"
                        f"{doc}\t4\tcomment：mae「まちの」ato「」\t人\t〓\tyomenai\t\t\n"
                        f"{doc}\t4\ttani 1：mae「人」ato「累計）」\t（\t(\tmiwakerarenai\t\t\n")
            T = {"sheet": [dict(doc=doc, page="4", sheet_page="4", name="施策A", note="")],
                 "kpi": [dict(doc=doc, page="4", shihyo_n="1", shihyo="指標", shu="kijun", tani="人（累計）", note=""),
                         dict(doc=doc, page="4", shihyo_n="1", shihyo="指標", shu="nendo", tani="人（累計）", note="")],
                 "tantou": [dict(doc=doc, page="4", n="1", ji="商工観光課", note="")],
                 "bun": [dict(doc=doc, page="4", ran="kadai", n="1", line="誘致に努めます。", note=""),
                         dict(doc=doc, page="4", ran="kadai", n="2", line="同じ字の項目", note=""),
                         dict(doc=doc, page="4", ran="comment", n="1", line="まちの人", note="")]}
            Yd = y1.Yomi(d)
            Yd.d = d
            D, cnt, bad = y1.f_hikaku(T, Yd)
            self.assertEqual([(x["ran"], x["a"], x["b"]) for x in D],
                             [("tani 1", "（", "("), ("tani 1", "）", ")"), ("comment", "人", "〓"), ("kadai", "努", "務")])
            self.assertEqual(bad, [])
            self.assertEqual(T["bun"][1]["note"], "f の読みとも同じ")
            self.assertEqual(T["bun"][0]["note"], "")
            self.assertEqual(T["tantou"][0]["note"], "f の読みとも同じ")
            self.assertEqual(T["sheet"][0]["note"], "name は f の読みとも同じ")
            L = []
            cnt = y1.apply_c5(T, Yd, lambda *a: L.append(a))
            self.assertEqual(L, [])
            self.assertEqual(cnt, {"b": 1, "yomenai": 1, "miwakerarenai": 1, "haba": 1})
            self.assertEqual(T["bun"][0]["line"], "誘致に務めます。")
            self.assertEqual(k1.yomi_status(T["bun"][0]["note"]), "c5")
            self.assertEqual(T["bun"][2]["line"], "まちの人")
            self.assertEqual(k1.yomi_status(T["bun"][2]["note"]), "c5-kimaranai")
            # 単位の括弧は幅だけの違い：決まりの字（ほかの所が無いので a・b の字）で、要人確認にしない
            self.assertTrue(all(k1.yomi_status(r["note"]) == "ok" and "全角か半角かは画像で見分けられない" in r["note"]
                                for r in T["kpi"]))
            self.assertEqual(T["kpi"][0]["tani"], "人（累計）")

    def test_matome(self):
        # まとめた見出しの項目は、dekiteinai と konnan の両方に入れる（13.18。13.17 と同じ）
        lab = "④《実施できていないこと》／《実施が困難なこと》"
        A = y1.canon_bun(dict(bun=[dict(ran="《実施していること》", line="・ア"), dict(ran=lab, line="・イ")]))
        B = y1.canon_bun(dict(bun=[dict(ran="④《実施していること》", line="ア"), dict(ran=lab, line="イ")]))
        rows, katahou, heads = y1.merge_bun("x", "1", A, B, FakeK([]))
        self.assertEqual([(r["ran"], r["line"]) for r in rows], [("seika", "ア"), ("dekiteinai", "イ"), ("konnan", "イ")])
        self.assertIn("ひとまとめに書かれている", rows[1]["note"])
        self.assertEqual(katahou, [])

    def test_haba(self):
        self.assertTrue(y1.haba_dake("（", "("))
        self.assertTrue(y1.haba_dake("〜", "～"))
        self.assertFalse(y1.haba_dake("努", "務"))
        doc = "hyoka-r1-senryaku-kensho-2"
        T = {"kpi": [], "bun": [dict(doc=doc, page="1", ran="kadai", n="1", line="1〜2 と 3～4 と 5～6", note="")]}
        rows = [dict(doc=doc, page="1", kettei="miwakerarenai", a="〜", b="～", _ran="kadai", _gyo="2")]
        self.assertEqual(y1.haba_kimeru(T, rows), {"2": ("～", 0, 2)})
        rows[0]["kettei"] = "yomenai"
        self.assertEqual(y1.haba_kimeru(T, rows), {})

    def test_c6(self):
        # 表に字の無い項目を、f の読みと画像で決める（13.18 の c6）
        import json
        import tempfile
        doc = "hyoka-r1-senryaku-kensho-2"
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "c"))
            os.makedirs(os.path.join(d, "f"))
            with open(os.path.join(d, "f", f"{doc}-p2.json"), "w", encoding="utf-8") as f:
                json.dump(dict(doc=doc, page=2, shurui="シート", bun=[dict(ran="②【取り組み状況】", n=1, line="年６回"),
                                                                    dict(ran="②【取り組み状況】", n=2, line="５つ")]),
                          f, ensure_ascii=False)
            with open(os.path.join(d, "c", "c6.tsv"), "w", encoding="utf-8") as f:
                f.write("doc\tpage\tbasho\ta\tb\tkettei\tji\triyu\n"
                        f"{doc}\t2\tjokyo 1\t年６回\t年6回\tf\t年６回\t\n"
                        f"{doc}\t2\tjokyo 2\t５つ\t5つ\tb\t5つ\t\n")
            T = {"bun": [dict(doc=doc, page="2", ran="jokyo", n="1", line="", note="…。書いていない"),
                         dict(doc=doc, page="2", ran="jokyo", n="2", line="", note="…。書いていない")]}
            Yd = y1.Yomi(d)
            Yd.d = d
            L = []
            cnt = y1.apply_c6(T, Yd, lambda *a: L.append(a))
            self.assertEqual(L, [])
            self.assertEqual(cnt, {"f": 1, "b": 1})
            self.assertEqual([r["line"] for r in T["bun"]], ["年６回", "5つ"])
            self.assertEqual(k1.yomi_status(T["bun"][0]["note"]), "ok")
            self.assertEqual(k1.yomi_status(T["bun"][1]["note"]), "c6")

    def test_c4_ws(self):
        K = FakeK([])
        K.c4 = [dict(_kind="ws", doc="x", page="1", _ran="jokyo", _mae="組織地区", _ato="1地区", a="\u3000\u3000",
                     b="\u3000", kettei="a", riyu=y1.C4_PDF + "で", _file="c/c4.tsv", _gyo="2")]
        K.c4_used = set()
        xa, xb, notes = y1.ws_soroe(K, "x", 1, "jokyo", "組織地区\u3000\u3000１地区", "組織地区\u30001地区")
        self.assertEqual((xa, xb), ("組織地区\u3000\u3000１地区", "組織地区\u3000\u30001地区"))
        self.assertIn("原典の PDF の文字の層", notes[0])
        self.assertEqual(K.c4_used, {"2"})
        # 前と後ろの字が合わなければ当てない
        xa, xb, notes = y1.ws_soroe(K, "x", 1, "kongo", "組織地区\u3000\u3000１地区", "組織地区\u30001地区")
        self.assertEqual(notes, [])

    def test_c4_comment(self):
        K = FakeK([])
        K.c4 = [dict(_kind="comment", doc="x", page="3", _kn="4", _no="9", _n="5", _mae="数値で", _ato="いか",
                     a="なは", b="はな", kettei="d", ji="なは", _file="c/c4.tsv", _gyo="5")]
        K.c4_used = set()
        line, notes = y1.comment_kettei(K, "x", "3", "4", "9", 5, "数値でなはいか", "数値ではないか")
        self.assertEqual(line, "数値でなはいか")
        self.assertIn("3人めの読みで決めた", notes[0])
        line, notes = y1.comment_kettei(K, "x", "3", "4", "9", 4, "数値でなはいか", "数値ではないか")
        self.assertIsNone(line)

    def test_minaoshi(self):
        a = {"bun": [{"ran": "（KPIの見直し内容）指標名 件数 見直した理由", "line": "理由。"},
                     {"ran": "（KPIの見直し内容）指標名 件数 年度・前・後", "line": "H28｜1,183 件｜550 件"}]}
        b = {"bun": [{"ran": "（KPIの見直し内容）見直した理由", "line": "件数：理由。"},
                     {"ran": "（KPIの見直し内容）前・後", "line": "件数：H28 前「1,183 件」後「550 件」"}]}
        self.assertEqual(y1.canon_minaoshi(a, []), y1.canon_minaoshi(b, []))

    def test_sheet_pages(self):
        sp = y1.sheet_pages()
        self.assertEqual(len(sp), 300)
        self.assertEqual(sum(1 for x in sp if x[0] == "H28"), 50)
        self.assertEqual(sum(len(x[3]) for x in sp), 350)


@unittest.skipUnless(os.path.exists(os.path.join(k1.ROOT, "data", "struct", "senryaku1-sheet.tsv")),
                     "data/struct/ に第1期の表が無い")
class TestRepo(unittest.TestCase):
    def test_tables_match_yomi(self):
        T = k1.load_all(k1.ROOT)
        fails, _ = k1.check(T, k1.ROOT)
        bad = {k: v for k, v in fails.items() if any("読みから作り直" in m for m in v)}
        self.assertEqual(bad, {})
        self.assertEqual(len(T["senryaku1-sheet"]), 350)

    def test_selftest(self):
        self.assertEqual(k1.selftest(out=lambda *a: None), 0)


if __name__ == "__main__":
    unittest.main()
