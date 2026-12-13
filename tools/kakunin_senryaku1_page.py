"""総合戦略（第1期）施策検証結果報告書の表の、人の確認のページ（DOCS_SCHEMA.md 13.18 の「人の確認」）。
tools/kakunin_senryaku1.py の gazo・page から呼ぶ。

確認の単位は、読みが分かれた所（kakunin_senryaku1_basho.py の「所」）。所ごとに、ページの画像から、その字のある行を切り出して出す。
  - 位置は、ページの画像（300dpi。横向きのページは回したもの）を NDLOCR-Lite で読んだ行の箱と字で決める
  - 並び：(1) 決めていない所（読めない、全角か半角か見分けられない、どちらの読みとも違う字にした、2人の読みが違って書いていない）、
          (2) 決めた所のうち、OCR の下書きの行に、決めた字が前後の字と並んで無い所（ほかの所の値と違う所、項目の全部を見る所を含む）、
          (3) 決めた所のうち、OCR の下書きの行に、決めた字が前後の字と並んである所
  - 抜き取りの18枚のシートは別のタブで、ページの画像と表の字を左右に並べる
"""
import collections
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile

import htd
import kakunin_senryaku1 as KK
import kakunin_senryaku1_basho as B
import kozo_senryaku1 as K
import kozo_senryaku1_yomi as Y
from kozo import Stop

ROOT = htd.ROOT
GAZO_DPI = 300
GAZO_LONG_BIG = 4200     # PDF のページの長い辺が 1,000pt を超えるページの、画像の長い辺
MAX_BYTES = 60 * 1000 * 1000
BLOCK = {2: 10, 3: 20}
HIRO_SCORE = 0.7         # 位置を決めたときの字の一致の割合がこれより小さい所は、広い範囲の画像も出す


def hiro_box(size, box):
    """広い範囲：当たった行のまわりの、上下に字の高さの8倍、左右に16倍"""
    x0, y0, x1, y1 = box
    lh = max(20, min(60, y1 - y0))
    return (max(0, x0 - 16 * lh), max(0, y0 - 8 * lh), min(size[0], x1 + 16 * lh), min(size[1], y1 + 8 * lh))   # まとめて確定のボタン1つあたりの所の数

KETTEI_J = {
    "yomenai": "画像で読めなかった所です。",
    "miwakerarenai": "全角か半角かを、画像で見分けられなかった所です。表には、同じ報告書のほかの所で多いほうの字を入れています。",
    "dochira-demo-nai": "どちらの読みとも違う字を、画像を見て入れた所です。",
    "kakenai": "2つの読みが分かれ、字を決めていない所です（表は空です）。",
    "genten": "2つの読みと PDF の中の文字が違い、PDF の中の文字を採った所です（もとの資料の誤字かもしれません）。",
    "zentai": "読みの分かれた所が、この項目のどこか決められませんでした。項目の字の全部を画像と見比べてください。",
}
FILE_J = {
    "c1": "2つの読みが分かれた所を、画像を見て決めました。",
    "c2": "2つの読みが分かれた所を、画像を見て決めました。",
    "c3": "2人の読みと OCR の下書きが違う所を、画像で確かめました。",
    "c4": "2つの読みが分かれた所を、画像を見て決めました。",
    "c5": "前の読みと、字を直さずに写した読み直しが違う所を、画像で確かめました。",
    "c6": "2つの読みが分かれて字の無かった項目を、読み直しと画像で決めました。",
}
SHOGO_J = {"k": "ほかの年度の報告書の、同じ指標・同じ年度の値と違います。",
           "kr": "ほかの年度の報告書の、同じ指標・同じ年度の達成率と違います。",
           "kt": "ほかの年度の報告書の、同じ指標・同じ年度の単位と違います。"}


def gazo_name(doc, page):
    return f"{doc}-p{int(page):03d}"


