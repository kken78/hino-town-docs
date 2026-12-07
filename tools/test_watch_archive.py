"""tools/watch_archive.py の検査（DOCS_SCHEMA.md §14）。ネットワークは使わない（偽の Webアーカイブに問い合わせる）。

実行: python3 -B -m unittest discover -s tools
"""
import json
import os
import sys
import tempfile
import unittest
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import watch_archive as w  # noqa: E402

T = "https://www.town.shiga-hino.lg.jp/cmsfiles/contents/0000000/"


def src(id_, url, fetched="2026-10-21", removed=""):
    return {"id": id_, "url": url, "fetched": fetched, "removed": removed}


def plan(id_, file, url, fetched=""):
    return {"id": id_, "file": file, "url": url, "fetched": fetched}


class FakeArchive:
    """cdx：{url: 保存日時の並び}。save_code：{url: HTTP の状態}（既定 200）。
    cdx_fail：失敗させる url。並びなら毎回 503。辞書 {url: [1回目の返事, 2回目の返事, …]} なら、回ごとに
    その返事（HTTP の状態の数、w.TIMEOUT_CODE、-1、"bad"（読めない本文））を返し、並びが尽きたら成功する。
    clock を渡すと、時間切れの返事で clock を CDX_TIMEOUT 進める。"""

    def __init__(self, cdx=None, save_code=None, cdx_fail=(), clock=None):
        self.cdx, self.save_code = cdx or {}, save_code or {}
        self.cdx_fail = dict(cdx_fail) if isinstance(cdx_fail, dict) else {u: None for u in cdx_fail}
        self.clock = clock
        self.saved, self.asked, self.cdx_asked = [], [], []

    def get(self, url, timeout):
        self.asked.append(url)
        if url.startswith(w.CDX):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            u = q["url"][0]
            self.cdx_asked.append(u)
            if u in self.cdx_fail:
                plan = self.cdx_fail[u]
                if plan is None:
                    return 503, "", {}
                if plan:
                    r = plan.pop(0)
                    if r == "bad":
                        return 200, "<html>", {}
                    if r == w.TIMEOUT_CODE and self.clock:
                        self.clock.t += timeout
                    return r, "", {}
            ts = self.cdx.get(u, [])
            if not ts:
                return 200, "", {}
            return 200, json.dumps([["timestamp", "statuscode"]] + [[t, "200"] for t in ts]), {}
        if url.startswith(w.SAVE):
            u = url[len(w.SAVE):]
            self.saved.append(u)
            code = self.save_code.get(u, 200)
            return code, "", ({"Content-Location": f"/web/20261201000000/{u}"} if code == 200 else {})
        raise AssertionError(url)


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


def run(sources, plans=(), prev=(), fake=None, clock=None, **kw):
    c = clock or Clock()
    fake = fake or FakeArchive()
    rows, stats = w.run(list(sources), list(plans), list(prev), "2026-12-01", get=fake.get, clock=c, sleep=c.sleep, **kw)
    return {r["url"]: r for r in rows}, stats, fake, c


class TestTargets(unittest.TestCase):
    def test_merge_and_since(self):
        t = w.targets([src("yosan-r8-fuhyo", T + "a.pdf", "2026-10-21"), src("x", T + "b.pdf", "2026-11-05")],
                      [plan("fuhyo-r8", "r8.pdf", T + "a.pdf", "2026-10-10"), plan("kodomo", "honpen.pdf", T + "c.pdf"),
                       plan("kanbatsu", "", "")])
        self.assertEqual(sorted(t), [T + "a.pdf", T + "b.pdf", T + "c.pdf"])            # file の無い行は入れない
        self.assertEqual(t[T + "a.pdf"]["src"], ["yosan-r8-fuhyo", "plans:fuhyo-r8/r8.pdf"])  # 同じ URL は1つ
        self.assertEqual(t[T + "a.pdf"]["since"], "2026-10-21")                             # 遅いほう
        self.assertEqual(t[T + "c.pdf"]["since"], "")                                       # 取得日が空なら境なし

    def test_removed_rows_are_not_targets(self):
        t = w.targets([src("jigyo-x", T + "gone.pdf", removed="2026-10-23")], [plan("youho", "old.pdf", T + "gone.pdf")])
        self.assertEqual(t, {})


