"""tools/kozo_senryaku1.py の検査（DOCS_SCHEMA.md §13.18・13.10）。ネットワークと PDF は使わない。

実行: python3 -B -m unittest discover -s tools
見本のページの字は、第1期の施策検証シートの text_raw の字の形をまねて作ったもので、原典の値ではない。
data/struct/ に第1期の表があれば、表が原典の文字から読み直した表と同じこと、段1 の道具の selftest も確かめる。
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import kozo  # noqa: E402
import kozo_senryaku1 as k1  # noqa: E402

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


@unittest.skipUnless(os.path.exists(os.path.join(k1.ROOT, "data", "struct", "senryaku1-sheet.tsv")),
                     "data/struct/ に第1期の表が無い")
class TestRepo(unittest.TestCase):
    def test_tables_match_text(self):
        T = k1.load_all(k1.ROOT)
        fails, _ = k1.check(T, k1.Src(k1.ROOT))
        bad = {k: v for k, v in fails.items() if any("原典の文字から読み直" in m for m in v)}
        self.assertEqual(bad, {})
        self.assertEqual(len(T["senryaku1-sheet"]), 100)

    def test_selftest(self):
        self.assertEqual(k1.selftest(out=lambda *a: None), 0)


if __name__ == "__main__":
    unittest.main()