def point_page(p, rows):
    t, rid = p["targets"][0][:2]
    r = rows[(t, rid)]
    return r["doc"], int(r["page"])


def pages_needed(root=ROOT):
    T = K.load_all(root)
    pts, _ = B.build_points(root, T)
    rows = B.row_index(T)
    return sorted({point_page(p, rows) for p in pts})


def tate_page(doc, page):
    return any(doc == d and a <= page <= b for rep, (d, (a, b), _) in Y.ICHIRAN_SPANS.items() if rep in ("H28", "R1"))


def sha_check(pdf_dir, docs, root):
    with open(os.path.join(root, "data", "sources.tsv"), encoding="utf-8", newline="") as fh:
        src = {s["id"]: s for s in csv.DictReader(fh, delimiter="\t")}
    for doc in sorted(docs):
        pdf = os.path.join(pdf_dir, doc + ".pdf")
        if not os.path.exists(pdf):
            raise Stop(f"原典の PDF が無い：{pdf}")
        if hashlib.sha256(open(pdf, "rb").read()).hexdigest() != src[doc]["sha256"]:
            raise Stop(f"原典の PDF の sha256 が資料の台帳と違う：{doc}")
    return src


def gazo(pdf_dir, out_dir, root=ROOT, out=print):
    """所のあるページを、300dpi のグレーの PNG にする（横向きに描かれたページは右に90度回す。KK.render と同じ決まり）"""
    from PIL import Image
    need = pages_needed(root)
    sha_check(pdf_dir, {d for d, _ in need}, root)
    os.makedirs(out_dir, exist_ok=True)
    n = 0
    for doc, page in need:
        path = os.path.join(out_dir, gazo_name(doc, page) + ".png")
        if os.path.exists(path):
            continue
        pdf = os.path.join(pdf_dir, doc + ".pdf")
        info = subprocess.run(["pdfinfo", "-f", str(page), "-l", str(page), pdf], capture_output=True, text=True).stdout
        m = re.search(r"Page\s+\d+ size:\s+([\d.]+) x ([\d.]+)", info)
        longpt = max(float(m.group(1)), float(m.group(2)))
        dpi = GAZO_DPI if longpt <= 1000 else GAZO_LONG_BIG / (longpt / 72)
        with tempfile.TemporaryDirectory() as td:
            subprocess.run(["pdftoppm", "-f", str(page), "-l", str(page), "-r", f"{dpi:.2f}", "-gray", "-png", pdf,
                            os.path.join(td, "x")], check=True)
            f = [x for x in os.listdir(td) if x.endswith(".png")][0]
            im = Image.open(os.path.join(td, f))
            im.load()
        if im.size[1] > im.size[0] and not tate_page(doc, page):
            im = im.rotate(-90, expand=True)
        im.save(path)
        n += 1
    out(f"ページの画像：{out_dir}（所のあるページ {len(need)}、今回作ったもの {n}）。次に NDLOCR-Lite で読む："
        f"cd <ndlocr-lite>/src && python3 ocr.py --sourcedir {out_dir} --output <OCR のフォルダ>")
    return 0


# ---- 画面の字 ----

def sheet_info(T):
    sheet_page = {(r["doc"], r["page"]): r["sheet_page"] for r in T["senryaku1-sheet"]}
    sheet_of = {(r["doc"], r["sheet_page"]): r for r in T["senryaku1-sheet"] if r["page"] == r["sheet_page"]}
    return sheet_page, sheet_of


def shisaku_of(t, r, sheet_page, sheet_of):
    if t == "senryaku1-ichiran-comment":
        return f"一覧表の施策 {r['kihon_no']}-{r['no']}"
    sr = sheet_of.get((r["doc"], sheet_page.get((r["doc"], r["page"]), r["page"])))
    return f"施策 {sr['kihon_no']}-{sr['no']} {sr['name']}" if sr else ""


