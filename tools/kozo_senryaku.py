"""施策検証シートの構造化（DOCS_SCHEMA.md §13.17・13.9・13.10）。標準ライブラリだけで動く。tools/kozo.py から呼ぶ。

  python3 -B tools/kozo.py senryaku-kian       AI 2人の読み（data/struct/yomi/senryaku/<資料の id>/）から、
                                              senryaku-sheet・senryaku-kpi・senryaku-bun を起票する
  python3 -B tools/kozo.py senryaku-check      表を原典の文字と読みで照合し、検収の台帳 data/struct/audit/senryaku.tsv を書く（段1・段2）
  python3 -B tools/kozo.py senryaku-selftest   段1 の道具に、誤りを入れた表を読ませて、誤りを見つけることを確かめる

起票は、2人の読みが同じ値だけを書く。違う値があれば一覧を出して止まる（終了コード 2）。
担当部署の2つめ以降と、報告書の年度の行の単位（tani）は、data/text_raw/ から読む。推定で埋めない。
senryaku-check は、段1 で合わない行を「要人確認:段1」として台帳に書く。selftest は誤りを見つけ損ねたら終了コード 1。
"""
import copy
import glob
import json
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import htd  # noqa: E402
import kozo  # noqa: E402
from kozo import Stop, join_note, row_key, write_table, struct_dir, AUDIT_COLS  # noqa: E402

ROOT = htd.ROOT
TODAY = kozo.TODAY

SHEET_COLS = ["doc", "page", "insatsu_page", "kihon_no", "kihon", "no", "name", "houkou", "tantou", "tasseido", "kekka",
              "note"]
KPI_COLS = ["doc", "page", "no", "shihyo_n", "shihyo", "nendo", "mokuhyo", "jisseki", "tasseiritsu", "tani", "note"]
BUN_COLS = ["doc", "page", "no", "ran", "n", "line", "note"]
SHEET_AUDIT = ["insatsu_page", "kihon_no", "kihon", "no", "name", "houkou", "tantou", "tasseido", "kekka"]
KPI_AUDIT = ["shihyo", "nendo", "mokuhyo", "jisseki", "tasseiritsu", "tani"]
BUN_AUDIT = ["line"]
for _name, _fn, _cols in (("senryaku-sheet", "senryaku-sheet.tsv", SHEET_COLS),
                          ("senryaku-kpi", "senryaku-kpi.tsv", KPI_COLS),
                          ("senryaku-bun", "senryaku-bun.tsv", BUN_COLS)):
    kozo.TABLES.setdefault(_name, (_fn, _cols))

TITLE = "日野町くらし安心ひとづくり総合戦略 施策検証シート"
# 欄の順（13.17 の ran の表）。読みの JSON の置き場所と、決まりの見出しの字
RAN = [("jokyo", "naibu", "取り組み状況"), ("kongo", "naibu", "今後の取り組み"),
       ("seika", "naibu", "●実施したことの成果や効果"), ("dekiteinai", "naibu", "●実施できていないこと"),
       ("konnan", "naibu", "●実施が困難なこと"), ("fumaete", "naibu", "●基本目標、基本的方向を踏まえて"),
       ("kadai", "naibu", "●今後の課題"), ("comment", "gaibu", "コメント")]
RAN_ORDER = [r[0] for r in RAN]
STD_HEADS = [h for _, _, h in RAN if h.startswith("●")]
SHEET_FIELDS = ["kihon_no", "kihon", "no", "name", "houkou", "tantou", "tasseido"]
UNIT_NG = {"目標", "実績", "達成率", "年度", "指標名"}

RE_KIHON = re.compile(r"^基本目標№\s*(\S+)\s+基本目標\s+(.+)$")
RE_TORI = re.compile(r"^取り組み№\s*(\S+)\s+具体的な取り組み\s+(.+)$")
RE_HOUKOU = re.compile(r"^取り組みの方向\s+(.+)$")
RE_TANTOU = re.compile(r"^担当部署\s+(.+)$")
RE_DEPT = re.compile(r"^[\u3041-\u30ff\u4e00-\u9fff]{1,11}[課館]$")   # かな・カタカナ・漢字だけで「課」「館」で終わる2〜12字
RE_KEKKA = re.compile(r"^[A-EＡ-Ｅ]$")
RE_NENDO = re.compile(r"令和[0-9０-９]+年度")
RE_KIJUN = re.compile(r"^([0-9０-９][0-9０-９,，.．]*)\s*(.*)$")
RE_PAGENO = re.compile(r"^[0-9]{1,3}$")


def flat(s):
    return re.sub(r"\s+", "", s)


def zen2han(s):
    return s.translate(str.maketrans("０１２３４５６７８９", "0123456789"))


def fiscal_year(doc):
    """資料の id の年度（令和の年）。hyoka-r7-… は 7。"""
    m = re.match(r"hyoka-r([0-9]+)-", doc)
    if not m:
        raise Stop(f"{doc}：資料の id から令和の年度を読めない")
    return int(m.group(1))


def is_report_year(nendo, doc):
    m = re.fullmatch(r"令和([0-9０-９]+)年度", nendo)
    return bool(m) and int(zen2han(m.group(1))) == fiscal_year(doc)


# ---- 原典の文字 ----

