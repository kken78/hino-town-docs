"""保存版の確かめ（DOCS_SCHEMA.md §14）。

台帳 data/sources.tsv の url と、shiga-hino-plans の原典の台帳 data/sources_index.tsv の url について、
Webアーカイブ（web.archive.org）に取得日以後の保存版があるかを一覧（CDX）に問い合わせ、無いものは
Save Page Now に保存を頼む（アカウントは使わない）。結果を archive.tsv と Markdown（と JSON）で出す。
台帳・テキストは変えない。data/archive.tsv も変えない（取り込みの日に、作った archive.tsv をコミットする）。

  python3 -B tools/watch_archive.py                       確かめて、保存版の無いものは頼む（頼むのは --seconds まで）
  python3 -B tools/watch_archive.py --dry-run             確かめるだけで、保存は頼まない
  python3 -B tools/watch_archive.py --plans <ファイル>    shiga-hino-plans の sources_index.tsv を手元のファイルから読む
                                                         （既定は GitHub の main の版）
  python3 -B tools/watch_archive.py --json out.json       結果を JSON にも書く（Actions の Issue づくりに使う）

一覧への問い合わせに失敗した url は、全部を回ったあとに1回だけ問い合わせ直す。2回とも失敗した url は status unknown
（確かめられなかった）とし、保存は頼まない。割合でその回の全部を止めることはしない（§14。2026-12-07）。

終了コード：0 終えた（確かめられなかった url があっても0）／2 失敗（台帳が読めない、確かめられた url が0件）
"""
import argparse
import csv
import io
import json
import os
import http.client
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
USER_AGENT = "hino-town-docs-archive/1.0 (+https://github.com/kken78/hino-town-docs)"
PLANS_URL = "https://raw.githubusercontent.com/kken78/shiga-hino-plans/main/data/sources_index.tsv"
CDX = "https://web.archive.org/cdx/search/cdx"
SAVE = "https://web.archive.org/save/"
CDX_INTERVAL = 1.0      # §14：一覧への問い合わせは1秒に1件以内
SAVE_INTERVAL = 20.0    # §14：保存の依頼は20秒に1件以内（1分に3件以内）
SAVE_SECONDS = 4 * 3600  # §14：1回の実行で頼むのは4時間分まで
TOTAL_SECONDS = 330 * 60  # §14：一覧への問い合わせ（やり直しを含む）と保存の依頼を合わせて5時間30分まで
                          # （watch.yml の job archive の timeout-minutes 360 より30分短く）
CDX_TIMEOUT = 30        # §14：一覧の返事を待つのは30秒まで（2026-12-07 に60秒から改めた）
SAVE_TIMEOUT = 180
JST = timezone(timedelta(hours=9))
COLUMNS = ["url", "src", "latest", "since", "checked", "status", "fails", "unknowns", "note"]
STATUSES = ("ok", "requested", "failed", "pending", "unknown")
TIMEOUT_CODE = -2       # http_get が時間切れを返す状態
NOT_ASKED = "時間の上限で問い合わせなかった"
TS_RE = re.compile(r"/web/(\d{14})")


class Fail(Exception):
    pass


# ---- 通信（試験では差し替える） ----

def http_get(url, timeout):
    """(HTTP の状態, 本文の文字, 見出し)。時間切れは (-2, 理由, {})、つながらないときは (-1, 理由, {})。試し直さない。"""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace"), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, "", dict(e.headers or {})
    except urllib.error.URLError as e:
        if isinstance(e.reason, (socket.timeout, TimeoutError)):
            return TIMEOUT_CODE, str(e), {}
        return -1, str(e), {}
    except (socket.timeout, TimeoutError) as e:
        return TIMEOUT_CODE, str(e), {}
    except (OSError, http.client.HTTPException) as e:
        return -1, str(e), {}


class Pacer:
    """間を空ける。clock と sleep は試験で差し替える。"""

    def __init__(self, interval, clock=time.monotonic, sleep=time.sleep):
        self.interval, self.clock, self.sleep, self.last = interval, clock, sleep, None

    def wait(self):
        if self.last is not None:
            rest = self.interval - (self.clock() - self.last)
            if rest > 0:
                self.sleep(rest)
        self.last = self.clock()


# ---- 一覧（CDX） ----