def place_of(t, r, col):
    if t == "senryaku1-bun":
        return f"{KK.RAN_J.get(r['ran'], r['ran'])} の {r['n']} つめの項目"
    if t == "senryaku1-ichiran-comment":
        return f"一覧表のコメントの {r['n']} つめの項目"
    if t == "senryaku1-kpi":
        name = f"「{r['shihyo']}」" if r["shihyo"] else ""
        return f"成果指標 {r['shihyo_n']}{name} の {r['nendo']} の行の{KK.COL_J.get(col, col)}"
    if t == "senryaku1-tantou":
        return f"担当部署の欄の {r['n']} つめ"
    if t == "senryaku1-minaoshi":
        return f"KPI の見直しの表の{KK.COL_J.get(col, col)}"
    return f"シートの{KK.COL_J.get(col, col)}"


def kpi_line(r):
    xs = []
    for c, j in (("mokuhyo", "目標"), ("jisseki", "実績"), ("tasseiritsu", "達成率")):
        v = r.get(c) or r.get(c + "_ji") or ""
        xs.append(f"{j} {v or '（空）'}")
    return f"{r['nendo']}：" + "　".join(xs) + (f"　単位 {r['tani']}" if r.get("tani") else "")


def riyu_of(p):
    x = (p.get("riyu") or "").strip()
    if not x:
        return ""
    x = KK.clean(x)
    for a, b in (("200ppi", "200dpi"),):
        x = x.replace(a, b)
    if KK.BAD_WORDS.search(x) or re.search(r"\b[abcdef]\b|読み手|[a-z]{3,}", x):
        return ""
    return x


def why_of(p):
    k = p["kettei"]
    if p["kind"] == "shogo":
        return SHOGO_J.get(p["shogo"], "ほかの所の値と違います。") + "報告書ごとの字：" + p["shogo_ji"] + \
            "。どちらが正しいかではなく、この字が画像と同じかを見てください。"
    if p["kind"] == "geta":
        return "読めない字「〓」があります。"
    if k in KETTEI_J:
        return KETTEI_J[k]
    f = p["src"][-1].split(":")[0] if p["src"] else ""
    return FILE_J.get(f, "読みが分かれた所を、画像を見て決めました。")


# ---- 所の画像と組 ----

