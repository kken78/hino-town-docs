#!/usr/bin/env python3
"""このリポジトリを読むリポジトリの inputs.lock.json を見て、読むファイルの中身が変わったかを出す（DOCS_SCHEMA.md §12）。

  python3 -B tools/lock_kakunin.py <inputs.lock.json のパスか URL> [...]

lock の commit と、このリポジトリのいまの HEAD の間で、lock に書かれたファイルのうち中身が変わったものを出す。
ネットワークは、URL を渡したときの lock の取得と、lock の commit が手元に無いときの git fetch にだけ使う。
このリポジトリには何も書かない。

読める lock の形は3つ：
  1. {"inputs": [{"repo", "commit", "path", "sha256"}, ...]}       ファイルごと（hino-zaisei・hino-shisan）
  2. {"inputs": [{"repo", "commit", "paths": ["a.tsv", "dir/"]}]}  ファイルとフォルダ（hino-shiryo）
  3. {"hino-town-docs": {"sha", "files": ["data/text/*.txt"]}}     パターン（hino-ronten・hino-context）

終了コード：0 どの lock も変わったファイルが無い／1 変わったファイルがある lock がある／2 読めない
"""
import fnmatch, json, os, subprocess, sys, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = "hino-town-docs"
LEDGER = "data/sources.tsv"


class Fail(Exception):
    pass


def targets(lock):
    """lock から、このリポジトリの (commit, [パターン]) を取り出す。無ければ None。"""
    if isinstance(lock.get("inputs"), list):
        mine = [x for x in lock["inputs"] if str(x.get("repo", "")).split("/")[-1] == REPO]
        if not mine:
            return None
        commits = {x["commit"] for x in mine}
        if len(commits) != 1:
            raise Fail(f"{REPO} の commit が1つでない（{len(commits)}）")
        pats = []
        for x in mine:
            if "path" in x:
                pats.append(x["path"])
            for p in x.get("paths", []):
                pats.append(p + "*" if p.endswith("/") else p)
        return commits.pop(), pats
    if REPO in lock and isinstance(lock[REPO], dict):
        return lock[REPO]["sha"], list(lock[REPO].get("files", []))
    return None


def matches(path, pats):
    return any(path == p or fnmatch.fnmatch(path, p) for p in pats)


def changed(commit, pats, git=None):
    """[(状態, パス)]。状態は git diff --name-status の字（A 足された・M 変わった・D 無くなった など）。"""
    git = git or run_git
    if git(["cat-file", "-e", commit + "^{commit}"], check=False) != 0:
        git(["fetch", "-q", "--depth=1", "origin", commit])
    out = git(["diff", "--name-status", commit, "HEAD"], text=True)
    rows = [l.split("\t") for l in out.splitlines() if l]
    return [(r[0][0], r[-1]) for r in rows if matches(r[-1], pats) or (len(r) == 3 and matches(r[1], pats))]


def run_git(args, check=True, text=False):
    r = subprocess.run(["git", "-C", ROOT] + args, capture_output=True, text=True)
    if text:
        if r.returncode:
            raise Fail(f"git {' '.join(args)}：{r.stderr.strip()}")
        return r.stdout
    if check and r.returncode:
        raise Fail(f"git {' '.join(args)}：{r.stderr.strip()}")
    return r.returncode


def load(src):
    if src.startswith(("http://", "https://")):
        with urllib.request.urlopen(src, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    with open(src, encoding="utf-8") as f:
        return json.load(f)


def report(src, lock, git=None):
    """(変わったファイルがあるか, [出力の行])"""
    t = targets(lock)
    if t is None:
        return False, [f"{src}：{REPO} を読んでいない"]
    commit, pats = t
    ch = changed(commit, pats, git)
    L = [f"{src}：{REPO} の commit {commit[:7]}、読むファイルの指定 {len(pats)}件"]
    if not ch:
        return False, L + ["  読むファイルに、中身が変わったものは無い。inputs.lock.json は上げなくてよい"]
    n = {k: sum(1 for s, _ in ch if s == k) for k in "AMD"}
    L.append(f"  読むファイルのうち、足された {n['A']}件、変わった {n['M']}件、無くなった {n['D']}件")
    for s, p in [x for x in ch if x[0] != "A"][:20]:
        L.append(f"  - {'変わった' if s == 'M' else '無くなった' if s == 'D' else s}：{p}")
    rest = [x for x in ch if x[1] != LEDGER]
    if not rest:
        L.append(f"  変わったのは資料の台帳（{LEDGER}）だけ。そのリポジトリでデータを作り直し、データが変わるときだけ上げる")
    elif all(s == "A" for s, _ in rest):
        L.append("  台帳のほかは、新しいファイルが足されただけ。新しい資料を使うリポジトリ（全部の資料を読む hino-shiryo など）は inputs.lock.json を上げる")
    else:
        L.append("  inputs.lock.json を上げる（そのリポジトリの手順で）")
    return True, L


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    any_changed = False
    try:
        for src in argv:
            c, L = report(src, load(src))
            any_changed = any_changed or c
            print("\n".join(L))
    except (Fail, OSError, ValueError, KeyError) as e:
        print(f"読めない：{e}", file=sys.stderr)
        return 2
    return 1 if any_changed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