class TestRun(unittest.TestCase):
    def test_ok_needs_snapshot_after_fetched(self):
        fake = FakeArchive(cdx={T + "new.pdf": ["20251001000000", "20261021090000"], T + "old.pdf": ["20250301000000"],
                                T + "plan.pdf": ["20200101000000"]})
        rows, _, fake, _ = run([src("a", T + "new.pdf"), src("b", T + "old.pdf"), src("c", T + "none.pdf")],
                               [plan("p", "h.pdf", T + "plan.pdf")], fake=fake)
        self.assertEqual(rows[T + "new.pdf"]["status"], "ok")            # 取得日と同じ日の保存版でよい
        self.assertEqual(rows[T + "new.pdf"]["latest"], "20261021090000")
        self.assertEqual(rows[T + "plan.pdf"]["status"], "ok")           # 境なしは古い保存版でよい
        self.assertEqual(rows[T + "old.pdf"]["status"], "requested")     # 取得日より前の保存版しか無い
        self.assertEqual(rows[T + "none.pdf"]["status"], "requested")
        self.assertEqual(sorted(fake.saved), [T + "none.pdf", T + "old.pdf"])
        self.assertIn("20261201000000", rows[T + "none.pdf"]["note"])

    def test_pacing(self):
        _, _, fake, c = run([src(str(i), T + f"{i}.pdf") for i in range(3)])
        # 一覧3件は1秒おき、保存3件は20秒おき。最初の1件は待たない
        self.assertGreaterEqual(c.t, 2 * w.CDX_INTERVAL + 2 * w.SAVE_INTERVAL)

    def test_seconds_limit_moves_rest_to_pending(self):
        rows, _, fake, _ = run([src(str(i), T + f"{i}.pdf") for i in range(5)], seconds=30)
        st = [rows[T + f"{i}.pdf"]["status"] for i in range(5)]
        self.assertEqual(st.count("requested"), 2)                       # 0秒と20秒に頼み、40秒で上限を超える
        self.assertEqual(st.count("pending"), 3)
        self.assertIn("時間の上限", rows[T + "4.pdf"]["note"])

    def test_throttled_stops_requests(self):
        fake = FakeArchive(save_code={T + "1.pdf": 429})
        rows, _, fake, _ = run([src(str(i), T + f"{i}.pdf") for i in range(4)], fake=fake)
        self.assertEqual(fake.saved, [T + "0.pdf", T + "1.pdf"])          # 断られたら残りは頼まない
        self.assertEqual([rows[T + f"{i}.pdf"]["status"] for i in range(4)], ["requested", "pending", "pending", "pending"])

    def test_failed_counts_months(self):
        fake = FakeArchive(save_code={T + "big.pdf": 504})
        prev = [{"url": T + "big.pdf", "fails": "2"}, {"url": T + "ok.pdf", "fails": "3"}]
        rows, _, _, _ = run([src("a", T + "big.pdf"), src("b", T + "ok.pdf")], prev=prev, fake=fake)
        self.assertEqual((rows[T + "big.pdf"]["status"], rows[T + "big.pdf"]["fails"]), ("failed", "3"))
        self.assertEqual((rows[T + "ok.pdf"]["status"], rows[T + "ok.pdf"]["fails"]), ("requested", "0"))

    def test_save_order_no_snapshot_first(self):
        # 保存版の無い url が先、取得日より前の保存版しか無い url が後。組の中は取得日の新しい順、同じなら字の順
        old = ["20200101000000"]
        fake = FakeArchive(cdx={T + "a-old.pdf": old, T + "b-old.pdf": old, T + "c-old.pdf": old})
        rows, _, fake, _ = run([src("1", T + "a-old.pdf", "2026-12-07"), src("2", T + "b-old.pdf", "2026-10-21"),
                                src("3", T + "c-old.pdf", "2026-12-07"), src("4", T + "x-none.pdf", "2026-10-21"),
                                src("5", T + "y-none.pdf", "2026-12-07"), src("6", T + "z-none.pdf", "2026-11-05")],
                               [plan("p", "h.pdf", T + "p-none.pdf")], fake=fake)
        self.assertEqual(fake.saved, [T + "y-none.pdf", T + "z-none.pdf", T + "x-none.pdf", T + "p-none.pdf",
                                      T + "a-old.pdf", T + "c-old.pdf", T + "b-old.pdf"])

    def test_save_limit_takes_no_snapshot_first(self):
        # 時間の上限で途中までしか頼めないとき、頼まれるのは保存版の無いものから
        old = ["20200101000000"]
        fake = FakeArchive(cdx={T + "a.pdf": old, T + "b.pdf": old})
        rows, _, fake, _ = run([src("1", T + "a.pdf", "2026-12-07"), src("2", T + "b.pdf", "2026-12-07"),
                                src("3", T + "y.pdf", "2026-10-21"), src("4", T + "z.pdf", "2026-11-05")],
                               fake=fake, seconds=30)
        self.assertEqual(fake.saved, [T + "z.pdf", T + "y.pdf"])
        self.assertEqual([rows[T + x]["status"] for x in ("a.pdf", "b.pdf")], ["pending", "pending"])

    def test_dry_run_does_not_save(self):
        rows, _, fake, _ = run([src("a", T + "a.pdf")], dry_run=True)
        self.assertEqual(fake.saved, [])
        self.assertEqual(rows[T + "a.pdf"]["status"], "pending")

    def test_cdx_failures_do_not_stop_the_run(self):
        # 5%以上が2回とも失敗しても止めず、確かめられた url の保存の依頼まで進む（§14。2026-12-07）
        urls = [T + f"{i}.pdf" for i in range(40)]
        fake = FakeArchive(cdx={u: ["20261201000000"] for u in urls[:30]}, cdx_fail=urls[:10])
        rows, stats, fake, _ = run([src(str(i), u) for i, u in enumerate(urls)], fake=fake)
        self.assertEqual(len(stats["unknown"]), 10)                     # 10/40 = 25%
        self.assertEqual([rows[u]["status"] for u in urls[:10]], ["unknown"] * 10)
        self.assertEqual([rows[u]["status"] for u in urls[10:30]], ["ok"] * 20)
        self.assertEqual(sorted(fake.saved), sorted(urls[30:]))           # 確かめられて保存版の無いものは頼む
        self.assertFalse(set(fake.saved) & set(urls[:10]))               # 確かめられないものは頼まない

    def test_retry_once_after_all(self):
        a, b, c = T + "a.pdf", T + "b.pdf", T + "c.pdf"
        fake = FakeArchive(cdx={a: ["20261201000000"], b: ["20261201000000"], c: ["20261201000000"]},
                           cdx_fail={a: [503]})
        rows, stats, fake, _ = run([src("a", a), src("b", b), src("c", c)], fake=fake)
        self.assertEqual(fake.cdx_asked, [a, b, c, a])                   # 全部を回ったあとに1回だけ
        self.assertEqual(rows[a]["status"], "ok")                         # やり直しで確かめられた
        self.assertEqual((stats["first_fail"], stats["recovered"], stats["unknown"]), (1, 1, []))
        self.assertEqual(rows[a]["unknowns"], "0")

    def test_retry_pacing(self):
        a, b = T + "a.pdf", T + "b.pdf"
        c = Clock()
        fake = FakeArchive(cdx_fail={a: [503]}, clock=c)
        stamps = []
        orig = fake.get

        def get(url, timeout):
            if url.startswith(w.CDX):
                stamps.append(c.t)
            return orig(url, timeout)
        fake.get = get
        run([src("a", a), src("b", b)], fake=fake, clock=c, dry_run=True)
        self.assertEqual(len(stamps), 3)
        self.assertTrue(all(y - x >= w.CDX_INTERVAL for x, y in zip(stamps, stamps[1:])))  # やり直しも1秒に1件

    def test_both_fail_unknown_with_reasons(self):
        u = [T + f"{i}.pdf" for i in range(6)]
        fake = FakeArchive(cdx={x: ["20261201000000"] for x in u},
                           cdx_fail={u[0]: [w.TIMEOUT_CODE, w.TIMEOUT_CODE], u[1]: [503, w.TIMEOUT_CODE],
                                     u[2]: [503, 503], u[3]: [-1, -1], u[4]: ["bad", "bad"]})
        prev = [{"url": u[0], "latest": "20250101000000", "fails": "2", "unknowns": "1"}]
        rows, stats, fake, _ = run([src(str(i), x) for i, x in enumerate(u)], prev=prev, fake=fake)
        self.assertEqual(rows[u[5]]["status"], "ok")
        self.assertEqual([rows[x]["status"] for x in u[:5]], ["unknown"] * 5)
        self.assertEqual(stats["reasons"], {"時間切れ": 2, "HTTP 503": 1, "つながらない": 1, "返事が読めない": 1})
        self.assertIn("1回目：HTTP 503、2回目：時間切れ", rows[u[1]]["note"])
        self.assertEqual(rows[u[0]]["latest"], "20250101000000")          # 前の結果の値を写す
        self.assertEqual(rows[u[0]]["fails"], "2")                        # fails は進めも戻しもしない
        self.assertEqual(fake.saved, [])                                  # 確かめられないものは頼まない
        md = w.report(list(rows.values()), stats, "2026-12-01", "plans.tsv", False)
        self.assertIn("確かめられなかった 5 件", md)
        self.assertIn("時間切れ 2件", md)
        self.assertIn("## 確かめられなかった（保存は頼んでいない）（5件）", md)

    def test_unknowns_count_months(self):
        a, b = T + "a.pdf", T + "b.pdf"
        prev = [{"url": a, "status": "unknown", "unknowns": "2", "fails": "0"},
                {"url": b, "status": "unknown", "unknowns": "3", "fails": "1"}]
        fake = FakeArchive(cdx={b: ["20261201000000"]}, cdx_fail=[a])
        rows, _, _, _ = run([src("a", a), src("b", b)], prev=prev, fake=fake)
        self.assertEqual((rows[a]["status"], rows[a]["unknowns"]), ("unknown", "3"))   # 前の月も → 続けて3か月
        self.assertEqual((rows[b]["status"], rows[b]["unknowns"]), ("ok", "0"))        # 確かめられたら0
        rows, _, _, _ = run([src("a", a), src("b", b)], fake=FakeArchive(cdx={b: ["20261201000000"]}, cdx_fail=[a]))
        self.assertEqual(rows[a]["unknowns"], "1")                                     # 前の結果が無ければ1

    def test_zero_confirmed_fails(self):
        urls = [T + f"{i}.pdf" for i in range(3)]
        fake = FakeArchive(cdx_fail=urls)
        with self.assertRaises(w.Fail) as e:
            run([src(str(i), u) for i, u in enumerate(urls)], fake=fake)
        self.assertIn("0件", str(e.exception))
        self.assertIn("HTTP 503 3件", str(e.exception))
        self.assertEqual(fake.saved, [])
        # 1件でも確かめられれば失敗にしない
        fake = FakeArchive(cdx_fail=urls[:2])
        rows, stats, fake, _ = run([src(str(i), u) for i, u in enumerate(urls)], fake=fake)
        self.assertEqual(len(stats["unknown"]), 2)
        self.assertEqual(fake.saved, [urls[2]])

    def test_no_targets_is_not_failure(self):
        rows, stats, _, _ = run([])
        self.assertEqual(rows, {})

    def test_total_limit_cuts_save_time(self):
        # 問い合わせにかかった時間を、保存の依頼の時間から引く
        u = [T + f"{i}.pdf" for i in range(6)]
        c = Clock()
        fake = FakeArchive(cdx_fail={u[0]: [w.TIMEOUT_CODE, w.TIMEOUT_CODE]}, clock=c)
        rows, stats, fake, _ = run([src(str(i), x) for i, x in enumerate(u)], fake=fake, clock=c, limit=100)
        # 問い合わせ：1回目6件（時間切れ30秒を含む）とやり直し1件（30秒）で約66秒。保存は残りの約34秒で2件
        self.assertLess(stats["cdx_seconds"], 100)
        self.assertEqual(stats["save_seconds"], 100 - stats["cdx_seconds"])
        self.assertEqual(len(fake.saved), 2)
        self.assertEqual(sum(1 for x in u if rows[x]["status"] == "pending"), 3)
        self.assertEqual(rows[u[0]]["status"], "unknown")

    def test_total_limit_during_cdx(self):
        # 問い合わせの途中で全体の上限に達したら、残りは問い合わせず unknown（理由：時間の上限）。保存は頼まない
        u = [T + f"{i}.pdf" for i in range(5)]
        c = Clock()
        fake = FakeArchive(cdx_fail={u[0]: [w.TIMEOUT_CODE, w.TIMEOUT_CODE], u[1]: [w.TIMEOUT_CODE, w.TIMEOUT_CODE]},
                           clock=c)
        rows, stats, fake, _ = run([src(str(i), x) for i, x in enumerate(u)], fake=fake, clock=c, limit=61)
        # 0秒（時間切れで30秒へ）・30秒（時間切れで60秒へ）・60秒・61秒に問い合わせ、61秒で上限に達する
        self.assertEqual(fake.cdx_asked, u[:4])                           # やり直しもしない
        self.assertEqual(stats["reasons"], {"時間切れ": 2, "時間の上限で問い合わせなかった": 1})
        self.assertIn("時間の上限で問い合わせなかった", rows[u[4]]["note"])
        self.assertIn("1回目：時間切れ。時間の上限で問い合わせなかった", rows[u[0]]["note"])
        self.assertEqual([rows[x]["status"] for x in u], ["unknown", "unknown", "pending", "pending", "unknown"])
        self.assertEqual(stats["save_seconds"], 0)                        # 確かめられたが時間が無いので次の月
        self.assertEqual(fake.saved, [])

    def test_default_limits_fit_the_job(self):
        # watch.yml の job archive の timeout-minutes（360）より、全体の上限が30分以上短い
        self.assertLessEqual(w.TOTAL_SECONDS + 30 * 60, 360 * 60)
        self.assertLessEqual(w.SAVE_SECONDS, w.TOTAL_SECONDS)
        self.assertEqual(w.CDX_TIMEOUT, 30)
        with open(os.path.join(os.path.dirname(HERE), ".github", "workflows", "watch.yml"), encoding="utf-8") as f:
            wf = f.read()
        job = wf[wf.index("\n  archive:"):]
        self.assertIn("timeout-minutes: 360", job)