def build_points_view(root, gazo_dir, ocr_dir, out_dir, T, ledger, out=print):
    from PIL import Image
    pts, info = B.build_points(root, T, ledger)
    rows = B.row_index(T)
    led = {(a["table"], a["row"]): a for a in ledger}
    sheet_page, sheet_of = sheet_info(T)
    os.makedirs(os.path.join(out_dir, "img", "k"), exist_ok=True)
    need_pages = sorted({point_page(p, rows) for p in pts})
    miss = [gazo_name(d, pg) for d, pg in need_pages
            if not os.path.exists(os.path.join(gazo_dir, gazo_name(d, pg) + ".png")) or
            not os.path.exists(os.path.join(ocr_dir, gazo_name(d, pg) + ".json"))]
    if miss:
        raise Stop(f"ページの画像か OCR の結果が無いページが {len(miss)}：{miss[:10]}（gazo を動かし、NDLOCR-Lite で読む）")
    cache = {}
    view, stat, total = [], collections.Counter(), 0
    zenhan = [p for p in pts if p.get("zenhan")]
    for p in zenhan:
        stat[("全角か半角かだけの違いで出さない所", "決めていない所" if p["kettei"] in B.MIKETTEI else "決めた所")] += 1
    pts = [p for p in pts if not p.get("zenhan")]
    for p in pts:
        t, rid, col, s, e = p["targets"][0]
        r = rows[(t, rid)]
        val = r[col]
        doc, page = point_page(p, rows)
        name = gazo_name(doc, page)
        if name not in cache:
            cache.clear()
            cache[name] = (Image.open(os.path.join(gazo_dir, name + ".png")), B.load_ocr(os.path.join(ocr_dir, name + ".json")))
        img, lines = cache[name]
        before, after = val[max(0, s - 12):s], val[e:e + 12]
        kpi_cell = t == "senryaku1-kpi" and col != "shihyo"
        if t == "senryaku1-kpi" and col == "shihyo" and p["cur"] == "":
            # 指標名が空の所：KPI の表の題「重要業績評価指標」の行のすぐ下（指標名と基準値の行）を出す
            loc = None
            ti = [L for L in lines if "重要業績評価指標" in L[0]]
            if len(ti) == 1:
                L = ti[0]
                h = max(20, L[4] - L[2])
                loc = dict(box=(max(0, L[1] - 500), L[2], L[3] + 600, L[4] + 4 * h), mark=None, score=0.5, lines=[L[0], "", "", ""])
        elif kpi_cell:
            loc = None
            for t2, rid2, col2, *_ in kpi_order(p, rows):
                loc = B.locate_kpi(lines, rows[(t2, rid2)], col2)
                if loc:
                    break
        elif len(p["cur"]) > 30 or (p["cur"] == "" and p["kind"] == "kakenai"):
            x = p["cur"] or (p["cands"][0][1] if p["cands"] else "")
            # 短い字（指標名など）は、同じ字を含む文の行に当たらないよう、字の数の近い行（表の欄）だけで探す
            lx = [L for L in lines if len(B.nk(L[0])) <= len(B.nk(x)) + 8] if len(x) < 20 else lines
            l1 = B.locate_text_fast(lx, "", x[:16], "")
            l2 = B.locate_text_fast(lines, "", x[-16:], "") if len(x) > 32 else None
            loc = l1
            if l1 and l2 and l2["box"][1] >= l1["box"][1] and l2["box"][1] - l1["box"][3] < 12 * (l1["box"][3] - l1["box"][1]):
                b1, b2 = l1["box"], l2["box"]
                loc = dict(box=(min(b1[0], b2[0]), b1[1], max(b1[2], b2[2]), b2[3]), mark=None, score=min(l1["score"], l2["score"]),
                           lines=l1["lines"] + l2["lines"])
            if loc:
                loc["mark"] = None
        else:
            loc = B.locate_text_fast(lines, before, p["cur"], after)
        if loc is None:
            # NDLOCR-Lite が字を読んでいない所（小さい字、表の中の字）：tesseract（jpn、--psm 11）の行の箱で、位置だけを探す
            tl = tess_lines(gazo_dir, ocr_dir, name)
            if tl:
                if kpi_cell:
                    for t2, rid2, col2, *_ in kpi_order(p, rows):
                        loc = B.locate_kpi(tl, rows[(t2, rid2)], col2)
                        if loc:
                            break
                else:
                    x = p["cur"] if len(p["cur"]) <= 30 and p["cur"] else (p["cur"] or (p["cands"][0][1] if p["cands"] else ""))
                    loc = B.locate_text_fast(tl, before, p["cur"], after) if len(p["cur"]) <= 30 and not (p["cur"] == "" and p["kind"] == "kakenai") \
                        else B.locate_text_fast(tl, "", x[:16], "")
                    if loc and (len(p["cur"]) > 30 or p["kind"] == "kakenai"):
                        loc["mark"] = None
                if loc:
                    loc["tess"] = True
                    stat["tesseract で位置を決めた所"] += 1
        # 決めた所の (2)・(3)
        if p["kettei"] in B.MIKETTEI or p["kind"] in ("kakenai", "geta"):
            g = 1
        elif p["kind"] in ("shogo", "zentai") or p.get("zentai"):
            g = 2
        elif kpi_cell:
            band = B.ocr_lines_in(lines, loc["box"]) if loc else []
            g = 3 if p["cur"] and any(re.sub(r"\s", "", p["cur"]) in re.sub(r"\s", "", x[0]) for x in band) else 2
        else:
            g = 3 if B.ocr_same(lines, before, p["cur"], after) else 2
        wide = g == 1
        img_rel = hiro_rel = None
        geta = "〓" in before + p["cur"] + after
        if loc and not kpi_cell and (loc["score"] < HIRO_SCORE or loc.get("tess") or geta):
            loc["mark"] = None      # 位置が確かでない所には、字の位置の枠を引かない
        if loc:
            img_rel = f"img/k/{p['id']}.jpg"
            B.save_crop(img, loc, os.path.join(out_dir, img_rel), wide=wide)
            total += os.path.getsize(os.path.join(out_dir, img_rel))
            if (loc["score"] < HIRO_SCORE or loc.get("tess") or geta) and not (kpi_cell and loc["score"] >= HIRO_SCORE):
                # 位置が確かでない所：まわりの広い範囲も出す
                hiro_rel = f"img/k/{p['id']}-w.jpg"
                B.save_crop(img, dict(loc, box=hiro_box(img.size, loc["box"]), hiro=True), os.path.join(out_dir, hiro_rel), quality=50)
                total += os.path.getsize(os.path.join(out_dir, hiro_rel))
                stat["広い範囲も出した所"] += 1
        stat[(g, bool(loc))] += 1
        keys = []
        for t2, rid2, col2, s2, e2 in p["targets"]:
            keys.append([led[(t2, rid2)]["key"], col2, s2, e2])
        cands, seen = [], set()
        for lab, x in p["cands"]:
            if x is None or (lab, x) in seen:
                continue
            seen.add((lab, x))
            cands.append([lab, x])
        view.append(dict(id=p["id"], g=g, doc=doc, page=page, rep=KK.NENDO_J[K.REPORT_OF[doc]],
                         shisaku=shisaku_of(t, r, sheet_page, sheet_of), place=place_of(t, r, col) + (f"（ほか {len(p['targets']) - 1} 行）" if len(p["targets"]) > 1 else ""),
                         before=("…" if s > 12 else "") + before, cur=p["cur"], after=after + ("…" if len(val) > e + 12 else ""),
                         kpi=(kpi_line(r) if t == "senryaku1-kpi" else ""), cands=cands, why=why_of(p), riyu=riyu_of(p),
                         img=img_rel, hiro=hiro_rel, keys=keys, kind=p["kind"], kettei=p["kettei"]))
    # 安定した id（ブラウザに保存した結果を、作り直したページでも使えるように）
    for v, p in zip(view, pts):
        h = hashlib.sha1(json.dumps([p["src"], p["kind"], [list(x) for x in p["targets"]]], ensure_ascii=False).encode()).hexdigest()[:12]
        v["id"] = "b" + h
        for k, suf in (("img", ""), ("hiro", "-w")):
            if v.get(k):
                new = f"img/k/{v['id']}{suf}.jpg"
                os.replace(os.path.join(out_dir, v[k]), os.path.join(out_dir, new))
                v[k] = new
    return view, pts, info, stat, total


