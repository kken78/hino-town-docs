"""総合戦略（第1期）の施策検証結果報告書の表の、人の確認のページを作り、結果を取り込む（DOCS_SCHEMA.md 13.18 の「人の確認」）。

  python3 -B tools/kakunin_senryaku1.py page --pdf <原典の PDF のフォルダ> [--out <場所>]
      確認のページ（index.html と画像のフォルダ img/）を作る。既定の場所は build/kakunin-senryaku1/（.gitignore の対象）
  python3 -B tools/kakunin_senryaku1.py torikumi <結果の JSON> [--date YYYY-MM-DD]
      確認のページが書き出した JSON を、検収の台帳と人が決めた字の表（yomi/senryaku1/hito.tsv）に取り込み、
      senryaku1-kian と senryaku1-check を動かし直す。範囲の外の行が1件でもあれば、何も変えずに止める
  python3 -B tools/kakunin_senryaku1.py hani
      範囲の行の数を出す

範囲：台帳の checked が空の行と、H4 の18枚のシートの行の全部（シート・KPI・項目・担当部署の欄）。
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


# ---- ページ ----

def build_page(pdf_dir, out_dir=OUT, root=ROOT, out=print):
    items, h4, T = scope(root)
    import csv
    with open(os.path.join(root, "data", "sources.tsv"), encoding="utf-8", newline="") as fh:
        src = {s["id"]: s for s in csv.DictReader(fh, delimiter="\t")}
    pages = {}
    for it in items:
        r, a = it["r"], it["a"]
        key = (K.REPORT_OF[r["doc"]], r["doc"], disp_page(a["table"], r))
        pages.setdefault(key, []).append(it)
    rep_order = K.REPORTS
    order = sorted(pages, key=lambda k: (rep_order.index(k[0]), k[1], k[2]))
    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(os.path.join(out_dir, "img"))
    sha, data, total = {}, [], 0
    for rep, doc, page in order:
        fn = f"img/{doc}-p{page:03d}.jpg"
        size, rot = render(pdf_dir, doc, page, os.path.join(out_dir, fn), sha)
        total += os.path.getsize(os.path.join(out_dir, fn))
        rows = []
        for it in pages[(rep, doc, page)]:
            a, r = it["a"], it["r"]
            cols = cols_of(a["table"], a)
            sr = it["sheet_row"]
            rows.append(dict(key=a["key"], t=TABLE_J[a["table"]], head=head_of(a["table"], r),
                             shisaku=(f"施策 {sr['kihon_no']}-{sr['no']} {sr['name']}" if sr else ""),
                             cols=[[c, COL_J.get(c, c), r.get(c, "")] for c in cols],
                             why=why_list(a["note"], it["h4"]), ron=ronten(r.get("note", "")),
                             need=it["need"], h4=("|".join(it["sheet"]) if it["h4"] else ""),
                             h4name=(f"施策 {sr['kihon_no']}-{sr['no']} のシート（PDF の {it['sheet'][1]} ページから）" if it["h4"] and sr else "")))
        data.append(dict(rep=NENDO_J[rep], doc=doc, page=page, img=fn, w=size[0], h=size[1], rot=rot,
                         title=src[doc]["title"], url=src[doc]["url"], rows=rows))
    for doc, h in sha.items():
        if h != src[doc]["sha256"]:
            raise Stop(f"原典の PDF の sha256 が資料の台帳と違う：{doc}")
    if total > MAX_BYTES:
        raise Stop(f"画像の合計が {total / 1e6:.1f}MB で、60MB を超える（報告書ごとに分けることを考える）")
    n_need = sum(1 for it in items if it["need"])
    n_h4 = sum(1 for it in items if it["h4"])
    n_both = sum(1 for it in items if it["need"] and it["h4"])
    meta = dict(made=K.TODAY, n=len(items), need=n_need, h4=n_h4, both=n_both, sheets=len(h4), pages=len(data))
    page_html = TEMPLATE.replace("{{DATA}}", json.dumps(dict(meta=meta, pages=data), ensure_ascii=False).replace("</", "<\\/"))
    page_html = page_html.replace("{{N}}", str(len(items))).replace("{{NEED}}", str(n_need)).replace("{{H4}}", str(n_h4)) \
        .replace("{{BOTH}}", str(n_both)).replace("{{SHEETS}}", str(len(h4))).replace("{{PAGES}}", str(len(data))).replace("{{MADE}}", K.TODAY)
    vis = re.sub(r"<script.*?</script>", "", page_html, flags=re.S) + " ".join(
        " ".join(w for w in r["why"]) + " ".join(r["ron"]) + r["head"] + r["t"] for p in data for r in p["rows"])
    bad = sorted(set(m.group(0) for m in BAD_WORDS.finditer(re.sub(r"<[^>]+>", "", vis))))
    if bad:
        raise Stop(f"画面の字に、作る側の言葉がある：{bad}")
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(page_html)
    with open(os.path.join(out_dir, "README.txt"), "w", encoding="utf-8") as fh:
        fh.write(README.format(n=len(items), need=n_need, h4=n_h4, both=n_both, sheets=len(h4), pages=len(data), mb=f"{total / 1e6:.1f}"))
    out(f"確認のページ：{out_dir}/index.html（行 {len(items)}：確認が要る行 {n_need}、抜き取りのシート {len(h4)}枚の行 {n_h4}、重なり {n_both}。"
        f"ページ {len(data)}、画像の合計 {total / 1e6:.1f}MB）")
    return 0


# ---- 取り込み ----

def torikumi(path, root=ROOT, date=None, out=print):
    res = json.load(open(path, encoding="utf-8"))
    if res.get("kind") != "senryaku1-kakunin" or not isinstance(res.get("rows"), list):
        raise Stop("結果の JSON の形が違う（kind が senryaku1-kakunin、rows が並び）")
    reviewer = (res.get("reviewer") or "").strip()
    if not reviewer:
        raise Stop("結果の JSON に、確認した人（reviewer）が無い")
    items, h4, T = scope(root)
    inscope = {it["a"]["key"]: it for it in items}
    ledger = K.load_ledger(root)
    bykey = {a["key"]: a for a in ledger}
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
            a.update(checked="✓", reviewer=reviewer, date=d, note=kozo.join_note(*base, f"人が確認：一致（{d}）"))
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


README = """第1期の施策検証結果報告書の表の、人の確認のページ（hino-town-docs の tools/kakunin_senryaku1.py page が作ったもの）