class Pages:
    """data/text_raw と data/text のページ（1始まり）。"""

    def __init__(self, root, doc):
        def load(sub):
            path = os.path.join(root, "data", sub, doc + ".txt")
            if not os.path.exists(path):
                raise Stop(f"{path} が無い")
            with open(path, encoding="utf-8") as f:
                return f.read().split("\f")
        self.raw = load("text_raw")
        self.text = load("text")

    def raw_lines(self, page):
        if not 1 <= page <= len(self.raw):
            return []
        return [x.strip() for x in self.raw[page - 1].split("\n")]

    def text_lines(self, page):
        if not 1 <= page <= len(self.text):
            return []
        return [x.strip() for x in self.text[page - 1].split("\n")]

    def flat2(self, page):
        """シートの2ページの text_raw（空白と改行を除いてつないだ字）。"""
        return flat("".join(self.raw[page - 1:page + 1]))

    def sheet_pages(self):
        out = []
        for k in range(1, len(self.raw) + 1):
            if TITLE in self.raw_lines(k):
                out.append(k)
        return out


def one(lines, rx):
    got = [rx.match(x) for x in lines]
    got = [m for m in got if m]
    return got[0] if len(got) == 1 else None


def reread_sheet(pg, page):
    """シートの欄を text_raw から読み直す（13.17 段1 (1)）。読めない値は None。"""
    left, right = pg.raw_lines(page), pg.raw_lines(page + 1)
    both = left + right
    out = {}
    m = one(both, RE_KIHON)
    out["kihon_no"], out["kihon"] = (m.group(1), m.group(2).strip()) if m else (None, None)
    m = one(both, RE_TORI)
    out["no"], out["name"] = (m.group(1), m.group(2).strip()) if m else (None, None)
    m = one(both, RE_HOUKOU)
    out["houkou"] = m.group(1).strip() if m else None
    out["tasseido"] = None
    k = [x for x in left if x.startswith("KPIの達成度")]
    if len(k) == 1:
        m = re.search(r"①\s+(\S+)$", k[0])
        if m:
            out["tasseido"] = m.group(1)
        else:
            c = [x for x in left if re.fullmatch(r"①\s+\S+", x)]
            if len(c) == 1:
                out["tasseido"] = c[0].split()[-1]
    m = one(right, RE_KEKKA)
    out["kekka"] = m.group(0) if m else None
    ne = [x for x in left if x]
    out["insatsu_page"] = ne[-1] if ne and RE_PAGENO.match(ne[-1]) else ""
    return out


def read_tantou(pg, page):
    """担当部署（13.17 の「担当部署の読み方」）。(名前の並び, 照らし合わせが合うか, 理由)。"""
    right = pg.raw_lines(page + 1)
    m = one(right, RE_TANTOU)
    if not m:
        return [], False, "text_raw に「担当部署」の行が1つだけ無い"
    names = [m.group(1).strip()]
    for x in right:
        toks = x.split()
        if toks and not x.startswith("担当部署") and all(RE_DEPT.match(t) for t in toks):
            for t in toks:
                if t not in names:
                    names.append(t)
    tl = pg.text_lines(page + 1)
    tset = [x for x in tl if RE_DEPT.match(x)]
    miss = [x for x in tset if x not in names]
    absent = [x for x in names if x not in tl]
    if miss or absent:
        why = []
        if miss:
            why.append("data/text にあって text_raw から読めなかった字：" + "・".join(miss))
        if absent:
            why.append("data/text に1つの行として無い字：" + "・".join(absent))
        return names, False, "、".join(why)
    return names, True, ""


def unit_tokens(pg, page):
    """左のページの、単位の字だけの行の字のかたまり（13.17 の「単位の読み方」）。"""
    out = set()
    for x in pg.raw_lines(page):
        toks = x.split()
        if len(toks) >= 2 and all(not re.search(r"[0-9０-９]", t) and t not in UNIT_NG for t in toks):
            out.update(toks)
    return out


def split_kijun(kijun):
    m = RE_KIJUN.match(kijun.strip())
    if not m:
        return None, None
    return m.group(1), m.group(2).strip()


def tani_of(kijun, units):
    """(tani, note)。"""
    num, unit = split_kijun(kijun)
    if not unit:
        return "", f"基準値の字「{kijun}」から単位を読めない"
    if unit in units:
        return unit, ""
    return "", f"基準値の字の単位「{unit}」が、単位の字の行に無い"


def year_labels(pg, page):
    """左のページの text_raw にある年度の字（重なりを除き、年の順）。"""
    got = []
    for x in pg.raw_lines(page):
        for y in RE_NENDO.findall(x):
            if y not in got:
                got.append(y)
    return sorted(got, key=lambda y: int(zen2han(y[2:-2])))


def heads(pg, page):
    return [x for x in pg.raw_lines(page) + pg.raw_lines(page + 1) if x.startswith("●")]


def head_note(hs):
    odd = [h for h in hs if h not in STD_HEADS]
    lack = [h for h in STD_HEADS if h not in hs]
    if not odd and not lack:
        return ""
    parts = []
    if odd:
        parts.append("欄の見出しが決まりと違う：" + "・".join(f"「{h}」" for h in odd))
    if lack:
        parts.append("決まりの見出しが無い：" + "・".join(f"「{h}」" for h in lack))
    return "。".join(parts)


def kijun_note(kijun, src):
    if not kijun or flat(kijun) in src:
        return ""
    num, unit = split_kijun(kijun)
    if num and unit and flat(num) in src and flat(unit) in src:
        return "基準値の数と単位は data/text_raw で離れている"
    return ""


# ---- 読み ----

