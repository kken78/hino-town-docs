"""総合戦略（第1期）の施策検証結果報告書の表の、人の確認のページを作り、結果を取り込む（DOCS_SCHEMA.md 13.18 の「人の確認」）。

  python3 -B tools/kakunin_senryaku1.py page …（下）
      確認のページ（index.html と画像のフォルダ img/）を作る。既定の場所は build/kakunin-senryaku1/（.gitignore の対象）
  python3 -B tools/kakunin_senryaku1.py torikumi <結果の JSON> [--date YYYY-MM-DD]
      確認のページが書き出した JSON を、検収の台帳と人が決めた字の表（yomi/senryaku1/hito.tsv）に取り込み、
      senryaku1-kian と senryaku1-check を動かし直す。範囲の外の行が1件でもあれば、何も変えずに止める
      --atsukai <扱いの表>（yomi/senryaku1/kakunin/atsukai.tsv）を付けると、所の選んだものを扱いの表で置き換えてから、
      行の結果を作り直して取り込む（依頼者の入力が原典の誤字を直したものだった所。DOCS_SCHEMA.md 13.18）
  python3 -B tools/kakunin_senryaku1.py hani
      範囲の行の数を出す

範囲：台帳の checked が空の行と、H4 の18枚のシートの行の全部（シート・KPI・項目・担当部署の欄）。
ほかに、読みの分かれた所（kakunin_senryaku1_basho.py）のある行は、「違う」（人が直した字）だけを取り込む。

  python3 -B tools/kakunin_senryaku1.py gazo --pdf <原典の PDF のフォルダ> --out <ページの画像のフォルダ>
      読みの分かれた所のあるページを、300dpi の PNG にする（横向きのページは回す）。そのあと NDLOCR-Lite で読む
  python3 -B tools/kakunin_senryaku1.py page --pdf <原典の PDF のフォルダ> --gazo <ページの画像のフォルダ> --ocr <NDLOCR-Lite の出力のフォルダ> [--out <場所>]
"""
import argparse
import glob
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import htd  # noqa: E402
import kozo  # noqa: E402
import kozo_senryaku1 as K  # noqa: E402
import kozo_senryaku1_yomi as Y  # noqa: E402
from kozo import Stop  # noqa: E402

ROOT = htd.ROOT
OUT = os.path.join(ROOT, "build", "kakunin-senryaku1")
MAX_BYTES = 60 * 1000 * 1000
LONG_A4 = 2100      # PDF のページの長い辺が 1,000pt 以下のページの、画像の長い辺（A4 で約180dpi）
LONG_BIG = 3000     # それより大きいページ
QUALITY = 55

NENDO_J = {"H27": "平成27年度", "H28": "平成28年度", "H29": "平成29年度", "H30": "平成30年度", "R1": "令和元年度", "R2": "令和2年度"}
TABLE_J = {"senryaku1-sheet": "シートの欄", "senryaku1-kpi": "成果指標（KPI）の表の行", "senryaku1-bun": "欄の項目",
           "senryaku1-tantou": "担当部署の欄", "senryaku1-ichiran": "一覧表の行", "senryaku1-ichiran-comment": "一覧表の検証委員からのコメント",
           "senryaku1-minaoshi": "KPI の見直しの表"}
RAN_J = {"naiyo": "施策内容", "jokyo": "② 取り組み状況", "kongo": "③ 今後の取り組み", "seika": "④《実施していること》",
         "dekiteinai": "④《実施できていないこと》", "konnan": "④《実施が困難なこと》", "n4": "④ 見出しの前の字",
         "fumaete": "⑤《基本目標、基本的方向を踏まえて》", "kadai": "⑤《今後の課題》", "n5": "⑤ 見出しの前の字",
         "comment": "外部検証のコメント", "sai_sagatta": "【評価が下がったことに対しての懇話会からの再コメント】",
         "sai_hikui": "【評価が低いままのことに対しての懇話会からの再コメント】", "tantouka": "【担当課からのコメント】"}
COL_J = {"insatsu_page": "印刷のページ番号", "kihon_no": "基本目標の番号", "kihon": "基本目標", "no": "施策№", "name": "施策の名前",
         "nendo": "年度", "shihyo_su": "指標の数", "kekka": "⑥検証結果", "shihyo": "指標名", "mokuhyo": "目標", "jisseki": "実績",
         "tasseiritsu": "達成率", "mokuhyo_ji": "目標（数でない字）", "jisseki_ji": "実績（数でない字）",
         "tasseiritsu_ji": "達成率（数でない字）", "tani": "単位", "line": "字", "ji": "担当部署", "ten1": "①", "ten2": "②",
         "ten3": "③", "ten4": "④", "ten5": "⑤", "gokei": "合計", "ryo": "量的検証", "shitsu": "質的検証", "riyu": "見直した理由",
         "mae": "見直しの前", "ato": "見直しの後"}
