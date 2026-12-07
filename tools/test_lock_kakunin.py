"""tools/lock_kakunin.py の検査（DOCS_SCHEMA.md §12）。git とネットワークは使わない。"""
import unittest

import lock_kakunin as lk


def fake_git(diff):
    def git(args, check=True, text=False):
        if args[0] == "cat-file":
            return 0
        if args[0] == "diff":
            return diff
        raise AssertionError(args)
    return git


DIFF = "M\tdata/sources.tsv\nA\tdata/text/column-202009.txt\nM\tdata/struct/issues/zaisei-r6-kotei.tsv\nM\tDOCS_SCHEMA.md\nA\tdata/ocr/x.txt\n"


class Targets(unittest.TestCase):
    def test_file_form(self):
        lock = {"inputs": [{"repo": "kken78/hino-town-docs", "commit": "a" * 40, "path": "data/sources.tsv", "sha256": "x"},
                           {"repo": "kken78/shiga-hino-plans", "commit": "b" * 40, "path": "data/x.json", "sha256": "y"}]}
        self.assertEqual(lk.targets(lock), ("a" * 40, ["data/sources.tsv"]))

    def test_paths_form(self):
        lock = {"inputs": [{"repo": "kken78/hino-town-docs", "commit": "a" * 40, "paths": ["data/sources.tsv", "data/text/"]}]}
        self.assertEqual(lk.targets(lock), ("a" * 40, ["data/sources.tsv", "data/text/*"]))

    def test_pattern_form(self):
        lock = {"hino-town-docs": {"sha": "c" * 40, "files": ["data/text/*.txt"]}, "council-dashboard": {"sha": "d" * 40, "files": []}}
        self.assertEqual(lk.targets(lock), ("c" * 40, ["data/text/*.txt"]))

    def test_not_reading(self):
        self.assertIsNone(lk.targets({"inputs": [{"repo": "kken78/shiga-hino-plans", "commit": "b" * 40, "path": "x"}]}))

    def test_two_commits(self):
        lock = {"inputs": [{"repo": "kken78/hino-town-docs", "commit": "a" * 40, "path": "x"},
                           {"repo": "kken78/hino-town-docs", "commit": "b" * 40, "path": "y"}]}
        with self.assertRaises(lk.Fail):
            lk.targets(lock)


class Report(unittest.TestCase):
    def test_nothing_changed(self):
        lock = {"inputs": [{"repo": "kken78/hino-town-docs", "commit": "a" * 40, "path": "data/struct/kessan-kai.tsv", "sha256": "x"}]}
        c, L = lk.report("z", lock, fake_git(DIFF))
        self.assertFalse(c)
        self.assertIn("上げなくてよい", L[-1])

    def test_only_ledger(self):
        lock = {"inputs": [{"repo": "kken78/hino-town-docs", "commit": "a" * 40, "path": "data/sources.tsv", "sha256": "x"},
                           {"repo": "kken78/hino-town-docs", "commit": "a" * 40, "path": "data/struct/kessan-kai.tsv", "sha256": "x"}]}
        c, L = lk.report("z", lock, fake_git(DIFF))
        self.assertTrue(c)
        self.assertIn("資料の台帳", L[-1])
        self.assertIn("データが変わるときだけ上げる", L[-1])

    def test_changed_file(self):
        lock = {"inputs": [{"repo": "kken78/hino-town-docs", "commit": "a" * 40, "path": "data/sources.tsv", "sha256": "x"},
                           {"repo": "kken78/hino-town-docs", "commit": "a" * 40, "path": "data/struct/issues/zaisei-r6-kotei.tsv", "sha256": "x"}]}
        c, L = lk.report("s", lock, fake_git(DIFF))
        self.assertTrue(c)
        self.assertTrue(any("zaisei-r6-kotei.tsv" in l for l in L))
        self.assertIn("inputs.lock.json を上げる", L[-1])

    def test_added_text(self):
        lock = {"inputs": [{"repo": "kken78/hino-town-docs", "commit": "a" * 40, "paths": ["data/sources.tsv", "data/text/"]}]}
        c, L = lk.report("shiryo", lock, fake_git(DIFF))
        self.assertTrue(c)
        self.assertIn("足された 1件", L[1])
        self.assertIn("新しいファイルが足されただけ", L[-1])

    def test_pattern(self):
        lock = {"hino-town-docs": {"sha": "c" * 40, "files": ["data/ocr/*.txt"]}}
        c, L = lk.report("r", lock, fake_git(DIFF))
        self.assertTrue(c)
        self.assertIn("足された 1件、変わった 0件", L[1])


if __name__ == "__main__":
    unittest.main()