def yomi_dir(root, doc=None):
    d = os.path.join(struct_dir(root), "yomi", "senryaku")
    return os.path.join(d, doc) if doc else d


def yomi_docs(root):
    d = yomi_dir(root)
    if not os.path.isdir(d):
        return []
    return sorted(x for x in os.listdir(d) if os.path.isdir(os.path.join(d, x)))


def load_yomi(root, doc):
    """{page: (a, b)}。読み手は a と b。"""
    d = yomi_dir(root, doc)
    out = {}
    for fa in sorted(glob.glob(os.path.join(d, "a-p*.json"))):
        page = int(re.search(r"a-p([0-9]+)\.json$", fa).group(1))
        fb = os.path.join(d, f"b-p{page:03d}.json")
        if not os.path.exists(fb):
            raise Stop(f"{doc}：{os.path.basename(fb)} が無い")
        with open(fa, encoding="utf-8") as f:
            a = json.load(f)
        with open(fb, encoding="utf-8") as f:
            b = json.load(f)
        for who, y in (("a", a), ("b", b)):
            if y.get("pages") != [page, page + 1]:
                raise Stop(f"{doc}：{who}-p{page:03d}.json の pages が [{page}, {page + 1}] でない")
        out[page] = (a, b)
    bs = {int(re.search(r"b-p([0-9]+)\.json$", f).group(1)) for f in glob.glob(os.path.join(d, "b-p*.json"))}
    for p in sorted(bs - set(out)):
        raise Stop(f"{doc}：a-p{p:03d}.json が無い")
    return out


def items(y, ran):
    sec = dict((r, s) for r, s, _ in RAN)[ran]
    return list(y.get(sec, {}).get(ran, []))


def kpi_rows(k):
    """読みの指標1つを、表の行の値の並びにする（基準値の行が先）。"""
    rows = [dict(nendo=k.get("kijun_midashi", ""), mokuhyo="", jisseki=k.get("kijun", ""), tasseiritsu="")]
    for r in k.get("rows", []):
        rows.append(dict(nendo=r.get("nendo", ""), mokuhyo=r.get("mokuhyo", ""), jisseki=r.get("jisseki", ""),
                         tasseiritsu=r.get("tasseiritsu", "")))
    return rows


def merge(a, b, where):
    """2人の読みから、同じ値だけを取る。(値, 違い, 区切りだけ違う欄 {ran: note})。"""
    diffs, split = [], {}
    out = {}
    for c in SHEET_FIELDS:
        if a.get(c) != b.get(c):
            diffs.append(f"{where} {c}：a「{a.get(c)}」 b「{b.get(c)}」")
        out[c] = a.get(c, "")
    ka, kb = a.get("gaibu", {}).get("kekka"), b.get("gaibu", {}).get("kekka")
    if ka != kb:
        diffs.append(f"{where} kekka：a「{ka}」 b「{kb}」")
    out["kekka"] = ka or ""
    ia, ib = a.get("kpi", []), b.get("kpi", [])
    if len(ia) != len(ib):
        diffs.append(f"{where} kpi：指標の数 a {len(ia)}、b {len(ib)}")
    out["kpi"] = []
    for n, (x, y) in enumerate(zip(ia, ib), 1):
        if x.get("shihyo") != y.get("shihyo"):
            diffs.append(f"{where} 指標{n} shihyo：a「{x.get('shihyo')}」 b「{y.get('shihyo')}」")
        rx, ry = kpi_rows(x), kpi_rows(y)
        if len(rx) != len(ry):
            diffs.append(f"{where} 指標{n}：行の数 a {len(rx)}、b {len(ry)}")
        for r1, r2 in zip(rx, ry):
            for c in ("nendo", "mokuhyo", "jisseki", "tasseiritsu"):
                if r1[c] != r2[c]:
                    diffs.append(f"{where} 指標{n} {r1['nendo']} {c}：a「{r1[c]}」 b「{r2[c]}」")
        out["kpi"].append(dict(shihyo=x.get("shihyo", ""), rows=rx))
    out["bun"] = {}
    for ran in RAN_ORDER:
        x, y = items(a, ran), items(b, ran)
        if x == y:
            out["bun"][ran] = x
        elif "".join(x) == "".join(y) and len(x) != len(y):
            out["bun"][ran] = x if len(x) > len(y) else y
            split[ran] = (f"項目の区切りは2人の読みで違う（a の {len(x)}、b の {len(y)}）。"
                          f"項目の数が多いほうを書いた")
        else:
            diffs.append(f"{where} {ran}：項目が違う（a {len(x)}、b {len(y)}）")
            out["bun"][ran] = x
    return out, diffs, split


# ---- 起票 ----