SKIP_COLS = {"shu", "kazoe"}
KIND_J = {"a": "同じ報告書の一覧表とシートで、検証結果の字が違います",
          "b": "報告書どうしで、一覧表の同じ施策・同じ年度の行の字が違います",
          "c": "一覧表の①と、KPI の達成率から求めた点が違います",
          "r": "達成率の計算が合いません",
          "m": "最後の年度の目標と、目標値の行の目標が違います",
          "k": "ほかの報告書の、同じ指標・同じ年度の値と違います", "kr": "ほかの報告書の、同じ指標・同じ年度の達成率と違います",
          "kt": "ほかの報告書の、同じ指標・同じ年度の値と違います"}
BAD_WORDS = re.compile(r"\b(c[1-6]|yomenai|kettei|miwakerarenai|dochira|kazoe|tsv|auto:ai|auto:pdftext|tasseiritsu|jisseki|mokuhyo|shihyo|tani)\b|起票|検収|台帳")


def esc(s):
    return html.escape(s or "", quote=True)


# ---- 範囲 ----

def disp_page(table, r):
    return int(r["page"])


def scope(root=ROOT):
    """範囲の行。台帳の行の順"""
    T = K.load_all(root)
    ledger = K.load_ledger(root)
    sheet_page = {(r["doc"], r["page"]): r["sheet_page"] for r in T["senryaku1-sheet"]}
    sheet_of = {(r["doc"], r["sheet_page"]): r for r in T["senryaku1-sheet"] if r["page"] == r["sheet_page"]}
    h4 = {}
    for a in ledger:
        m = re.search(r"要人確認:H4 ([^。]+)", a["note"]) or (re.search(r"H4 ([^（。]+)", a["note"]) if a["reviewer"] and not a["reviewer"].startswith("auto:") else None)
        if m and a["table"] in K.H4_TABLES:
            d, p = a["row"].split("/")[:2]
            h4[(d, sheet_page.get((d, p), p))] = m.group(1).strip()
    rows_by = {}
    for t in K.TABLES:
        f = K.IDS[t]
        for r in T[t]:
            rows_by[(t, f(r))] = r
    out = []
    for a in ledger:
        r = rows_by.get((a["table"], a["row"]))
        if r is None:
            raise Stop(f"台帳の行が表に無い：{a['table']} {a['row']}")
        sk = None
        if a["table"] in K.H4_TABLES:
            sk = (r["doc"], sheet_page.get((r["doc"], r["page"]), r["page"]))
        in_h4 = sk in h4 if sk else False
        need = a["checked"] != "✓"
        if not (need or in_h4):
            continue
        out.append(dict(a=a, r=r, need=need, h4=h4.get(sk) if in_h4 else None, sheet=sk, sheet_row=sheet_of.get(sk) if sk else None))
    return out, h4, T


# ---- 画面の字 ----

def why_list(note, h4):
    out = []
    note = re.sub(r"（(a|b|d|e|f|dochira-demo-nai|yomenai|miwakerarenai)。c/c\d\.tsv の \d+ 行）", "", note)
    for part in sents(note):
        if not part.startswith("要人確認:"):
            continue
        p = part[len("要人確認:"):]
        if p.startswith("段1"):
            out.append("PDF の中の文字と照らして、合わない所があります（" + clean(p[3:]) + "）")
        elif "3人めの読みで決めた" in p:
            out.append("2人の読み手の読みが分かれた所を、3人めが画像を見て決めました。")
        elif "書いていない" in p:
            out.append("2人の読み手の読みが分かれ、字を決めていません（表は空です）。画像の字を「違う」で入れてください。")
        elif "原典の文字の字を採った" in p:
            out.append("2人の読みと PDF の中の文字が違い、PDF の中の文字を採りました（もとの資料の誤字かもしれません）。")
        elif "画像で決められなかった" in p:
            out.append("別の読み手の字と違う所を画像で確かめましたが、決められませんでした（表の字のままです）。")
        elif "f の字と違う所を画像で決めた" in p:
            out.append("字を直さずに写した別の読み手の字と違う所を、画像を見て決めました。")
        elif "表に字の無かった項目" in p:
            out.append("2人の読みが分かれて字の無かった項目を、別の読み手の読みと画像で決めました。")
        elif "読めない字" in p:
            out.append("画像で読み取れなかった字（〓）があります。読めるなら、正しい字を「違う」で入れてください。")
        elif p.startswith("照合"):
            m = re.match(r"照合 \((\w+)\)\s*(.*)", p)
            k, rest = (m.group(1), m.group(2)) if m else ("", p)
            out.append(KIND_J.get(k, "ほかの所の値と違います") + ("：" + clean(rest) if rest else "") + "。どちらが正しいかではなく、この行の字が画像と同じかを見てください。")
        elif p.startswith("H4"):
            continue
        else:
            out.append(clean(p))
    if h4:
        out.append("抜き取り：このシートは、行の全部を画像と見比べます（" + h4 + "）。")
    return out