def cdx_query(url, get=None):
    """(保存日時, 理由)。保存日時は、状態が 200 の保存版のいちばん新しいもの（14桁）か、無ければ ""。
    問い合わせに失敗したら (None, 理由)。理由は「時間切れ」「HTTP <状態>」「つながらない」「返事が読めない」"""
    get = get or http_get
    q = urllib.parse.urlencode({"url": url, "output": "json", "fl": "timestamp,statuscode",
                                "filter": "statuscode:200", "limit": "-1"})
    code, body, _ = get(f"{CDX}?{q}", CDX_TIMEOUT)
    if code == TIMEOUT_CODE:
        return None, "時間切れ"
    if code < 0:
        return None, "つながらない"
    if code != 200:
        return None, f"HTTP {code}"
    body = body.strip()
    if not body:
        return "", ""
    try:
        rows = json.loads(body)
    except ValueError:
        return None, "返事が読めない"
    if not isinstance(rows, list) or any(not isinstance(r, list) for r in rows):
        return None, "返事が読めない"
    rows = [r for r in rows[1:] if r and isinstance(r[0], str) and re.fullmatch(r"\d{14}", r[0])]
    return max((r[0] for r in rows), default=""), ""


def cdx_latest(url, get=None):
    """状態が 200 の保存版の、いちばん新しい保存日時（14桁）。無ければ ""。問い合わせに失敗したら None。
    （巡回 watch_docs.py が、掲載が終わった資料の保存版の候補を探すのに使う）"""
    return cdx_query(url, get)[0]


def save(url, get=None):
    """('requested'|'failed'|'throttled', 保存日時 or "", note)"""
    get = get or http_get
    code, _, headers = get(SAVE + url, SAVE_TIMEOUT)
    if code == 429:
        return "throttled", "", "Webアーカイブに断られた（HTTP 429）"
    if code in (200, 201, 302):
        loc = headers.get("Content-Location") or headers.get("Location") or ""
        m = TS_RE.search(loc)
        return "requested", (m.group(1) if m else ""), ""
    return "failed", "", f"保存を頼めなかった（HTTP {code}）"


# ---- 台帳 ----

def read_tsv_text(text, name):
    if text.startswith("﻿") or "\r" in text:
        raise Fail(f"{name}：BOM か CR がある")
    return list(csv.DictReader(io.StringIO(text), delimiter="\t"))


def load_text(path_or_url, get=None):
    get = get or http_get
    if re.match(r"https?://", path_or_url):
        code, body, _ = get(path_or_url, CDX_TIMEOUT)
        if code != 200:
            raise Fail(f"{path_or_url} が読めない（HTTP {code}）")
        return body
    with open(path_or_url, encoding="utf-8", newline="") as f:
        return f.read()


def targets(sources, plans):
    """url ごとに1つ。{url: {"src": [...], "since": "YYYY-MM-DD" or ""}}。台帳の removed がある url は除く（§14）"""
    removed = {r["url"] for r in sources if (r.get("removed") or "").strip()}
    t = {}

    def add(url, src, since):
        if not url or url in removed:
            return
        x = t.setdefault(url, {"src": [], "since": None})
        x["src"].append(src)
        # 境の日：取得日。空の行は境なし。両方にあるときは遅いほう
        if since:
            x["since"] = max(x["since"] or "", since)
        elif x["since"] is None:
            x["since"] = ""
    for r in sources:
        add(r["url"], r["id"], r.get("fetched", ""))
    for r in plans:
        if r.get("file"):
            add(r["url"], f"plans:{r['id']}/{r['file']}", r.get("fetched", ""))
    for x in t.values():
        x["since"] = x["since"] or ""
    return t


def is_ok(latest, since):
    return bool(latest) and (not since or latest[:8] >= since.replace("-", ""))


# ---- 本体 ----