def build(root, doc):
    pg = Pages(root, doc)
    yomi = load_yomi(root, doc)
    sheets, kpis, buns, diffs = [], [], [], []
    rep = dict(tantou2=[], tantou_ng=[], tani_blank=[], heads=[], split=[], kijun_apart=[])
    for page in sorted(yomi):
        a, b = yomi[page]
        m, d, split = merge(a, b, f"{doc} p.{page}")
        diffs += d
        if d:
            continue
        rr = reread_sheet(pg, page)
        names, ok, why = read_tantou(pg, page)
        notes = []
        hn = head_note(heads(pg, page))
        if hn:
            notes.append(hn)
            rep["heads"].append((page, hn))
        if ok and names:
            tantou = "・".join(names)
            if len(names) > 1:
                rep["tantou2"].append((page, tantou))
        else:
            tantou = m["tantou"]
            notes.append("担当部署の欄が2つ以上あるかは、画像で確かめていない")
            rep["tantou_ng"].append((page, why))
        sheets.append(dict(doc=doc, page=str(page), insatsu_page=rr["insatsu_page"], kihon_no=m["kihon_no"],
                           kihon=m["kihon"], no=m["no"], name=m["name"], houkou=m["houkou"], tantou=tantou,
                           tasseido=m["tasseido"], kekka=m["kekka"], note=join_note(*notes)))
        units = unit_tokens(pg, page)
        src = pg.flat2(page)
        for n, k in enumerate(m["kpi"], 1):
            for i, r in enumerate(k["rows"]):
                note, tani = [], ""
                if i == 0:
                    kn = kijun_note(r["jisseki"], src)
                    if kn:
                        note.append(kn)
                        rep["kijun_apart"].append((page, n, r["jisseki"]))
                if is_report_year(r["nendo"], doc):
                    tani, tn = tani_of(k["rows"][0]["jisseki"], units)
                    if tn:
                        note.append(tn)
                        rep["tani_blank"].append((page, n, k["shihyo"], tn))
                kpis.append(dict(doc=doc, page=str(page), no=m["no"], shihyo_n=str(n), shihyo=k["shihyo"],
                                 nendo=r["nendo"], mokuhyo=r["mokuhyo"], jisseki=r["jisseki"],
                                 tasseiritsu=r["tasseiritsu"], tani=tani, note=join_note(*note)))
        for ran in RAN_ORDER:
            for n, line in enumerate(m["bun"][ran], 1):
                buns.append(dict(doc=doc, page=str(page), no=m["no"], ran=ran, n=str(n), line=line,
                                 note=split.get(ran, "")))
            if ran in split:
                rep["split"].append((page, ran, split[ran]))
    return sheets, kpis, buns, diffs, rep


def keep_human(rows, old_rows, keys, cols):
    """道具が値を出せなかった列（空）に、既存の行の人が書いた値があれば保つ（13.9）。"""
    kept = []
    old = {tuple(r[k] for k in keys): r for r in old_rows}
    for r in rows:
        o = old.get(tuple(r[k] for k in keys))
        if not o:
            continue
        for c in cols:
            if not r[c] and o.get(c):
                r[c] = o[c]
                kept.append("/".join(r[k] for k in keys) + " " + c)
        r["note"] = join_note(r["note"], *[x for x in o.get("note", "").split("。") if x.startswith("人が")])
    return kept


def kian(root=ROOT, out=print):
    docs = yomi_docs(root)
    if not docs:
        raise Stop("data/struct/yomi/senryaku/ に読みが無い")
    S, K, B, D, reps = [], [], [], [], {}
    for doc in docs:
        s, k, b, d, rep = build(root, doc)
        S += s
        K += k
        B += b
        D += d
        reps[doc] = rep
    if D:
        out(f"2人の読みが違う値 {len(D)}（表は書かない）")
        for x in D:
            out("  " + x)
        raise Stop(f"2人の読みが違う値が {len(D)} ある。人が画像で決めてから、もう一度動かす")
    kept = keep_human(S, kozo.load_table(root, "senryaku-sheet"), ("doc", "page"), ["insatsu_page"])
    kept += keep_human(K, kozo.load_table(root, "senryaku-kpi"), ("doc", "page", "shihyo_n", "nendo"), ["tani"])
    sd = struct_dir(root)
    write_table(os.path.join(sd, "senryaku-sheet.tsv"), SHEET_COLS, S)
    write_table(os.path.join(sd, "senryaku-kpi.tsv"), KPI_COLS, K)
    write_table(os.path.join(sd, "senryaku-bun.tsv"), BUN_COLS, B)
    out(f"senryaku-sheet {len(S)} 行、senryaku-kpi {len(K)} 行、senryaku-bun {len(B)} 行")
    for doc, rep in reps.items():
        out(f"{doc}：シート {sum(1 for r in S if r['doc'] == doc)}、"
            f"指標 {len({(r['page'], r['shihyo_n']) for r in K if r['doc'] == doc})}")
        out(f"  担当部署を2つ以上読めたシート {len(rep['tantou2'])}：" +
            " ".join(f"p.{p}（{t}）" for p, t in rep["tantou2"]))
        out(f"  担当部署の照らし合わせが合わないシート {len(rep['tantou_ng'])}" +
            "".join(f"\n    p.{p}：{w}" for p, w in rep["tantou_ng"]))
        ny = sum(1 for r in K if r["doc"] == doc and is_report_year(r["nendo"], doc))
        out(f"  tani：報告書の年度の行 {ny}、書いた {ny - len(rep['tani_blank'])}、空 {len(rep['tani_blank'])}" +
            "".join(f"\n    p.{p} 指標{n}「{s}」：{w}" for p, n, s, w in rep["tani_blank"]))
        for p, h in rep["heads"]:
            out(f"  p.{p}：{h}")
        for p, r, x in rep["split"]:
            out(f"  p.{p} {r}：{x}")
        for p, n, x in rep["kijun_apart"]:
            out(f"  p.{p} 指標{n}：基準値「{x}」の数と単位は data/text_raw で離れている")
    if kept:
        out(f"人が書いた値を保った {len(kept)}：" + " ".join(kept))
    return S, K, B


# ---- 段1・段2 の照合 ----