def clean(s):
    s = re.sub(r"（(a|b|d|e|f|dochira-demo-nai|yomenai|miwakerarenai)。c/c\d\.tsv の \d+ 行）", "", s)
    s = re.sub(r"[（(]?c/c\d\.tsv の \d+ 行[）)]?", "", s)
    s = re.sub(r"（[^）]*\.tsv[^）]*）", "", s)
    s = re.sub(r"yomi/senryaku1/hito\.tsv の \d+ 行", "人が決めた字の表", s)
    for a, b in (("読み手 f の字", "別の読み手の字"), ("読み手 f の読み", "別の読み手の読み"), ("f の読み", "別の読み手の読み"),
                 ("3人めの読みで", "3人めが画像を見て"), ("原典の文字の字", "PDF の中の文字"), ("原典の文字", "PDF の中の文字"),
                 ("（kettei", "（"), ("。書いていない", "。表には書いていない"), ("、書いていない", "、表には書いていない")):
        s = s.replace(a, b)
    s = re.sub(r"\b([abde])「", lambda m: {"a": "読み1「", "b": "読み2「", "d": "読み1「", "e": "読み2「"}[m.group(1)], s)
    for c, j in sorted(COL_J.items(), key=lambda x: -len(x[0])):
        s = re.sub(r"(?<![a-z_])" + c + r"(?![a-z_]) ?", ("この項目の字" if c == "line" else j), s)
    s = re.sub(r"\((\w+)\)", lambda m: "", s) if re.search(r"\((k|kr|kt|a|b|c|r|m|rg)\)", s) else s
    s = re.sub(r"（(a|b|d|e|dochira-demo-nai|yomenai|miwakerarenai)）", "", s)
    return s.strip(" 　")


def sents(note):
    """「。」で文に分ける（かっこ（）と「」の中の「。」では分けない）"""
    out, cur, depth = [], "", 0
    for ch in note:
        if ch in "（「(":
            depth += 1
        elif ch in "）」)":
            depth = max(0, depth - 1)
        if ch == "。" and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    out.append(cur)
    return [x for x in out if x]


def bold_diff(x, y):
    i = 0
    while i < min(len(x), len(y)) and x[i] == y[i]:
        i += 1
    j = 0
    while j < min(len(x), len(y)) - i and x[-1 - j] == y[-1 - j]:
        j += 1
    def mk(s):
        mid = s[i:len(s) - j]
        return esc(s[:i]) + "<b>" + (esc(mid) if mid else "（無し）") + "</b>" + esc(s[len(s) - j:])
    return mk(x), mk(y)


def ronten(note):
    """表の行の note の、読みの違い（違う所を太字にする）"""
    out = []
    note = re.sub(r"（(a|b|d|e|f|dochira-demo-nai|yomenai|miwakerarenai)。c/c\d\.tsv の \d+ 行）", "", note)
    for sent in sents(note):
        if not sent or "の読みとも同じ" in sent or sent.startswith("kazoe") or "人が画像で決めた字" in sent:
            continue
        if not re.search(r"「", sent):
            continue
        s = clean(sent)
        qs = list(re.finditer(r"「([^」]*)」", s))
        h, pos = "", 0
        k = 0
        while k < len(qs):
            q = qs[k]
            h += esc(s[pos:q.start()])
            sep = s[q.end():qs[k + 1].start()] if k + 1 < len(qs) else None
            if sep is not None and len(sep) <= 14 and ("、" in sep or sep.startswith("と")):
                a, b = bold_diff(q.group(1), qs[k + 1].group(1))
                h += "「" + a + "」" + esc(s[q.end():qs[k + 1].start()]) + "「" + b + "」"
                pos = qs[k + 1].end()
                k += 2
            else:
                h += "「" + esc(q.group(1)) + "」"
                pos = q.end()
                k += 1
        h += esc(s[pos:])
        out.append(h)
    return out