def run(sources, plans, prev, today, get=None, dry_run=False, seconds=SAVE_SECONDS, limit=TOTAL_SECONDS,
        clock=time.monotonic, sleep=time.sleep, log=None):
    """(行の並び, 集計)。集計は {"first_fail": 1回目に失敗した数, "recovered": やり直しで確かめられた数,
    "unknown": 確かめられなかった url の並び, "reasons": {理由: 数}, "cdx_seconds": 問い合わせにかかった秒,
    "save_seconds": 保存の依頼に使えた秒}。確かめられた url が0件なら Fail（§14）"""
    get = get or http_get
    t = targets(sources, plans)
    prev = {r["url"]: r for r in prev}
    cdx_pace, save_pace = Pacer(CDX_INTERVAL, clock, sleep), Pacer(SAVE_INTERVAL, clock, sleep)
    begin = clock()
    found, first = {}, {}          # found：url → 保存日時。first：1回目に失敗した url → 理由

    def ask(url):
        if clock() - begin >= limit:
            return None, NOT_ASKED
        cdx_pace.wait()
        return cdx_query(url, get)

    order = sorted(t)
    for n, url in enumerate(order):
        latest, why = ask(url)
        if latest is None:
            first[url] = why
        else:
            found[url] = latest
        if log and (n + 1) % 100 == 0:
            log(f"一覧を確かめた：{n + 1} / {len(t)}（失敗 {len(first)}）")
    # §14 手順2：失敗した url は、全部を回ったあとに1回だけ問い合わせ直す
    second = {}
    retry = [u for u in order if u in first and first[u] != NOT_ASKED]
    if log and retry:
        log(f"一覧への問い合わせに失敗した {len(retry)} 件を問い合わせ直す")
    for url in order:
        if url not in first:
            continue
        if first[url] == NOT_ASKED:
            second[url] = NOT_ASKED
            continue
        latest, why = ask(url)
        if latest is None:
            second[url] = why
        else:
            found[url] = latest
    cdx_seconds = clock() - begin

    rows, reasons, unknown = {}, {}, []
    for url in order:
        x, p = t[url], prev.get(url, {})
        row = {"url": url, "src": "・".join(x["src"]), "since": x["since"], "checked": today, "latest": "", "status": "",
               "fails": "", "unknowns": "0", "note": ""}
        if url in found:
            row["latest"] = found[url]
            if is_ok(found[url], x["since"]):
                row.update(status="ok", fails="0")
        else:
            unknown.append(url)
            why = second[url]
            # 理由ごとの数は2回目の理由で数える。やり直しを時間の上限で問い合わせなかったときは1回目の理由で数える
            key = first[url] if why == NOT_ASKED else why
            reasons[key] = reasons.get(key, 0) + 1
            note = (f"一覧（CDX）に{why}" if first[url] == NOT_ASKED else
                    f"一覧（CDX）に問い合わせられなかった（1回目：{first[url]}。{why}）" if why == NOT_ASKED else
                    f"一覧（CDX）に2回とも問い合わせられなかった（1回目：{first[url]}、2回目：{why}）")
            row.update(latest=p.get("latest", ""), status="unknown", fails=p.get("fails", "0") or "0",
                       unknowns=str(int(p.get("unknowns") or 0) + 1), note=note)
        rows[url] = row
    if t and not found:
        detail = "、".join(f"{k} {v}件" for k, v in sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0])))
        raise Fail(f"一覧（CDX）で確かめられた url が0件（対象 {len(t)} 件。理由：{detail}）。"
                   "Webアーカイブに届いていないとみられる。保存は頼まずに終える")

    # §14：保存の依頼に使えるのは、4時間と、全体の上限から問い合わせにかかった時間を引いた残りの、短いほう
    save_seconds = max(0.0, min(seconds, limit - cdx_seconds))
    # §14 頼む順：保存版が1つも無いものを先に、次に取得日より前の保存版しか無いもの。組の中は取得日の新しい順、
    # 同じなら url の字の順（取得日が空のものは組の最後）
    need = [u for u in order if not rows[u]["status"]]
    need.sort(key=lambda u: rows[u]["since"], reverse=True)   # order が url の字の順なので、安定な並べ替えで同じ日は字の順
    need.sort(key=lambda u: bool(rows[u]["latest"]))
    start, throttled = clock(), False
    for url in need:
        row, p = rows[url], prev.get(url, {})
        pf = int(p.get("fails") or 0)
        if dry_run:
            row.update(status="pending", fails=str(pf), note="保存を頼んでいない（--dry-run）")
            continue
        if not throttled and clock() - start < save_seconds:
            save_pace.wait()
        if throttled or clock() - start >= save_seconds:
            row.update(status="pending", fails=str(pf),
                       note="Webアーカイブに断られたので次の月に回した" if throttled else "時間の上限で次の月に回した")
            continue
        st, ts, note = save(url, get)
        if st == "throttled":
            throttled = True
            row.update(status="pending", fails=str(pf), note=note + "。次の月に回した")
        elif st == "requested":
            row.update(status="requested", fails="0", note=(f"保存日時 {ts}" if ts else ""))
        else:
            row.update(status="failed", fails=str(pf + 1), note=note)
    out = [rows[u] for u in order]
    stats = {"first_fail": len(first), "recovered": len(first) - len(unknown), "unknown": unknown,
             "reasons": dict(sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0]))),
             "cdx_seconds": round(cdx_seconds), "save_seconds": round(save_seconds)}
    return out, stats


def reasons_text(reasons):
    return "、".join(f"{k} {v}件" for k, v in reasons.items()) or "なし"