class TestCdxQuery(unittest.TestCase):
    def test_reasons(self):
        for code, body, want in ((w.TIMEOUT_CODE, "", (None, "時間切れ")), (-1, "x", (None, "つながらない")),
                                 (502, "", (None, "HTTP 502")), (200, "<html>", (None, "返事が読めない")),
                                 (200, "{}", (None, "返事が読めない")), (200, "", ("", "")),
                                 (200, '[["timestamp","statuscode"],["20260101000000","200"]]', ("20260101000000", ""))):
            self.assertEqual(w.cdx_query(T + "a.pdf", lambda u, t: (code, body, {})), want)
        self.assertIsNone(w.cdx_latest(T + "a.pdf", lambda u, t: (503, "", {})))      # 巡回が使う形は変えない


class TestMain(unittest.TestCase):
    def test_files(self):
        d = tempfile.mkdtemp()
        s = os.path.join(d, "sources.tsv")
        with open(s, "w", encoding="utf-8") as f:
            f.write("id\turl\tfetched\tremoved\na\t" + T + "a.pdf\t2026-10-21\t\n")
        p = os.path.join(d, "plans.tsv")
        with open(p, "w", encoding="utf-8") as f:
            f.write("id\tfile\turl\tfetched\n")
        out = os.path.join(d, "out")
        orig = w.http_get
        fake = FakeArchive()
        w.http_get = fake.get
        try:
            code = w.main(["--sources", s, "--plans", p, "--prev", os.path.join(d, "none.tsv"), "--out", out,
                           "--json", os.path.join(d, "a.json"), "--dry-run", "--date", "2026-12-01"])
        finally:
            w.http_get = orig
        self.assertEqual(code, 0)
        with open(os.path.join(out, "archive.tsv"), encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertEqual(lines[0].split("\t"), w.COLUMNS)
        self.assertEqual(lines[1].split("\t")[5], "pending")
        self.assertEqual(lines[1].split("\t")[7], "0")                   # unknowns

    def test_main_zero_confirmed_exit_2(self):
        d = tempfile.mkdtemp()
        s = os.path.join(d, "sources.tsv")
        with open(s, "w", encoding="utf-8") as f:
            f.write("id\turl\tfetched\tremoved\na\t" + T + "a.pdf\t2026-10-21\t\n")
        p = os.path.join(d, "plans.tsv")
        with open(p, "w", encoding="utf-8") as f:
            f.write("id\tfile\turl\tfetched\n")
        out = os.path.join(d, "out")
        orig = w.http_get
        w.http_get = FakeArchive(cdx_fail=[T + "a.pdf"]).get
        try:
            code = w.main(["--sources", s, "--plans", p, "--prev", os.path.join(d, "none.tsv"), "--out", out,
                           "--dry-run", "--date", "2026-12-01"])
        finally:
            w.http_get = orig
        self.assertEqual(code, 2)
        self.assertFalse(os.path.exists(os.path.join(out, "archive.tsv")))  # 失敗の回は archive.tsv を作らない


if __name__ == "__main__":
    unittest.main()