def head_of(table, r):
    if table == "senryaku1-bun":
        return f"{RAN_J.get(r['ran'], r['ran'])} の {r['n']} つめの項目"
    if table == "senryaku1-kpi":
        return f"指標 {r['shihyo_n']}「{r['shihyo']}」の {r['nendo']} の行"
    if table == "senryaku1-tantou":
        return f"担当部署の欄の {r['n']} つめ"
    if table == "senryaku1-ichiran":
        return f"施策 {r['kihon_no']}-{r['no']} の {r['nendo']} の行"
    if table == "senryaku1-ichiran-comment":
        return f"施策 {r['kihon_no']}-{r['no']} のコメントの {r['n']} つめの項目"
    if table == "senryaku1-minaoshi":
        return f"指標 {r['shihyo_n']}「{r['shihyo']}」の" + ("見直した理由" if r["shu"] == "riyu" else f" {r['nendo']} の行")
    return f"施策 {r['kihon_no']}-{r['no']} のシートの欄"


def cols_of(table, a):
    cols = [c for c in a["cols"].split(",") if c not in SKIP_COLS]
    if table == "senryaku1-kpi":
        cols = [c for c in cols if c != "nendo" and c != "shihyo"] + ["shihyo"]
    return cols


# ---- 画像 ----

def render(pdf_dir, doc, page, out_path, sha):
    pdf = os.path.join(pdf_dir, doc + ".pdf")
    if not os.path.exists(pdf):
        raise Stop(f"原典の PDF が無い：{pdf}")
    if sha.get(doc) is None:
        h = hashlib.sha256(open(pdf, "rb").read()).hexdigest()
        sha[doc] = h
    info = subprocess.run(["pdfinfo", "-f", str(page), "-l", str(page), pdf], capture_output=True, text=True).stdout
    m = re.search(r"Page\s+\d+ size:\s+([\d.]+) x ([\d.]+)", info)
    w, h = float(m.group(1)), float(m.group(2))
    longpt = max(w, h)
    target = LONG_A4 if longpt <= 1000 else LONG_BIG
    dpi = target / (longpt / 72)
    from PIL import Image
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(["pdftoppm", "-f", str(page), "-l", str(page), "-r", f"{dpi:.2f}", "-gray", "-png", pdf, os.path.join(td, "x")], check=True)
        f = glob.glob(os.path.join(td, "x*.png"))[0]
        im = Image.open(f)
        rot = 0
        # 縦長に描かれたページは、表の向きに合わせて右に90度回す。平成28年度と令和元年度の報告書の一覧表のページは、
        # 縦長の紙面に表が縦に置かれているので回さない（2026-12-13 に119ページの画像で確かめた）
        tate = any(doc == d and a <= page <= b for rep, (d, (a, b), _) in Y.ICHIRAN_SPANS.items() if rep in ("H28", "R1"))
        if im.size[1] > im.size[0] and not tate:
            im = im.rotate(-90, expand=True)
            rot = 90
        im.convert("L").save(out_path, "JPEG", quality=QUALITY, optimize=True, progressive=True)
        return im.size, rot


# ---- ページ（kakunin_senryaku1_page.py） ----

# ---- 扱いの表を当てた行の結果の作り直し（DOCS_SCHEMA.md 13.18 の「扱いの表を当てた取り込み」） ----

ATSUKAI_COLS = ["basho", "doc", "page", "table", "row", "col", "hyo", "irai", "ichi", "ni", "atsukai", "ji", "konkyo"]
ATSUKAI = ("hyoji", "irai", "okikae")


def page_points(root, T, ledger):
    """確認のページの所（全角か半角かだけの所を除く）：[(所の id, [[台帳の key, 列, 始め, 終わり], …])]。id は確認のページと同じ作り方"""
    import kakunin_senryaku1_basho as B
    pts, _ = B.build_points(root, T, ledger)
    lk = {(a["table"], a["row"]): a["key"] for a in ledger}
    out = []
    for p in pts:
        if p.get("zenhan"):
            continue
        h = hashlib.sha1(json.dumps([p["src"], p["kind"], [list(x) for x in p["targets"]]], ensure_ascii=False).encode()).hexdigest()[:12]
        out.append(("b" + h, [[lk[(t, rid)], c, s, e] for t, rid, c, s, e in p["targets"]]))
    return out