def report(rows, stats, day, plans_from, dry_run):
    by = {s: [r for r in rows if r["status"] == s] for s in STATUSES}
    L = [f"保存版の確かめ（{day}）。対象 {len(rows)} 件（台帳と shiga-hino-plans の原典。台帳の removed がある行は除く）。"
         f"取得日以後の保存版がある {len(by['ok'])} 件、保存を頼んだ {len(by['requested'])} 件、"
         f"失敗 {len(by['failed'])} 件、次の月に回した {len(by['pending'])} 件、"
         f"確かめられなかった {len(by['unknown'])} 件。", f"shiga-hino-plans の台帳：{plans_from}",
         f"一覧（CDX）への問い合わせ：1回目に失敗 {stats['first_fail']} 件、問い合わせ直して確かめられた {stats['recovered']} 件、"
         f"2回とも失敗（確かめられなかった）{len(stats['unknown'])} 件。理由ごと（2回目）：{reasons_text(stats['reasons'])}",
         f"かかった時間：一覧への問い合わせ {stats['cdx_seconds'] // 60} 分。保存の依頼に使えた時間 {stats['save_seconds'] // 60} 分"]
    if dry_run:
        L.append("--dry-run：保存は頼んでいない")
    L.append("")
    for s, title in (("requested", "保存を頼んだ"), ("failed", "頼んだが失敗した"), ("pending", "次の月に回した"),
                     ("unknown", "確かめられなかった（保存は頼んでいない）")):
        L.append(f"## {title}（{len(by[s])}件）")
        items = by[s]
        if s == "failed":
            items = sorted(items, key=lambda r: -int(r["fails"] or 0))
        if s == "unknown":
            items = sorted(items, key=lambda r: -int(r["unknowns"] or 0))
            months = {}
            for r in items:
                months[int(r["unknowns"] or 0)] = months.get(int(r["unknowns"] or 0), 0) + 1
            if items:
                L.append("続けて確かめられていない月の数ごと：" + "、".join(f"{m}か月 {n}件" for m, n in sorted(months.items(), reverse=True)))
                L.append("")
        L += [f"- {r['src']}：{r['url']}（保存版 {r['latest'] or 'なし'}、境の日 {r['since'] or 'なし'}"
              f"{'、続けて失敗 ' + r['fails'] + 'か月' if s == 'failed' else ''}"
              f"{'、続けて確かめられていない ' + r['unknowns'] + 'か月' if s == 'unknown' else ''}）"
              f"{('。' + r['note']) if r['note'] else ''}"
              for r in items[:300]] or ["- なし"]
        if len(items) > 300:
            L.append(f"- ほか {len(items) - 300} 件（全部は archive.tsv にある）")
        L.append("")
    return "\n".join(L)


def write_tsv(path, rows):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(COLUMNS)
        for r in rows:
            w.writerow([str(r.get(c, "")).replace("\t", " ").replace("\n", " ") for c in COLUMNS])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sources", default=os.path.join(ROOT, "data", "sources.tsv"))
    ap.add_argument("--plans", default=PLANS_URL, help="shiga-hino-plans の sources_index.tsv（ファイルか URL）")
    ap.add_argument("--prev", default=os.path.join(ROOT, "data", "archive.tsv"), help="前の月の archive.tsv（失敗の続いた月を数える）")
    ap.add_argument("--out", default=os.path.join(ROOT, "build", "archive"))
    ap.add_argument("--json", help="結果の JSON")
    ap.add_argument("--dry-run", action="store_true", help="確かめるだけで、保存は頼まない")
    ap.add_argument("--seconds", type=int, default=SAVE_SECONDS, help="保存を頼む時間の上限（秒）")
    ap.add_argument("--limit", type=int, default=TOTAL_SECONDS,
                    help="一覧への問い合わせと保存の依頼を合わせた時間の上限（秒）。保存の時間はここから問い合わせの時間を引いた残りまで")
    ap.add_argument("--date", help="確かめた日（既定は今日。JST）")
    a = ap.parse_args(argv)
    day = a.date or datetime.now(JST).strftime("%Y-%m-%d")
    try:
        with open(a.sources, encoding="utf-8", newline="") as f:
            sources = read_tsv_text(f.read(), a.sources)
        plans = read_tsv_text(load_text(a.plans), a.plans)
        prev = []
        if os.path.exists(a.prev):
            with open(a.prev, encoding="utf-8", newline="") as f:
                prev = read_tsv_text(f.read(), a.prev)
        rows, stats = run(sources, plans, prev, day, dry_run=a.dry_run, seconds=a.seconds, limit=a.limit,
                          log=lambda m: print(m, file=sys.stderr))
    except Fail as e:
        print(str(e), file=sys.stderr)
        return 2
    out_tsv = os.path.join(a.out, "archive.tsv")
    write_tsv(out_tsv, rows)
    if a.json:
        by = {s: [r for r in rows if r["status"] == s] for s in STATUSES}
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"date": day, "total": len(rows), "counts": {s: len(v) for s, v in by.items()},
                       "items": [r for r in rows if r["status"] != "ok"], "cdx_errors": stats["unknown"],
                       "cdx_first_fail": stats["first_fail"], "cdx_recovered": stats["recovered"],
                       "unknown_reasons": stats["reasons"], "cdx_seconds": stats["cdx_seconds"],
                       "save_seconds": stats["save_seconds"], "out": out_tsv}, f, ensure_ascii=False, indent=1)
    print(report(rows, stats, day, a.plans, a.dry_run))
    return 0


if __name__ == "__main__":
    sys.exit(main())