def sid(r):
    return f"{r['doc']}/{r['page']}"


def kid(r):
    return f"{r['doc']}/{r['page']}/{r['shihyo_n']}/{r['nendo']}"


def bid(r):
    return f"{r['doc']}/{r['page']}/{r['ran']}/{r['n']}"


class Src:
    def __init__(self, root):
        self.root = root
        self.c = {}

    def pages(self, doc):
        k = ("p", doc)
        if k not in self.c:
            self.c[k] = Pages(self.root, doc)
        return self.c[k]

    def yomi(self, doc):
        k = ("y", doc)
        if k not in self.c:
            self.c[k] = load_yomi(self.root, doc) if os.path.isdir(yomi_dir(self.root, doc)) else {}
        return self.c[k]


def check(S, K, B, src):
    """段1（と KPI の段2）。行ごとに {fails:[(列, 理由)], agree}、シートごとに {pts, why}。"""
    res = {}
    sheet_pts = {}

    def st(key):
        return res.setdefault(key, dict(fails=[], agree=False))

    for r in S:
        st(sid(r))
    for r in K:
        st(kid(r))
    for r in B:
        st(bid(r))
    docs = sorted({r["doc"] for r in S + K + B})
    for doc in docs:
        pg = src.pages(doc)
        yomi = src.yomi(doc)
        srows = [r for r in S if r["doc"] == doc]
        # (4) シートの数とページ
        want = pg.sheet_pages()
        have = [int(r["page"]) for r in srows]
        if sorted(have) != want:
            for r in srows:
                st(sid(r))["fails"].append(("page", f"シートのページ {len(have)} が text_raw のシート {len(want)} と合わない"))
        # (4) 取り組みの番号の並び
        grp = {}
        for r in sorted(srows, key=lambda x: int(x["page"])):
            grp.setdefault(r["kihon_no"], []).append(r)
        for rs in grp.values():
            for k, r in enumerate(rs, 1):
                if r["no"] != str(k):
                    st(sid(r))["fails"].append(("no", f"基本目標 {r['kihon_no']} の {k} つめの番号が「{r['no']}」"))
        pages = sorted({int(r["page"]) for r in S + K + B if r["doc"] == doc})
        for page in pages:
            sp = sheet_pts.setdefault((doc, page), dict(pts=0, why=[], nshihyo=0, tantou2=False, heads=False))
            srow = next((r for r in srows if r["page"] == str(page)), None)
            krows = [r for r in K if r["doc"] == doc and r["page"] == str(page)]
            brows = [r for r in B if r["doc"] == doc and r["page"] == str(page)]
            src2 = pg.flat2(page)
            y = yomi.get(page)
            merged = None
            if y:
                merged, d, _ = merge(y[0], y[1], "")
                if d:
                    merged = None
            if srow is None:
                for r in krows + brows:
                    st(kid(r) if r in krows else bid(r))["fails"].append(("page", "シートの行が無い"))
                continue
            s = st(sid(srow))
            # (1) 読み直し
            rr = reread_sheet(pg, page)
            for c in ("kihon_no", "kihon", "no", "name", "houkou", "tasseido", "kekka", "insatsu_page"):
                if rr[c] is None:
                    s["fails"].append((c, "text_raw から読み直せない"))
                elif srow[c] != rr[c]:
                    s["fails"].append((c, f"text_raw から読み直した値「{rr[c]}」と違う"))
            names, ok, why = read_tantou(pg, page)
            if not ok:
                s["fails"].append(("tantou", f"担当部署の照らし合わせが合わない（{why}）"))
            elif srow["tantou"] != "・".join(names):
                s["fails"].append(("tantou", f"text_raw から読み直した値「{'・'.join(names)}」と違う"))
            if len(srow["tantou"].split("・")) > 1:
                sp["tantou2"] = True
            hn = head_note(heads(pg, page))
            if hn:
                sp["heads"] = True
                if hn.split("。")[0] not in srow["note"]:
                    s["fails"].append(("note", f"見出しの注が無い（{hn}）"))
            # (5) 読みとの照合（シート）
            if merged is None:
                s["fails"].append(("doc", "2人の読みが無いか、読みが違う"))
            else:
                for c in ("kihon_no", "kihon", "no", "name", "houkou", "tasseido", "kekka"):
                    if srow[c] != merged[c]:
                        s["fails"].append((c, f"読みの値「{merged[c]}」と違う"))
                if srow["tantou"].split("・")[0] != merged["tantou"]:
                    s["fails"].append(("tantou", f"1つめが読みの値「{merged['tantou']}」と違う"))
            # KPI
            units = unit_tokens(pg, page)
            labels = year_labels(pg, page)
            ind = {}
            for r in krows:
                ind.setdefault(r["shihyo_n"], []).append(r)
            sp["nshihyo"] = len(ind)
            want_k = merged["kpi"] if merged else []
            if merged is not None and len(want_k) != len(ind):
                tgt = krows[0] if krows else srow
                st(kid(tgt) if krows else sid(srow))["fails"].append(("shihyo_n", f"指標の数 {len(ind)} が読みの {len(want_k)} と違う"))
            for n, rs in ind.items():
                # (4) 行の形
                if not rs[0]["nendo"].startswith("基準値") or sum(1 for r in rs if r["nendo"].startswith("基準値")) != 1:
                    for r in rs:
                        st(kid(r))["fails"].append(("nendo", "基準値の行が先頭に1つだけでない"))
                yrs = sorted([r["nendo"] for r in rs if not r["nendo"].startswith("基準値")])
                if yrs != sorted(labels):
                    for r in rs:
                        st(kid(r))["fails"].append(("nendo", f"年度の行 {len(yrs)} が text_raw の年度の字 {len(labels)} と合わない"))
                kw = want_k[int(n) - 1] if merged and 0 < int(n) <= len(want_k) else None
                ka = kb = None
                if y and 0 < int(n) <= min(len(y[0].get("kpi", [])), len(y[1].get("kpi", []))):
                    ka, kb = y[0]["kpi"][int(n) - 1], y[1]["kpi"][int(n) - 1]
                if kw is not None and len(kw["rows"]) != len(rs):
                    for r in rs:
                        st(kid(r))["fails"].append(("nendo", f"行の数 {len(rs)} が読みの {len(kw['rows'])} と違う"))
                for i, r in enumerate(rs):
                    t = st(kid(r))
                    # (2) 字が在る
                    if flat(r["shihyo"]) not in src2:
                        t["fails"].append(("shihyo", "text_raw に無い"))
                    if flat(r["nendo"]) not in src2:
                        t["fails"].append(("nendo", "text_raw に無い"))
                    for c in ("mokuhyo", "tasseiritsu") + (() if i == 0 else ("jisseki",)):
                        if r[c] and flat(r[c]) not in src2:
                            t["fails"].append((c, f"「{r[c]}」が text_raw に無い"))
                    if i == 0 and r["jisseki"] and flat(r["jisseki"]) not in src2:
                        if not kijun_note(r["jisseki"], src2):
                            t["fails"].append(("jisseki", f"基準値「{r['jisseki']}」が text_raw に無い"))
                        elif "基準値の数と単位が離れている" not in sp["why"]:
                            sp["why"].append("基準値の数と単位が離れている")
                    if i > 0 and (not all(r[c] for c in ("mokuhyo", "jisseki", "tasseiritsu"))
                                  or not re.search(r"[0-9０-９]", r["mokuhyo"])):
                        if "測定しないか空の欄がある" not in sp["why"]:
                            sp["why"].append("測定しないか空の欄がある")
                    # tani
                    if is_report_year(r["nendo"], r["doc"]):
                        tw, _ = tani_of(rs[0]["jisseki"], units)
                        if r["tani"] != tw:
                            t["fails"].append(("tani", f"text_raw から読んだ単位「{tw}」と違う"))
                        if not r["tani"] and "tani が空の行がある" not in sp["why"]:
                            sp["why"].append("tani が空の行がある")
                    elif r["tani"]:
                        t["fails"].append(("tani", "報告書の年度の行でないのに単位がある"))
                    # (5) 読みとの照合と、段2（2人の読みが同じ）
                    if kw is not None and i < len(kw["rows"]):
                        w = kw["rows"][i]
                        if r["shihyo"] != kw["shihyo"]:
                            t["fails"].append(("shihyo", "読みの値と違う"))
                        for c in ("nendo", "mokuhyo", "jisseki", "tasseiritsu"):
                            if r[c] != w[c]:
                                t["fails"].append((c, f"読みの値「{w[c]}」と違う"))
                    elif kw is not None:
                        t["fails"].append(("nendo", "読みに無い行"))
                    if ka is not None and kb is not None:
                        ra, rb = kpi_rows(ka), kpi_rows(kb)
                        if i < len(ra) and i < len(rb) and ra[i] == rb[i] and ka.get("shihyo") == kb.get("shihyo"):
                            t["agree"] = True
            # 項目
            byran = {}
            for r in brows:
                byran.setdefault(r["ran"], []).append(r)
            allf = [flat(r["line"]) for r in brows]
            for r in brows:
                t = st(bid(r))
                if r["ran"] not in RAN_ORDER:
                    t["fails"].append(("ran", f"欄「{r['ran']}」が決まりに無い"))
                f = flat(r["line"])
                if not f:
                    t["fails"].append(("line", "空"))
                    continue
                n_src = src2.count(f)
                n_tbl = sum(1 for g in allf if f in g)
                if n_src != n_tbl:
                    t["fails"].append(("line", f"text_raw に {n_src} 回（このシートの項目でこの字を含むものは {n_tbl}）"))
            for ran in RAN_ORDER:
                rs = byran.get(ran, [])
                for k, r in enumerate(rs, 1):
                    if r["n"] != str(k):
                        st(bid(r))["fails"].append(("n", "n が 1 から順でない"))
                if merged is None:
                    continue
                w = merged["bun"].get(ran, [])
                if len(w) != len(rs):
                    tgt = [bid(r) for r in rs] or [sid(srow)]
                    for k in tgt:
                        st(k)["fails"].append(("line", f"欄 {ran} の項目の数 {len(rs)} が読みの {len(w)} と違う"))
                for r, x in zip(rs, w):
                    if r["line"] != x:
                        st(bid(r))["fails"].append(("line", "読みの値と違う"))
                if "区切りは2人の読みで違う" in "".join(r["note"] for r in rs) and "項目の区切りが2人の読みで違う" not in sp["why"]:
                    sp["why"].append("項目の区切りが2人の読みで違う")
    # 難しさの点数
    for (doc, page), sp in sheet_pts.items():
        keys = [k for k in res if k.startswith(f"{doc}/{page}/") or k == f"{doc}/{page}"]
        pts, why = 0, []
        if any(res[k]["fails"] for k in keys):
            pts += 3
            why.append("段1 で合わない値がある")
        if sp["tantou2"]:
            pts += 2
            why.append("担当部署が2つ以上")
        if sp["heads"]:
            pts += 2
            why.append("欄の見出しが決まりと違う")
        if "項目の区切りが2人の読みで違う" in sp["why"]:
            pts += 2
            why.append("項目の区切りが2人の読みで違う")
        pts += sp["nshihyo"]
        if sp["nshihyo"]:
            why.append(f"指標 {sp['nshihyo']}")
        for w in ("測定しないか空の欄がある", "基準値の数と単位が離れている", "tani が空の行がある"):
            if w in sp["why"]:
                pts += 1
                why.append(w)
        sp["pts"], sp["whys"] = pts, why
    return res, sheet_pts