def page_rows(root, items, T):
    """確認のページの行（確認が要る行、抜き取りの行、所のある行）の、いまの字と印"""
    import kakunin_senryaku1_basho as B
    rows = B.row_index(T)
    need = {it["a"]["key"] for it in items if it["need"]}
    h4k = {it["a"]["key"] for it in items if it["h4"] and not it["need"]}
    return rows, need, h4k


def row_result(v, ps, S):
    """確認のページの rowResult の、所の字を入れる所と同じ決め方。v＝列ごとのいまの字、ps＝[(所の id, 列, 始め, 終わり)]、
    S＝ページの保存の中身。同じ列で範囲を含む所があれば、広いほうの所の字だけを入れる（DOCS_SCHEMA.md 13.18）。
    返り値は (所の字を入れた列ごとの字, 「読めない」の所があるか, 重なりを決めたか)。まだ選んでいない所があれば None"""
    P = S.get("p", {})
    if any(x[0] not in P for x in ps):
        return None
    nv = dict(v)
    yom = False
    used = []
    kasanari = False
    for x in ps:
        if P[x[0]].get("k") == "yomenai":
            yom = True
    by_col = {}
    for x in ps:
        by_col.setdefault(x[1], []).append(x)
    for c, xs in by_col.items():
        keep = []
        for x in xs:
            outer = [y for y in xs if y is not x and y[2] <= x[2] and x[3] <= y[3] and (y[2], y[3]) != (x[2], x[3])]
            same = [y for y in xs if y is not x and (y[2], y[3]) == (x[2], x[3])]
            part = [y for y in xs if y is not x and max(x[2], y[2]) < min(x[3], y[3])
                    and not (y[2] <= x[2] and x[3] <= y[3]) and not (x[2] <= y[2] and y[3] <= x[3])]
            if part:
                raise Stop(f"所の範囲の一部だけが重なる：{x[0]} と {part[0][0]}")
            if outer:
                sx = P[x[0]]
                for y in outer:
                    sy = P[y[0]]
                    if sx.get("k") == "ji" and sy.get("k") != "ji":
                        raise Stop(f"広いほうの所 {y[0]} が字を選んでいないのに、含まれる所 {x[0]} が字を選んでいる")
                    if sx.get("k") == "ji" and sx.get("v", "") not in sy.get("v", ""):
                        raise Stop(f"含まれる所 {x[0]} の字「{sx.get('v')}」が、広いほうの所 {y[0]} の字「{sy.get('v')}」の中に無い")
                if sx.get("k") == "ji" or any(P[y[0]].get("k") == "ji" for y in outer):
                    kasanari = True
                continue
            if same and any(y in keep for y in same):
                sy = P[next(y for y in same if y in keep)[0]]
                if (P[x[0]].get("k"), P[x[0]].get("v")) != (sy.get("k"), sy.get("v")) and "ji" in (P[x[0]].get("k"), sy.get("k")):
                    raise Stop(f"同じ範囲の所 {x[0]} と {same[0][0]} の選んだものが違う")
                continue
            keep.append(x)
        used += keep
    for x in sorted(used, key=lambda a: -a[2]):
        sp = P[x[0]]
        if sp.get("k") == "ji":
            nv[x[1]] = nv[x[1]][:x[2]] + sp["v"] + nv[x[1]][x[3]:]
    return nv, yom, kasanari


def rows_from_hozon(root, S, items, T, ledger):
    """ページの保存の中身から、書き出しの rows を作り直す（確認のページの書き出しと同じ決め方）。返り値は (rows, 重なりを決めた行の key)"""
    rows, need, h4k = page_rows(root, items, T)
    pp = page_points(root, T, ledger)
    by = {}
    for pid, keys in pp:
        for k, c, s0, e0 in keys:
            by.setdefault(k, []).append((pid, c, s0, e0))
    led = {a["key"]: a for a in ledger}
    keys = sorted(need | h4k | set(by))
    R = S.get("r") or {}
    out, kas = [], []
    for k in keys:
        a = led[k]
        r = rows[(a["table"], a["row"])]
        v = {c: r.get(c, "") for c in a["cols"].split(",") if c not in SKIP_COLS}
        ps = by.get(k, [])
        got = row_result(v, ps, S)
        if got is None:
            continue
        nv, yom, kasanari = got
        sr = R.get(k)
        if sr and sr.get("k") == "chigau" and sr.get("ji"):
            for c in sr["ji"]:
                if c in nv:
                    nv[c] = sr["ji"][c]
        ji = {c: nv[c] for c in nv if nv[c] != v[c]}
        if k in need:
            if not ps and not sr:
                continue
            res = dict(kekka="chigau", ji=ji) if ji else dict(kekka="yomenai") if yom else dict(kekka="itchi")
        elif k in h4k:
            if ji:
                res = dict(kekka="chigau", ji=ji)
            elif not sr or sr.get("k") == "chigau":
                continue
            else:
                res = dict(kekka="yomenai") if yom else dict(kekka="itchi")
        elif ji:
            res = dict(kekka="chigau", ji=ji)
        else:
            continue
        if kasanari:
            kas.append(k)
        out.append(dict(key=k, **res))
    return out, kas, by