def kpi_order(p, rows):
    """KPI の所の行を探す順：年度の行を先に、基準値と目標値の行をあとに（基準値の欄は単位の字を略していることがあるため）"""
    rank = {"nendo": 0, "mokuhyochi": 1, "kijun": 2}
    return sorted(p["targets"], key=lambda x: rank.get(rows[(x[0], x[1])].get("shu"), 3))


def tess_lines(gazo_dir, ocr_dir, name):
    """tesseract の結果（<OCR のフォルダ>/tess/<名前>.tsv）。無ければ作る。tesseract が無ければ None"""
    d = os.path.join(ocr_dir, "tess")
    path = os.path.join(d, name + ".tsv")
    if not os.path.exists(path):
        exe = shutil.which("tesseract") or ("/usr/local/bin/tesseract" if os.path.exists("/usr/local/bin/tesseract") else None)
        if not exe:
            return None
        os.makedirs(d, exist_ok=True)
        r = subprocess.run([exe, os.path.join(gazo_dir, name + ".png"), os.path.join(d, name), "-l", "jpn", "--psm", "11", "tsv"],
                           capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(path):
            raise Stop(f"tesseract が止まった：{name}：{r.stderr[-300:]}")
    return B.load_tess(path)


def page_images(pdf_dir, out_dir, pages, out=print):
    """抜き取りのシートと、位置を決められなかった所の、ページ全体の画像（KK.render。長い辺 2,100px か 3,000px）"""
    os.makedirs(os.path.join(out_dir, "img", "p"), exist_ok=True)
    sha, res, total = {}, {}, 0
    for doc, page in sorted(pages):
        fn = f"img/p/{gazo_name(doc, page)}.jpg"
        size, rot = KK.render(pdf_dir, doc, page, os.path.join(out_dir, fn), sha)
        total += os.path.getsize(os.path.join(out_dir, fn))
        res[(doc, page)] = dict(img=fn, w=size[0], h=size[1])
    return res, total


def h4_view(items, T, ledger):
    """抜き取りの18枚のシート。シートごとに、ページと行"""
    sheets = collections.OrderedDict()
    for it in items:
        if not it["h4"]:
            continue
        a, r = it["a"], it["r"]
        sk = it["sheet"]
        sr = it["sheet_row"]
        if sk not in sheets:
            sheets[sk] = dict(id="h" + hashlib.sha1("|".join(sk).encode()).hexdigest()[:10],
                              name=(f"施策 {sr['kihon_no']}-{sr['no']} {sr['name']}" if sr else f"{sk[0]} p.{sk[1]}"),
                              rep=KK.NENDO_J[K.REPORT_OF[sk[0]]], doc=sk[0], why=it["h4"], pages=[], rows=[])
        sh = sheets[sk]
        pg = int(r["page"])
        if pg not in sh["pages"]:
            sh["pages"].append(pg)
        cols = KK.cols_of(a["table"], a)
        sh["rows"].append(dict(key=a["key"], t=a["table"], page=pg, head=KK.head_of(a["table"], r), need=it["need"],
                               ran=r.get("ran", ""), cols=[[c, KK.COL_J.get(c, c), r.get(c, "")] for c in cols]))
    for sh in sheets.values():
        sh["pages"].sort()
    return list(sheets.values())


def build_page(pdf_dir, gazo_dir, ocr_dir, out_dir, root=ROOT, out=print):
    items, h4, T = KK.scope(root)
    ledger = K.load_ledger(root)
    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(os.path.join(out_dir, "img"))
    view, pts, info, stat, total = build_points_view(root, gazo_dir, ocr_dir, out_dir, T, ledger, out)
    rows = B.row_index(T)
    led = {a["key"]: a for a in ledger}
    # 行：確認が要る行、抜き取りのシートの行、所のある行
    need_keys = {it["a"]["key"] for it in items if it["need"]}
    h4_keys = {it["a"]["key"] for it in items if it["h4"] and not it["need"]}
    pt_keys = {k for v in view for k, *_ in v["keys"]}
    sheets = h4_view(items, T, ledger)
    R = {}
    for k in sorted(need_keys | h4_keys | pt_keys):
        a = led[k]
        r = rows[(a["table"], a["row"])]
        cols = [c for c in a["cols"].split(",") if c not in KK.SKIP_COLS]
        R[k] = dict(v={c: r.get(c, "") for c in cols}, need=k in need_keys, h4=k in h4_keys, head=KK.head_of(a["table"], r),
                    doc=r["doc"], page=int(r["page"]))
    # ページ全体の画像：抜き取りのシートのページと、位置を決められなかった所のページ
    pages = {(sh["doc"], pg) for sh in sheets for pg in sh["pages"]} | {(v["doc"], v["page"]) for v in view if not v["img"]}
    sha_check(pdf_dir, {d for d, _ in pages}, root)
    pimg, ptotal = page_images(pdf_dir, out_dir, pages)
    for v in view:
        v["pimg"] = pimg.get((v["doc"], v["page"]), {}).get("img")
    for sh in sheets:
        sh["imgs"] = [dict(page=pg, **pimg[(sh["doc"], pg)]) for pg in sh["pages"]]
    total += ptotal
    if total > MAX_BYTES:
        raise Stop(f"画像の合計が {total / 1e6:.1f}MB で、60MB を超える")
    n = collections.Counter(v["g"] for v in view)
    nofix = sum(1 for v in view if not v["img"])
    blocks = {g: (n[g] + BLOCK[g] - 1) // BLOCK[g] for g in (2, 3)}
    nz = sum(v for k, v in stat.items() if isinstance(k, tuple) and k[0] == "全角か半角かだけの違いで出さない所")
    meta = dict(made=K.TODAY, zenhan=nz, n=len(view), g1=n[1], g2=n[2], g3=n[3], nofix=nofix, sheets=len(sheets),
                need=len(need_keys), h4=len(h4_keys), blocks2=blocks[2], blocks3=blocks[3], b2=BLOCK[2], b3=BLOCK[3])
    data = dict(meta=meta, pts=view, rows=R, sheets=sheets)
    html = TEMPLATE.replace("{{DATA}}", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    for k, v in meta.items():
        html = html.replace("{{" + k.upper() + "}}", str(v))
    vis = re.sub(r"<script.*?</script>", "", html, flags=re.S) + " ".join(
        v["why"] + v["riyu"] + v["place"] + " ".join(c[0] for c in v["cands"]) for v in view)
    bad = sorted(set(m.group(0) for m in KK.BAD_WORDS.finditer(re.sub(r"<[^>]+>", "", vis))))
    if bad:
        raise Stop(f"画面の字に、作る側の言葉がある：{bad}")
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(html)
    with open(os.path.join(out_dir, "README.txt"), "w", encoding="utf-8") as fh:
        fh.write(README.format(mb=f"{total / 1e6:.1f}", **meta))
    out(f"確認のページ：{out_dir}/index.html（全角か半角かだけの違いで出さない所 {nz}。所 {len(view)}：決めていない所 {n[1]}、OCR の下書きと違う所 {n[2]}、OCR の下書きと同じ所 {n[3]}。"
        f"位置を決められなかった所 {nofix}。抜き取りのシート {len(sheets)}枚・行 {len(h4_keys)}。画像の合計 {total / 1e6:.1f}MB）")
    out(f"所の数の内訳：{dict(info['stat'])}")
    out(f"組と位置：{dict(stat)}")
    return 0


README = """第1期の施策検証結果報告書の表の、人の確認のページ（hino-town-docs の tools/kakunin_senryaku1.py page が作ったもの）

開き方：このフォルダの index.html をブラウザで開く（file://。インターネットにつながっていなくても動きます）。
        index.html と img/ のフォルダは、同じ場所に置いてください。
括弧や数字が全角か半角かだけ違う所 {zenhan} は、依頼者の決定（2026-12-13）により出していません。
所：{n}（決めていない所 {g1}、決めた字と OCR の下書きが違う所 {g2}、決めた字と OCR の下書きが同じ所 {g3}。
    位置を決められず、ページ全体の画像を出した所 {nofix}）。抜き取りのシート {sheets}枚（行 {h4}）。画像の合計 {mb}MB
結果：ブラウザに保存されます。終わったら「結果を書き出す」で JSON を保存し、hino-town-docs で
      python3 -B tools/kakunin_senryaku1.py torikumi <JSON のファイル>
      を動かして取り込みます（範囲の外の行があれば、何も変えずに止まります）。途中でも書き出せます。
"""

TEMPLATE = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "kakunin_senryaku1_page.html"), encoding="utf-8").read() \
    if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "kakunin_senryaku1_page.html")) else ""