def pick_h4(sheet_pts):
    """報告書1冊ごとに3枚（13.17）。{(doc, page): (種類, 点, 理由)}。"""
    chosen = {}
    for doc in sorted({d for d, _ in sheet_pts}):
        cands = {p: sp for (d, p), sp in sheet_pts.items() if d == doc}

        def best(keys):
            ks = [p for p in keys if (doc, p) not in chosen]
            if not ks:
                return None
            return sorted(ks, key=lambda p: (-cands[p]["pts"], p))[0]

        mx = max((sp["nshihyo"] for sp in cands.values()), default=0)
        for kind, keys in (("指標が最も多い", [p for p, sp in cands.items() if sp["nshihyo"] == mx]),
                           ("担当部署が2つ以上", [p for p, sp in cands.items() if sp["tantou2"]]),
                           ("欄の見出しが決まりと違う", [p for p, sp in cands.items() if sp["heads"]])):
            p = best(keys)
            if p is not None:
                chosen[(doc, p)] = (kind, cands[p]["pts"], cands[p]["whys"])
    return chosen


def audit(S, K, B, res, sheet_pts, old_ledger, today=TODAY):
    h4 = pick_h4(sheet_pts)
    old = {r["key"]: r for r in old_ledger}
    out = []
    stats = dict(pdftext=0, ai=0, ng=0)
    for table, rows, idf, cols in (("senryaku-sheet", S, sid, SHEET_AUDIT), ("senryaku-kpi", K, kid, KPI_AUDIT),
                                   ("senryaku-bun", B, bid, BUN_AUDIT)):
        for r in rows:
            s = res[idf(r)]
            value = "|".join(r[c] for c in cols)
            unit = r.get("tani", "") if table == "senryaku-kpi" else ""
            page = int(r["page"])
            source = f"{r['doc']} p.{page}-{page + 1}"
            key = row_key(table, idf(r), ",".join(cols), value, unit, source)
            good = not s["fails"]
            notes = []
            if (r["doc"], page) in h4:
                kind, pts, why = h4[(r["doc"], page)]
                notes.append(f"要人確認:H4 {pts}点 {kind}" + ("（" + "・".join(why) + "）" if why else ""))
            reviewer = "auto:pdftext"
            if not good:
                notes.insert(0, "要人確認:段1 " + "・".join(f"{c}：{m}" for c, m in s["fails"]))
            elif table == "senryaku-kpi":
                if s["agree"]:
                    reviewer = "auto:ai"
                else:
                    good = False
                    notes.insert(0, "要人確認:段2 2人の読みが同じでない")
            new = dict(key=key, table=table, row=idf(r), cols=",".join(cols), value=value, unit=unit, source=source,
                       checked="✓" if good else "", reviewer=reviewer, date=today, note=join_note(*notes))
            o = old.get(key)
            if o:
                if o["reviewer"] and not o["reviewer"].startswith("auto:"):
                    for c in ("checked", "reviewer", "date", "note"):
                        new[c] = o[c]
                elif o["checked"] == new["checked"] and o["reviewer"] == new["reviewer"] and o["note"] == new["note"]:
                    new["date"] = o["date"]
            out.append(new)
            if not good:
                stats["ng"] += 1
            elif reviewer == "auto:ai":
                stats["ai"] += 1
            else:
                stats["pdftext"] += 1
    return out, stats, h4