def load_atsukai(path):
    rows = htd.read_tsv(path, ATSUKAI_COLS)
    bad = [f"{i}：atsukai が {r['atsukai']}" for i, r in enumerate(rows, 2) if r["atsukai"] not in ATSUKAI]
    bad += [f"{i}：okikae なのに ji が空" for i, r in enumerate(rows, 2) if r["atsukai"] == "okikae" and not r["ji"]]
    ids = [r["basho"] for r in rows]
    bad += [f"同じ所が2行 {x}" for x in sorted({x for x in ids if ids.count(x) > 1})]
    if bad:
        raise Stop("扱いの表の形が違う：\n  " + "\n  ".join(bad))
    return rows


def atsukai_memo(x, issue=""):
    if x["atsukai"] == "hyoji":
        hyo = f"表は原典の印刷の字「{x['hyo']}」のまま" if x["hyo"] else "表は原典の印刷のまま（この所に字が無い）"
        return (f"所 {x['basho']}：{hyo}。依頼者の入力「{x['irai']}」は正しいとみられる字"
                f"（読み手2人が印刷は表の字と読んだ。yomi/senryaku1/kakunin/atsukai.tsv" + (f"。原典の誤りの記録 {issue}" if issue else "") + "）")
    if x["atsukai"] == "okikae":
        return (f"所 {x['basho']}：依頼者の入力の字を、取り込みのときに「{x['ji']}」に置き換えた"
                f"（{x['konkyo'].replace('。', '、')}、yomi/senryaku1/kakunin/atsukai.tsv）")
    return f"所 {x['basho']}：依頼者の入力の字にした（{x['konkyo'].replace('。', '、')}、yomi/senryaku1/kakunin/atsukai.tsv）"


def atsukai_issue(root, x):
    """所の記録のある原典の誤りの記録（issues/<doc>.tsv no.N）"""
    p = os.path.join(kozo.struct_dir(root), "issues", x["doc"] + ".tsv")
    if not os.path.exists(p):
        return ""
    for r in htd.read_tsv(p, kozo.ISSUE_COLS):
        if f"{x['table']} {x['row']}" in r["where"] and x["basho"] in r["issue"] + r["evidence"]:
            return f"issues/{x['doc']}.tsv no.{r['no']}"
    return ""