開き方：このフォルダの index.html をブラウザで開く（file://。インターネットにつながっていなくても動きます）。
        index.html と img/ のフォルダは、同じ場所に置いてください。
行：{n}（確認が要る行 {need}、抜き取りの {sheets}枚のシートの行 {h4}。重なり {both}）。ページ {pages}、画像の合計 {mb}MB
結果：ブラウザに保存されます。終わったら「結果を書き出す」で JSON を保存し、hino-town-docs で
      python3 -B tools/kakunin_senryaku1.py torikumi <JSON のファイル>
      を動かして取り込みます（範囲の外の行があれば、何も変えずに止まります）。
"""


TEMPLATE = r'''<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="robots" content="noindex">
<title>第1期の施策検証結果報告書の表の確認</title>
<style>
body{margin:0;font-family:system-ui,-apple-system,"Hiragino Sans","Noto Sans CJK JP",sans-serif;font-size:16px;line-height:1.6;color:#1a1a1a;background:#f4f6f9}
*{box-sizing:border-box}
header{position:sticky;top:0;z-index:5;background:#fff;border-bottom:1px solid #ccd;padding:8px 12px}
h1{font-size:18px;margin:0 0 4px}
.bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.prog{font-weight:700}
button,select,input,textarea{font:inherit}
button{min-height:44px;padding:4px 12px;border:1px solid #1E4E9C;border-radius:4px;background:#fff;color:#1E4E9C;cursor:pointer}
button.on{background:#1E4E9C;color:#fff;font-weight:700}
main{max-width:1500px;margin:0 auto;padding:12px}
.intro{background:#fff;border:1px solid #ccd;border-radius:6px;padding:12px;margin:0 0 12px}
.pg{background:#fff;border:1px solid #ccd;border-radius:6px;margin:0 0 16px;padding:12px}
.pg h2{font-size:18px;margin:0 0 6px}
.pgw{display:grid;grid-template-columns:minmax(0,3fr) minmax(0,2fr);gap:12px;align-items:start}
.imgw{position:sticky;top:96px;max-height:calc(100vh - 110px);overflow:auto;border:1px solid #ccd;background:#fff}
.imgw img{display:block;width:100%;height:auto}
.imgc{display:flex;gap:8px;flex-wrap:wrap;margin:4px 0}
.row{border-top:1px solid #dde;padding:10px 0}
.row.done{opacity:.75}
.row h3{font-size:16px;margin:0 0 4px}
.tag{display:inline-block;font-size:14px;border:1px solid #555;border-radius:3px;padding:0 6px;margin:0 6px 4px 0}
.tag.need{border-color:#1E4E9C;color:#1E4E9C;font-weight:700}
dl.cv{display:grid;grid-template-columns:auto 1fr;gap:2px 10px;margin:4px 0}
dl.cv dt{color:#555;font-size:14px}
dl.cv dd{margin:0;overflow-wrap:anywhere;white-space:pre-wrap}
.ron,.why{font-size:14px;margin:4px 0;padding:4px 8px;background:#f4f6f9;border-left:3px solid #1E4E9C}
.ron b{background:#ffe58a;font-weight:700}
.ch{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0}
.fix{margin:6px 0;padding:6px;border:1px dashed #999}
.fix label{display:block;font-size:14px;color:#555}
.fix textarea{width:100%;min-height:44px}
.memo{width:100%;min-height:36px;font-size:14px}
.h4b{margin:12px 0;padding:10px;border:2px solid #1E4E9C;border-radius:6px;background:#eef3fb}
.st{font-size:14px;color:#555}
@media (max-width:900px){.pgw{grid-template-columns:1fr}.imgw{position:static;max-height:none}header{position:static}}
</style>
</head>
<body>
<header>
<h1>第1期の施策検証結果報告書の表の確認</h1>
<div class="bar"><span class="prog" id="prog"></span>
<label>表示 <select id="flt"><option value="all">全部の行</option><option value="need">確認が要る行</option><option value="h4">抜き取りのシートの行</option><option value="todo">まだ選んでいない行</option></select></label>
<label>確認した人 <input id="rev" size="10"></label>
<button type="button" id="exp">結果を書き出す</button>
<label><button type="button" id="impb">結果を読み込む</button><input type="file" id="imp" accept=".json,application/json" hidden></label>
</div>
</header>
<main>
<div class="intro">
<p>表の字が、もとの報告書の画像と同じかを、行ごとに見て選びます。「一致」「違う」（正しい字を入れる）「読めない」のどれかを選んでください。</p>
<p>行は {{N}} です。確認が要る行が {{NEED}}、抜き取りの {{SHEETS}} 枚のシートの行が {{H4}} です（両方に当たる行が {{BOTH}}）。ページは {{PAGES}} です。</p>
<p>抜き取りのシートは、シートの行の並びの下に「このシートの行は、全部、画像と一致」のボタンがあります。画像を最後まで見てから押してください。違う行だけ、行ごとに直せます。確認が要る行は、このボタンでは付きません。行ごとに選んでください。</p>
<p class="st">選んだ結果は、このブラウザに保存されます（閉じても続きから始められます）。保存できないときや、ほかの端末で続けるときは、「結果を書き出す」と「結果を読み込む」を使ってください。画像は、指で広げるか、「画像だけを開く」で拡大できます。作成：{{MADE}}</p>
</div>
<div id="list"></div>
</main>
<script>
var D={{DATA}};
var SK="senryaku1-kakunin-v1";
var S={reviewer:"",rows:{}};
var canSave=true;
try{var x=localStorage.getItem(SK);if(x)S=JSON.parse(x);}catch(e){canSave=false;}
function save(){if(!canSave)return;try{localStorage.setItem(SK,JSON.stringify(S));}catch(e){canSave=false;}}
function esc(s){return String(s==null?"":s).replace(/[&<>"]/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c];});}
function today(){var d=new Date();return d.getFullYear()+"-"+("0"+(d.getMonth()+1)).slice(-2)+"-"+("0"+d.getDate()).slice(-2);}
var ALL=[];D.pages.forEach(function(p){p.rows.forEach(function(r){ALL.push(r);});});
var KJ={itchi:"一致",chigau:"違う",yomenai:"読めない"};
function prog(){var n=ALL.length,d=0,nd=0,dn=0,hd=0,hn=0;ALL.forEach(function(r){var s=S.rows[r.key];if(s)d++;if(r.need){nd++;if(s)dn++;}else{hn++;if(s)hd++;}});
  document.getElementById("prog").textContent="済んだ行 "+d+"／"+n+"（確認が要る行 "+dn+"／"+nd+"、抜き取りだけの行 "+hd+"／"+hn+"）"+(canSave?"":"　このブラウザには保存できません。書き出してください");}
function rowHtml(r){var s=S.rows[r.key]||{};
  var h='<div class="row'+(s.kekka?' done':'')+'" id="r-'+r.key+'" data-key="'+r.key+'"><h3>'+esc(r.head)+'</h3>';
  h+=(r.need?'<span class="tag need">確認が要る行</span>':'')+(r.h4?'<span class="tag">抜き取りのシート</span>':'')+'<span class="tag">'+esc(r.t)+'</span>'+(r.shisaka?'':'');
  if(r.shisaku)h+='<p class="st">'+esc(r.shisaku)+'</p>';
  h+='<dl class="cv">'+r.cols.map(function(c){return '<dt>'+esc(c[1])+'</dt><dd>'+(c[2]===""?'<span class="st">（空）</span>':esc(c[2]))+'</dd>';}).join("")+'</dl>';
  r.ron.forEach(function(x){h+='<p class="ron">読みの違い：'+x+'</p>';});
  r.why.forEach(function(x){h+='<p class="why">'+esc(x)+'</p>';});
  h+='<div class="ch" role="group" aria-label="この行の結果">'+["itchi","chigau","yomenai"].map(function(k){return '<button type="button" class="kb'+(s.kekka===k?' on':'')+'" data-k="'+k+'" aria-pressed="'+(s.kekka===k)+'">'+KJ[k]+'</button>';}).join("")+(s.kekka?'<button type="button" class="kx">選び直す</button>':'')+'</div>';
  if(s.kekka==="chigau"){h+='<div class="fix"><p class="st">正しい字を入れてください（直す欄だけ）。</p>'+r.cols.map(function(c){var v=(s.ji&&c[0] in s.ji)?s.ji[c[0]]:c[2];
    return '<label>'+esc(c[1])+'<textarea data-c="'+c[0]+'">'+esc(v)+'</textarea></label>';}).join("")+'</div>';}
  if(s.kekka)h+='<label class="st">メモ<textarea class="memo">'+esc(s.memo||"")+'</textarea></label>';
  return h+'</div>';}
function visible(r){var f=document.getElementById("flt").value;
  if(f==="need")return r.need;if(f==="h4")return !!r.h4;if(f==="todo")return !S.rows[r.key];return true;}
function render(){var h="",seen={};
  D.pages.forEach(function(p,pi){var rs=p.rows.filter(visible);if(!rs.length)return;
    h+='<section class="pg" id="pg-'+pi+'"><h2>'+esc(p.rep)+'の報告書　PDF の '+p.page+' ページ</h2><p class="st">'+esc(p.title)+'（'+esc(p.doc)+'）。<a href="'+esc(p.url)+'#page='+p.page+'" target="_blank" rel="noopener">もとの PDF のこのページ</a></p>';
    h+='<div class="pgw"><div><div class="imgc"><button type="button" class="rl" data-p="'+pi+'">左に回す</button><button type="button" class="rr" data-p="'+pi+'">右に回す</button><a href="'+esc(p.img)+'" target="_blank" rel="noopener">画像だけを開く</a></div><div class="imgw" id="iw-'+pi+'"><img src="'+esc(p.img)+'" alt="'+esc(p.rep)+'の報告書 PDF の '+p.page+' ページ" loading="lazy" data-r="0" width="'+p.w+'" height="'+p.h+'"></div></div><div>';
    rs.forEach(function(r){h+=rowHtml(r);});
    /* 抜き取りのシートの、まとめて一致：そのシートの最後のページの行の下 */
    var sheets={};p.rows.forEach(function(r){if(r.h4)sheets[r.h4]=r.h4name;});
    Object.keys(sheets).forEach(function(sh){var later=D.pages.slice(pi+1).some(function(q){return q.rows.some(function(r){return r.h4===sh;});});if(later)return;
      var its=ALL.filter(function(r){return r.h4===sh&&!r.need;});
      h+='<div class="h4b"><button type="button" class="h4all" data-s="'+esc(sh)+'">このシートの行は、全部、画像と一致</button><p class="st">'+esc(sheets[sh])+'の、抜き取りの行 '+its.length+' に「一致」を付けます（確認が要る行と、もう選んだ行には付けません）。</p></div>';});
    h+='</div></div></section>';});
  document.getElementById("list").innerHTML=h||'<p>表示する行はありません。</p>';prog();}
function setK(key,k){if(k===null){delete S.rows[key];}else{var o=S.rows[key]||{};o.kekka=k;o.date=today();if(k!=="chigau")delete o.ji;S.rows[key]=o;}save();}
function reRow(key){var r=ALL.filter(function(x){return x.key===key;})[0],el=document.getElementById("r-"+key);if(el)el.outerHTML=rowHtml(r);prog();}
document.getElementById("list").addEventListener("click",function(e){
  var b=e.target.closest("button");if(!b)return;var row=b.closest(".row");
  if(b.classList.contains("kb")){setK(row.getAttribute("data-key"),b.getAttribute("data-k"));reRow(row.getAttribute("data-key"));var nb=document.querySelector('#r-'+row.getAttribute("data-key")+' .kb[data-k="'+b.getAttribute("data-k")+'"]');if(nb)nb.focus();return;}
  if(b.classList.contains("kx")){setK(row.getAttribute("data-key"),null);reRow(row.getAttribute("data-key"));return;}
  if(b.classList.contains("h4all")){var sh=b.getAttribute("data-s"),n=0;ALL.forEach(function(r){if(r.h4===sh&&!r.need&&!S.rows[r.key]){S.rows[r.key]={kekka:"itchi",date:today()};n++;}});save();render();return;}
  if(b.classList.contains("rl")||b.classList.contains("rr")){var w=document.getElementById("iw-"+b.getAttribute("data-p")),im=w.querySelector("img"),r=(+im.getAttribute("data-r")+(b.classList.contains("rr")?90:270))%360;im.setAttribute("data-r",r);rot(w,im);return;}});
function rot(w,im){var r=+im.getAttribute("data-r"),W=w.clientWidth;
  if(r%180===0){im.style.transform=r?"rotate(180deg)":"";im.style.width="100%";im.style.transformOrigin="";w.style.height="";return;}
  var nw=im.naturalWidth||+im.getAttribute("width"),nh=im.naturalHeight||+im.getAttribute("height"),iw=W*nw/nh;
  im.style.width=iw+"px";im.style.maxWidth="none";im.style.transformOrigin="top left";
  im.style.transform=r===90?"rotate(90deg) translateY(-100%)":"rotate(270deg) translateX(-100%)";w.style.height=Math.min(iw,window.innerHeight)+"px";}
document.getElementById("list").addEventListener("input",function(e){var row=e.target.closest(".row");if(!row)return;var o=S.rows[row.getAttribute("data-key")];if(!o)return;
  if(e.target.classList.contains("memo"))o.memo=e.target.value;else if(e.target.hasAttribute("data-c")){o.ji=o.ji||{};o.ji[e.target.getAttribute("data-c")]=e.target.value;}save();});
document.getElementById("flt").addEventListener("change",render);
var rev=document.getElementById("rev");rev.value=S.reviewer||"";rev.addEventListener("input",function(){S.reviewer=rev.value;save();});
document.getElementById("exp").addEventListener("click",function(){
  if(!S.reviewer){alert("確認した人の名前を入れてください。");rev.focus();return;}
  var rows=[],bad=[];ALL.forEach(function(r){var s=S.rows[r.key];if(!s)return;var o={key:r.key,kekka:s.kekka,date:s.date};
    if(s.kekka==="chigau"){var ji={};r.cols.forEach(function(c){if(s.ji&&c[0] in s.ji&&s.ji[c[0]]!==c[2])ji[c[0]]=s.ji[c[0]];});if(!Object.keys(ji).length)bad.push(r.head);o.ji=ji;}
    if(s.memo)o.memo=s.memo;rows.push(o);});
  if(bad.length&&!confirm("「違う」で正しい字が入っていない行が "+bad.length+" あります。このまま書き出しますか（取り込みでは止まります）。"))return;
  var blob=new Blob([JSON.stringify({kind:"senryaku1-kakunin",reviewer:S.reviewer,made:D.meta.made,rows:rows},null,1)],{type:"application/json"});
  var a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download="senryaku1-kakunin-"+today()+".json";document.body.appendChild(a);a.click();a.remove();});
document.getElementById("impb").addEventListener("click",function(){document.getElementById("imp").click();});
document.getElementById("imp").addEventListener("change",function(e){var f=e.target.files[0];if(!f)return;var rd=new FileReader();rd.onload=function(){try{var j=JSON.parse(rd.result);
  if(j.kind!=="senryaku1-kakunin")throw new Error("形が違います");var keys={};ALL.forEach(function(r){keys[r.key]=1;});var n=0,skip=0;
  j.rows.forEach(function(x){if(!keys[x.key]){skip++;return;}S.rows[x.key]={kekka:x.kekka,date:x.date,ji:x.ji,memo:x.memo};n++;});if(j.reviewer)S.reviewer=j.reviewer;rev.value=S.reviewer;save();render();
  alert("読み込みました："+n+" 行"+(skip?"（このページに無い行 "+skip+" は読み込んでいません）":""));}catch(err){alert("読み込めませんでした："+err.message);}};rd.readAsText(f);});
window.addEventListener("load",function(){Array.prototype.forEach.call(document.querySelectorAll(".imgw img"),function(im){if(+im.getAttribute("data-r"))rot(im.parentNode,im);});});
render();
</script>
</body>
</html>
'''


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd")
    p1 = sp.add_parser("page")
    p1.add_argument("--pdf", required=True)
    p1.add_argument("--out", default=OUT)
    p2 = sp.add_parser("torikumi")
    p2.add_argument("json")
    p2.add_argument("--date")
    sp.add_parser("hani")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "page":
            return build_page(a.pdf, a.out)
        if a.cmd == "torikumi":
            return torikumi(a.json, date=a.date)
        if a.cmd == "hani":
            return hani()
    except Stop as e:
        print(f"止めた：{e}", file=sys.stderr)
        return 2
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