def load_all(root):
    S = kozo.load_table(root, "senryaku-sheet")
    K = kozo.load_table(root, "senryaku-kpi")
    B = kozo.load_table(root, "senryaku-bun")
    if not S:
        raise Stop("data/struct/senryaku-sheet.tsv が無い（先に senryaku-kian）")
    return S, K, B


def senryaku_check(root=ROOT, out=print, today=TODAY):
    S, K, B = load_all(root)
    src = Src(root)
    res, sp = check(S, K, B, src)
    path = os.path.join(struct_dir(root), "audit", "senryaku.tsv")
    old = htd.read_tsv(path, AUDIT_COLS) if os.path.exists(path) else []
    led, stats, h4 = audit(S, K, B, res, sp, old, today)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_table(path, AUDIT_COLS, led)
    out(f"台帳の行 {len(led)}：段1 で一致 {stats['pdftext']}（auto:pdftext）、段2 で一致 {stats['ai']}（auto:ai）、"
        f"要人確認:段1・段2 {stats['ng']}")
    for r in led:
        if r["note"].startswith("要人確認:段"):
            out(f"  {r['row']}\t{r['note']}")
    out(f"要人確認:H4 のシート {len(h4)}（行 {sum(1 for r in led if '要人確認:H4' in r['note'])}）")
    for (doc, page), (kind, pts, why) in sorted(h4.items()):
        out(f"  {doc}/{page}\t{kind}\t{pts}点\t{'・'.join(why)}")
    out(f"台帳：{os.path.relpath(path, root)}。終了コード 0")
    return 0, res, led, stats