def apply_atsukai(res, atsukai_path, root=ROOT, out=print):
    """結果の JSON の所の選んだものを扱いの表で置き換え、行の結果を作り直す。res を書き換えて返す"""
    S = res.get("hozon")
    if not isinstance(S, dict) or not isinstance(S.get("p"), dict):
        raise Stop("結果の JSON に hozon（所ごとの選んだもの）が無い")
    items, _, T = scope(root)
    ledger = K.load_ledger(root)
    led = {a["key"]: a for a in ledger}
    # 1. 置き換える前の作り直しが、JSON の rows と同じか
    before, kas, by = rows_from_hozon(root, S, items, T, ledger)
    sig = lambda rs: {x["key"]: (x["kekka"], json.dumps(x.get("ji") or {}, ensure_ascii=False, sort_keys=True)) for x in rs}
    a0, b0 = sig(res["rows"]), sig(before)
    diff = sorted(k for k in set(a0) | set(b0) if a0.get(k) != b0.get(k))
    if [k for k in diff if k not in kas]:
        raise Stop("所の選んだものから作り直した行の結果が、JSON の rows と違う：" + "、".join(k for k in diff if k not in kas)[:500])
    if diff:
        out(f"所の範囲が重なる行で、作り直した結果が JSON の rows と違う（広いほうの所の字を採った）：{diff}")
    # 2. 置き換える
    A = load_atsukai(atsukai_path)
    pkeys = {pid: keys for pid, keys in page_points(root, T, ledger)}
    bad = []
    for i, x in enumerate(A, 2):
        sp = S["p"].get(x["basho"])
        if x["basho"] not in pkeys or sp is None:
            bad.append(f"{i}：所 {x['basho']} が結果に無い")
            continue
        tg = [(led[k]["table"], led[k]["row"], c) for k, c, *_ in pkeys[x["basho"]]]
        if (x["table"], x["row"], x["col"]) not in tg:
            bad.append(f"{i}：所 {x['basho']} の行と扱いの表の行が合わない（{tg}）")
        if sp.get("k") != "ji" or sp.get("v") != x["irai"]:
            bad.append(f"{i}：所 {x['basho']} の選んだ字「{sp.get('v')}」が、扱いの表の irai「{x['irai']}」と違う")
    if bad:
        raise Stop("扱いの表を当てない（台帳と表は変えていない）：\n  " + "\n  ".join(bad))
    memo = {}
    for x in A:
        d = S["p"][x["basho"]].get("date")
        if x["atsukai"] == "hyoji":
            S["p"][x["basho"]] = dict(k="ok", date=d)
        elif x["atsukai"] == "okikae":
            S["p"][x["basho"]] = dict(k="ji", v=x["ji"], date=d)
        for k, *_ in pkeys[x["basho"]]:
            memo.setdefault(k, []).append(atsukai_memo(x, atsukai_issue(root, x)))
    after, kas2, _ = rows_from_hozon(root, S, items, T, ledger)
    dates = {x["key"]: x.get("date") for x in res["rows"]}
    for x in after:
        x["date"] = dates.get(x["key"]) or max((S["p"][pid].get("date") or "") for pid, *_ in by.get(x["key"], [])) or None
        if x["key"] in memo:
            x["memo"] = "；".join(memo[x["key"]])
    n_drop = len(set(a0) - {x["key"] for x in after})
    out(f"扱いの表：{len(A)}所（" + "、".join(f"{a} {sum(1 for x in A if x['atsukai'] == a)}" for a in ATSUKAI) + "）。"
        f"行の結果 {len(res['rows'])} → {len(after)}（結果が無くなった行 {n_drop}）")
    res["rows"] = after
    res["_memo_nashi"] = sorted(k for k in memo if k not in {x["key"] for x in after})
    return res


# ---- 取り込み ----

def torikumi(path, root=ROOT, date=None, out=print, atsukai=None):
    with open(path, encoding="utf-8") as fh:
        res = json.load(fh)
    if res.get("kind") != "senryaku1-kakunin" or not isinstance(res.get("rows"), list):
        raise Stop("結果の JSON の形が違う（kind が senryaku1-kakunin、rows が並び）")
    reviewer = (res.get("reviewer") or "").strip()
    if not reviewer:
        raise Stop("結果の JSON に、確認した人（reviewer）が無い")
    if atsukai:
        res = apply_atsukai(res, atsukai, root, out)
        if res["_memo_nashi"]:
            out(f"扱いの表の所を含む行のうち、結果が無くなったので台帳を変えない行（所のある ✓ の行）：{res['_memo_nashi']}")
    items, h4, T = scope(root)
    inscope = {it["a"]["key"]: it for it in items}
    ledger = K.load_ledger(root)
    bykey = {a["key"]: a for a in ledger}
    # 読みの分かれた所のある行（範囲の外でも、「違う」だけは取り込む。13.18 の「人の確認」）
    import kakunin_senryaku1_basho as B
    pts, _ = B.build_points(root, T, ledger)
    rows = B.row_index(T)
    lk = {(a["table"], a["row"]): a for a in ledger}
    for p in pts:
        for t, rid, *_ in p["targets"]:
            a = lk[(t, rid)]
            if a["key"] not in inscope:
                inscope[a["key"]] = dict(a=a, r=rows[(t, rid)], need=False, h4=None, basho_dake=True)
    if "basho" in res and not isinstance(res["basho"], list):
        raise Stop("結果の JSON の basho が並びでない")
    bad = []
    seen = set()
    for i, x in enumerate(res["rows"]):
        k = x.get("key")
        if k in seen:
            bad.append(f"{i}：同じ key が2回 {k}")
        seen.add(k)
        if k not in bykey:
            bad.append(f"{i}：台帳に無い key {k}")
        elif k not in inscope:
            bad.append(f"{i}：範囲の外の行 {k}（{bykey[k]['table']} {bykey[k]['row']}）")
        elif inscope[k].get("basho_dake") and x.get("kekka") != "chigau":
            bad.append(f"{i}：確認が要る行でも抜き取りの行でもない行は「違う」だけを取り込む {k}（{bykey[k]['table']} {bykey[k]['row']}）")
        if x.get("kekka") not in ("itchi", "chigau", "yomenai"):
            bad.append(f"{i}：結果の字が違う {x.get('kekka')}")
        if x.get("kekka") == "chigau":
            it = inscope.get(k)
            ji = x.get("ji") or {}
            if not ji:
                bad.append(f"{i}：「違う」なのに正しい字が無い {k}")
            elif it:
                ok = {c for c in it["a"]["cols"].split(",") if c not in SKIP_COLS}
                for c, v in ji.items():
                    if c not in ok:
                        bad.append(f"{i}：直せない列 {c}（{k}）")
                    elif re.search(r"[\t\r\n]", v or ""):
                        bad.append(f"{i}：正しい字にタブか改行がある {c}（{k}）")
                    elif v == it["r"].get(c, ""):
                        bad.append(f"{i}：正しい字が表の字と同じ {c}（{k}）")
        d = x.get("date") or date
        if not d or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
            bad.append(f"{i}：日付が無いか形が違う {k}")
    if bad:
        raise Stop("結果を取り込まない（台帳と表は変えていない）：\n  " + "\n  ".join(bad[:50]) + (f"\n  ほか {len(bad) - 50}" if len(bad) > 50 else ""))
    # 台帳：一致と読めない
    cnt = dict(itchi=0, yomenai=0, chigau=0)
    hito = K.load_hito(root)
    hkey = {(h["table"], h["row"], h["col"]): h for h in hito}
    for x in res["rows"]:
        a = bykey[x["key"]]
        d = x.get("date") or date
        cnt[x["kekka"]] += 1
        if x["kekka"] == "chigau":
            for c, v in x["ji"].items():
                hkey[(a["table"], a["row"], c)] = dict(table=a["table"], row=a["row"], col=c, ji=v, reviewer=reviewer, date=d,
                                                     memo=(x.get("memo") or "").replace("\t", " ").replace("\n", " "))
            continue
        base = [p.replace("要人確認:", "") for p in a["note"].split("。") if p and not p.startswith("人が確認：")]
        if x["kekka"] == "itchi":
            a.update(checked="✓", reviewer=reviewer, date=d, note=kozo.join_note(*base, f"人が確認：一致（{d}）", x.get("memo", "")))
        else:
            a.update(checked="", reviewer=reviewer, date=d, note=kozo.join_note(*[p if p.startswith("要人確認:") else p for p in a["note"].split("。") if p and not p.startswith("人が確認：")], f"人が確認：画像で読めない（{d}）"))
    kozo.write_table(K.ledger_path(root), kozo.AUDIT_COLS, ledger)
    if cnt["chigau"]:
        kozo.write_table(K.hito_path(root), K.HITO_COLS, sorted(hkey.values(), key=lambda h: (h["table"], h["row"], h["col"])))
    out(f"取り込んだ：一致 {cnt['itchi']}、違う {cnt['chigau']}（人が決めた字の表に書いた）、読めない {cnt['yomenai']}。結果の無い範囲の行は変えていない")
    c1, _ = K.kian(root, out=lambda s: None)
    c2 = K.senryaku1_check(root, out=lambda s: None)[0]
    out(f"senryaku1-kian 終了コード {c1}、senryaku1-check 終了コード {c2}")
    return max(c1, c2)


def hani(root=ROOT, out=print):
    items, h4, T = scope(root)
    n_need = sum(1 for it in items if it["need"])
    n_h4 = sum(1 for it in items if it["h4"])
    out(f"範囲の行 {len(items)}：checked が空 {n_need}、H4 の {len(h4)}枚のシートの行 {n_h4}、重なり {sum(1 for it in items if it['need'] and it['h4'])}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd")
    p0 = sp.add_parser("gazo")
    p0.add_argument("--pdf", required=True)
    p0.add_argument("--out", required=True)
    p1 = sp.add_parser("page")
    p1.add_argument("--pdf", required=True)
    p1.add_argument("--gazo", required=True)
    p1.add_argument("--ocr", required=True)
    p1.add_argument("--out", default=OUT)
    p2 = sp.add_parser("torikumi")
    p2.add_argument("json")
    p2.add_argument("--date")
    p2.add_argument("--atsukai")
    sp.add_parser("hani")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "gazo":
            import kakunin_senryaku1_page as P
            return P.gazo(a.pdf, a.out)
        if a.cmd == "page":
            import kakunin_senryaku1_page as P
            return P.build_page(a.pdf, a.gazo, a.ocr, a.out)
        if a.cmd == "torikumi":
            return torikumi(a.json, date=a.date, atsukai=a.atsukai)
        if a.cmd == "hani":
            return hani()
    except Stop as e:
        print(f"止めた：{e}", file=sys.stderr)
        return 2
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