# ---- 段1 の道具の確かめ ----

MUTATIONS = ["取り組みの名前の字を変える", "担当部署の2つめを抜く", "KPIの達成度を変える", "検証結果を変える",
             "印刷のページ番号を変える", "KPI の値を変える", "目標と実績を入れ替える", "単位を変える",
             "年度の行を抜く", "項目の字を変える", "項目を抜く"]


def spread(rows, n=8):
    if len(rows) <= n:
        return rows
    step = len(rows) / n
    return [rows[int(i * step)] for i in range(n)]


def selftest(root=ROOT, out=print):
    tmp = tempfile.mkdtemp(prefix="kozo-senryaku-selftest-")
    try:
        if kozo.load_table(root, "senryaku-sheet"):
            data_root = root
            out("data/struct/ の表で確かめる")
        else:
            import test_kozo_senryaku
            test_kozo_senryaku.make_sample(tmp)
            kian(tmp, out=lambda *a: None)
            data_root = tmp
            out("data/struct/ に表が無いので、tools/test_kozo_senryaku.py の見本で確かめる")
        S, K, B = load_all(data_root)
        src = Src(data_root)
        base, _ = check(S, K, B, src)
        total = [0] * len(MUTATIONS)
        found = [0] * len(MUTATIONS)
        missed = []
        cS = [r for r in S if not base[sid(r)]["fails"]]
        cK = [r for r in K if not base[kid(r)]["fails"]]
        cB = [r for r in B if not base[bid(r)]["fails"]]

        def run(n, S2, K2, B2, targets, label):
            total[n] += 1
            res, _ = check(S2, K2, B2, src)
            if any(res.get(k, {}).get("fails") for k in targets):
                found[n] += 1
            else:
                missed.append(f"{MUTATIONS[n]}：{label}")

        def mut(n, table, cands, idf, fn):
            for r in spread(cands):
                S2, K2, B2 = copy.deepcopy(S), copy.deepcopy(K), copy.deepcopy(B)
                rows = dict(S=S2, K=K2, B=B2)[table]
                i = dict(S=S, K=K, B=B)[table].index(r)
                fn(rows[i])
                run(n, S2, K2, B2, [idf(r)], idf(r))

        def setc(c, fn):
            def f(r):
                r[c] = fn(r[c])
            return f

        mut(0, "S", cS, sid, setc("name", lambda v: v[:-1] + ("あ" if v[-1:] != "あ" else "い")))
        mut(1, "S", [r for r in cS if "・" in r["tantou"]], sid, setc("tantou", lambda v: v.split("・")[0]))
        mut(2, "S", cS, sid, setc("tasseido", lambda v: "9" + v))
        mut(3, "S", cS, sid, setc("kekka", lambda v: "A" if v != "A" else "B"))
        mut(4, "S", cS, sid, setc("insatsu_page", lambda v: str(int(v) + 1) if v else "1"))
        mut(5, "K", [r for r in cK if re.search(r"[0-9]", r["jisseki"])], kid, setc("jisseki", lambda v: v + "9"))

        def swap(r):
            r["mokuhyo"], r["jisseki"] = r["jisseki"], r["mokuhyo"]
        mut(6, "K", [r for r in cK if not r["nendo"].startswith("基準値") and r["mokuhyo"] != r["jisseki"]], kid, swap)
        mut(7, "K", [r for r in cK if r["tani"]], kid, setc("tani", lambda v: v + "人"))
        for r in spread([r for r in cK if not r["nendo"].startswith("基準値")]):
            K2 = [x for x in copy.deepcopy(K) if kid(x) != kid(r)]
            same = [kid(x) for x in K2 if (x["doc"], x["page"], x["shihyo_n"]) == (r["doc"], r["page"], r["shihyo_n"])]
            run(8, copy.deepcopy(S), K2, copy.deepcopy(B), same, kid(r))
        mut(9, "B", cB, bid, setc("line", lambda v: v[:-1] + ("あ" if v[-1:] != "あ" else "い")))
        for r in spread(cB):
            B2 = [x for x in copy.deepcopy(B) if bid(x) != bid(r)]
            same = [bid(x) for x in B2 if (x["doc"], x["page"], x["ran"]) == (r["doc"], r["page"], r["ran"])]
            same.append(f"{r['doc']}/{r['page']}")
            run(10, copy.deepcopy(S), copy.deepcopy(K), B2, same, bid(r))
        code = 0
        out("誤りの種類\t入れた数\t見つけた数")
        for i, name in enumerate(MUTATIONS):
            out(f"  {name}\t{total[i]}\t{found[i]}")
            if total[i] == 0 or found[i] < total[i]:
                code = 1
        for m in missed:
            out("  見つけられなかった：" + m)
        out(f"終了コード {code}")
        return code
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv):
    try:
        if len(argv) == 2 and argv[1] == "senryaku-kian":
            kian()
            return 0
        if len(argv) == 2 and argv[1] == "senryaku-check":
            return senryaku_check()[0]
        if len(argv) == 2 and argv[1] == "senryaku-selftest":
            return selftest()
    except Stop as e:
        print(f"止めた：{e}", file=sys.stderr)
        return 2
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
