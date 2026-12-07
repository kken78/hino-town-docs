"""施策検証シートの構造化（DOCS_SCHEMA.md §13.17・13.9・13.10）。標準ライブラリだけで動く。tools/kozo.py から呼ぶ。

  python3 -B tools/kozo.py senryaku-kian       AI 2人の読み（data/struct/yomi/senryaku/<資料の id>/）から、
                                              senryaku-sheet・senryaku-kpi・senryaku-bun を起票する
  python3 -B tools/kozo.py senryaku-check      表を原典の文字と読みで照合し、検収の台帳 data/struct/audit/senryaku.tsv を書く（段1・段2）。
                                              台帳の senryaku-ichiran の行（tools/kozo_senryaku_ichiran.py）は変えない
  python3 -B tools/kozo.py senryaku-selftest   段1 の道具に、誤りを入れた表を読ませて、誤りを見つけることを確かめる
  python3 -B tools/kozo.py senryaku-tantou-yomi <出力の置き場所>
                                              担当部署の欄の読み手の出力（<a|b>-taba-<N>.tsv）を検査し、
                                              data/struct/yomi/senryaku/<資料の id>/tantou-a.tsv・tantou-b.tsv に置く

起票は、2人の読みが同じ値だけを書く。違う値は空にし、行の note に2人の読みを書いて、一覧を出す（段1 で要人確認になる）。
担当部署は、担当部署の欄の読み（tantou-a.tsv・tantou-b.tsv）から、欄ごとの表 senryaku-tantou に書く。
報告書の年度の行の単位（tani）は、data/text_raw/ から読む。推定で埋めない。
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

SHEET_COLS = ["doc", "page", "insatsu_page", "kihon_no", "kihon", "no", "name", "houkou", "tasseido", "kekka", "note"]
# 列 tantou をやめる前の形（2026-11-29 まで）。読むだけ
OLD_SHEET_COLS = ["doc", "page", "insatsu_page", "kihon_no", "kihon", "no", "name", "houkou", "tantou", "tasseido",
                  "kekka", "note"]
TANTOU_COLS = ["doc", "page", "n", "ji", "note"]
KPI_COLS = ["doc", "page", "no", "shihyo_n", "shihyo", "shu", "nendo", "mokuhyo", "jisseki", "tasseiritsu", "tani",
            "note"]
BUN_COLS = ["doc", "page", "no", "ran", "n", "line", "note"]
SHEET_AUDIT = ["insatsu_page", "kihon_no", "kihon", "no", "name", "houkou", "tasseido", "kekka"]
TANTOU_AUDIT = ["ji"]
KPI_AUDIT = ["shihyo", "shu", "nendo", "mokuhyo", "jisseki", "tasseiritsu", "tani"]
BUN_AUDIT = ["line"]
for _name, _fn, _cols in (("senryaku-sheet", "senryaku-sheet.tsv", SHEET_COLS),
                          ("senryaku-kpi", "senryaku-kpi.tsv", KPI_COLS),
                          ("senryaku-bun", "senryaku-bun.tsv", BUN_COLS),
                          ("senryaku-tantou", "senryaku-tantou.tsv", TANTOU_COLS)):
    kozo.TABLES.setdefault(_name, (_fn, _cols))

TITLE = "日野町くらし安心ひとづくり総合戦略 施策検証シート"
# 報告書ごとのシートの形の違い（13.17 の表）
ONE_PAGE = {"hyoka-r3-senryaku-kensho", "hyoka-r4-senryaku-kensho", "hyoka-r5-senryaku-kensho"}   # 1枚が1ページ
NO_TASSEIDO = {"hyoka-r3-senryaku-kensho"}   # 「KPIの達成度」の欄が無い
SEIKA_HEAD = {"hyoka-r3-senryaku-kensho": "●実施していること", "hyoka-r4-senryaku-kensho": "●実施していること"}
# KPI の表の行の種類（13.17 の shu）。並びは上から
SHU = ["kijun", "mokuhyochi", "nendo", "mokuhyochi_shita"]
# 欄の順（13.17 の ran の表）。読みの JSON の置き場所と、決まりの見出しの字
RAN = [("jokyo", "naibu", "取り組み状況"), ("kongo", "naibu", "今後の取り組み"),
       ("seika", "naibu", "●実施したことの成果や効果"), ("dekiteinai", "naibu", "●実施できていないこと"),
       ("konnan", "naibu", "●実施が困難なこと"), ("fumaete", "naibu", "●基本目標、基本的方向を踏まえて"),
       ("kadai", "naibu", "●今後の課題"), ("comment", "gaibu", "コメント")]
RAN_ORDER = [r[0] for r in RAN]
STD_HEADS = [h for _, _, h in RAN if h.startswith("●")]


def std_heads(doc):
    """報告書の、決まりの見出しの字（seika は報告書ごと）。"""
    return [SEIKA_HEAD.get(doc, h) if r == "seika" else h for r, _, h in RAN if h.startswith("●")]


def step_of(doc):
    """シート1枚のページの数。"""
    return 1 if doc in ONE_PAGE else 2
SHEET_FIELDS = ["kihon_no", "kihon", "no", "name", "houkou", "tasseido"]   # 読みの tantou は表に入れない（13.17）
# 担当部署の欄（13.17）
TANTOU_YOMI_COLS = ["page", "n", "ji", "memo"]
OUT_COLS = ["doc", "page", "n", "ji", "memo"]
RE_JIKI = re.compile(r"(?:[RＲ]|令和)[0-9０-９]+(?:年度)?[：:]")   # 時期の字（「R3：」）
# 列 tantou のときに段1 で要人確認のまま、人の確認が済んでいなかったシート（13.17 の段4）
TANTOU_KAKUNIN = {("hyoka-r4-senryaku-kensho", 69), ("hyoka-r5-senryaku-kensho", 36), ("hyoka-r5-senryaku-kensho", 69)}
H4T = "H4 担当部署の欄"
COUNT_DIFF = "担当部署の欄の数は2人の読みが違う"
UNIT_NG = {"目標", "実績", "達成率", "年度", "指標名"}

RE_KIHON = re.compile(r"^基本目標№\s*(\S+)\s+基本目標\s+(.+?)(?:\s+取り組みの方向\s+(.+))?$")
_TAIL = r"(.+?)(?:\s+担当部署(?:\s+(.*))?)?$"
RE_TORI = re.compile(r"^取り組み№\s*(\S+)\s+具体的な取り組み\s+" + _TAIL)
RE_TORI_NO = re.compile(r"^取り組み№\s*(\S+)$")          # 番号だけの行（令和6年度の一部）
RE_TORI_NAME = re.compile(r"^具体的な取り組み\s+" + _TAIL)
RE_TORI_NO2 = re.compile(r"^(\S+)\s+具体的な取り組み\s+" + _TAIL)  # 「取り組み№」だけの行の次の形（令和3年度）
RE_HOUKOU = re.compile(r"^取り組みの方向\s+(.+)$")
RE_TANTOU = re.compile(r"^担当部署\s+(.+)$")
RE_DEPT = re.compile(r"^[\u3041-\u30ff\u4e00-\u9fff]{1,11}[課館]$")   # かな・カタカナ・漢字だけで「課」「館」で終わる2〜12字
RE_KEKKA = re.compile(r"^[A-ZＡ-Ｚ]$")
RE_NENDO = re.compile(r"^(令和[0-9０-９]+年度)")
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
        self.step = step_of(doc)

    def left(self, page):
        return self.raw_lines(page)

    def right(self, page):
        return self.raw_lines(page + self.step - 1)

    def right_text(self, page):
        return self.text_lines(page + self.step - 1)

    def sheet_lines(self, page):
        return self.left(page) + (self.right(page) if self.step == 2 else [])

    def raw_lines(self, page):
        if not 1 <= page <= len(self.raw):
            return []
        return [x.strip() for x in self.raw[page - 1].split("\n")]

    def text_lines(self, page):
        if not 1 <= page <= len(self.text):
            return []
        return [x.strip() for x in self.text[page - 1].split("\n")]

    def flat2(self, page):
        """シートのページ（2ページか1ページ）の text_raw（空白と改行を除いてつないだ字）。"""
        return flat("".join(self.raw[page - 1:page - 1 + self.step]))

    def flat_left(self, page):
        return flat(self.raw[page - 1]) if 1 <= page <= len(self.raw) else ""

    def sheet_pages(self):
        out = []
        for k in range(1, len(self.raw) + 1):
            if flat(TITLE) in [flat(x) for x in self.raw_lines(k)]:
                out.append(k)
        return out


def one(lines, rx):
    got = [rx.match(x) for x in lines]
    got = [m for m in got if m]
    return got[0] if len(got) == 1 else None


def read_tori(lines):
    """取り組みの行（13.17 段1 (1)）。(番号, 名前, 担当部署の字か None) か None。
    担当部署の字は、1ページの報告書で取り組みの行の後ろに「担当部署」があるときだけ（無ければ None、字が無ければ ""）。"""
    m = one(lines, RE_TORI)
    if m:
        return m.group(1), m.group(2).strip(), (None if m.group(0).find("担当部署") < 0 else (m.group(3) or "").strip())
    a, b = one(lines, RE_TORI_NO), one(lines, RE_TORI_NAME)
    if a and b:
        return a.group(1), b.group(1).strip(), (None if b.group(0).find("担当部署") < 0 else (b.group(2) or "").strip())
    if sum(1 for x in lines if x == "取り組み№") == 1:
        b = one(lines, RE_TORI_NO2)
        if b:
            return b.group(1), b.group(2).strip(), (None if b.group(0).find("担当部署") < 0 else (b.group(3) or "").strip())
    return None


def reread_sheet(pg, page, doc):
    """シートの欄を text_raw から読み直す（13.17 段1 (1)）。読めない値は None。"""
    left, right = pg.left(page), pg.right(page)
    both = pg.sheet_lines(page)
    out = {}
    m = one(both, RE_KIHON)
    out["kihon_no"], out["kihon"] = (m.group(1), m.group(2).strip()) if m else (None, None)
    hk = m.group(3).strip() if m and m.group(3) else None
    t = read_tori(both)
    out["no"], out["name"] = (t[0], t[1]) if t else (None, None)
    if hk is not None:
        out["houkou"] = hk
    else:
        m = one(both, RE_HOUKOU)
        out["houkou"] = m.group(1).strip() if m else None
    out["tasseido"] = None
    if doc in NO_TASSEIDO:
        out["tasseido"] = ""
    else:
        k = [x for x in left if x.startswith("KPIの達成度")]
        m = re.search(r"①\s+(\S+)$", k[0]) if len(k) == 1 else None
        if m:
            out["tasseido"] = m.group(1)
        elif len(k) <= 1:
            c = [x for x in left if re.fullmatch(r"①\s+\S+", x)]
            if len(c) == 1:
                out["tasseido"] = c[0].split()[-1]
    m = one(right, RE_KEKKA)
    out["kekka"] = m.group(0) if m else None
    ne = [x for x in left if x]
    out["insatsu_page"] = ne[-1] if ne and RE_PAGENO.match(ne[-1]) else ""
    return out


def tantou_cands(pg, page):
    """漏れの照らし合わせ（13.17 の段1 (6)(c)）に使う、text_raw の担当部署の字（空白で分けた字のかたまり）。
    「担当部署」の行の後ろの字（1ページの報告書で取り組みの行の後ろに「担当部署」がある形では、その後ろの字）と、
    字のかたまりがどれも「課」か「館」で終わる2〜12字である行の字のかたまり。"""
    right = pg.right(page)
    names = []
    t = read_tori(pg.sheet_lines(page))
    if t and t[2] is not None:
        names += t[2].split()
    else:
        m = one(right, RE_TANTOU)
        if m:
            names += m.group(1).split()
    for x in right:
        toks = x.split()
        if toks and not x.startswith("担当部署") and all(RE_DEPT.match(t) for t in toks):
            names += toks
    out = []
    for x in names:
        if x not in out:
            out.append(x)
    return out


def unit_tokens(pg, page):
    """左のページの、単位の字だけの行の字のかたまり（13.17 の「単位の読み方」）。"""
    out = set()
    for x in pg.left(page):
        toks = [t for t in x.split() if not re.fullmatch(r"[0-9.]+%", t)]
        if len(toks) >= 2 and all(not re.search(r"[0-9０-９]", t) and t not in UNIT_NG for t in toks):
            out.update(toks)
    return out


def split_kijun(kijun):
    m = RE_KIJUN.match(kijun.strip())
    if not m:
        return None, None
    return m.group(1), m.group(2).strip()


RE_KAKKO_END = re.compile(r"^(.+?)[(（][^()（）]*[)）]$")


def tani_of(kijun, units):
    """(tani, note)。候補が単位の字の行に無く、括弧の字で終わるときは、括弧の字を除いて探す（13.17）。"""
    num, unit = split_kijun(kijun)
    if not unit:
        return "", f"基準値の字「{kijun}」から単位を読めない"
    if unit in units:
        return unit, ""
    m = RE_KAKKO_END.match(unit)
    if m and m.group(1).strip() in units:
        u = m.group(1).strip()
        return u, f"基準値の字の単位「{unit}」の、括弧の字を除いた「{u}」が、単位の字の行にある"
    return "", f"基準値の字の単位「{unit}」が、単位の字の行に無い"


def year_labels(pg, page):
    """左のページの text_raw の、行の頭にある年度の字（重なりを除き、年の順）。"""
    got = []
    for x in pg.left(page):
        m = RE_NENDO.match(x)
        if m and m.group(1) not in got:
            got.append(m.group(1))
    return sorted(got, key=lambda y: int(zen2han(y[2:-2])))


def heads(pg, page):
    """●の見出しの字。行の途中に「●」「《」「≪」がある行は、最初のその字から後ろ（前の字は別の欄の字）。
    見出しの後ろに「 ・」で項目が続く行は、その前まで。次の行が「・」「●」「■」・丸数字で始まらない
    10字以下の行なら、折り返しとしてつなぐ（13.17 の「見出しの読み方」）。"""
    L = pg.sheet_lines(page)
    out = []
    for i, x in enumerate(L):
        m = re.search(r"[●《≪]", x)
        if not m:
            continue
        x = x[m.start():]
        if " ・" in x:
            out.append(x.split(" ・")[0].strip())
            continue
        nx = L[i + 1] if i + 1 < len(L) else ""
        if nx and len(nx) <= 10 and not nx.endswith("。") and not re.match(r"^[・●■《≪①-⑳]", nx):
            x = x + nx
        out.append(x)
    return out


# まとめた見出し（13.17）。④の2つの見出しが1つにまとまったもの
MATOME = "原典では、見出し「{}」の下に、ひとまとめに書かれている"
RE_MATOME = re.compile(r"原典では、見出し「([^」]+)」の下に、ひとまとめに書かれている")
MATOME_STD = ("●実施できていないこと", "●実施が困難なこと")
DUP = "同じ欄に同じ字の項目がある："


def matome_head(hs, doc):
    """まとめた見出しの字（無ければ None）。決まりの字でなく「できていないこと」と「困難なこと」を両方含む見出し。"""
    std = std_heads(doc)
    got = [h for h in hs if h not in std and "できていないこと" in h and "困難なこと" in h]
    if len(got) > 1:
        raise Stop(f"{doc}：まとめた見出しが2つ以上ある：{got}")
    return got[0] if got else None


def head_note(hs, doc):
    std = std_heads(doc)
    odd = [h for h in hs if h not in std]
    lack = [h for h in std if h not in hs]
    if matome_head(hs, doc):
        lack = [h for h in lack if h not in MATOME_STD]
    if not odd and not lack:
        return ""
    parts = []
    if odd:
        parts.append("欄の見出しが決まりと違う：" + "・".join(f"「{h}」" for h in odd))
    if lack:
        parts.append("決まりの見出しが無い：" + "・".join(f"「{h}」" for h in lack))
    return "。".join(parts)


def combine(bun, head, where=""):
    """まとめた見出しのシートで、読みの項目を dekiteinai と konnan の両方に入れ、注を書く（13.17）。bun は {ran: [(line, note)]}。"""
    if not head:
        return bun
    de, ko = bun.get("dekiteinai", []), bun.get("konnan", [])
    if de and ko:
        raise Stop(f"{where}：まとめた見出しのシートで、読みの dekiteinai と konnan の両方に項目がある")
    note = MATOME.format(head)
    got = [(v, join_note(note, n)) for v, n in (de or ko)]
    out = dict(bun)
    out["dekiteinai"], out["konnan"] = list(got), list(got)
    return out


def dup_note(pairs):
    """同じ欄に同じ字の項目の注（13.17）。pairs は [(ran, n, line)]（欄の順、n の順）。"""
    parts = []
    for ran in RAN_ORDER:
        rs = [(n, x) for r, n, x in pairs if r == ran and x]
        seen = []
        for _, x in rs:
            if x not in seen and sum(1 for _, y in rs if y == x) > 1:
                seen.append(x)
        for x in seen:
            parts.append(f"{ran} " + "・".join(str(n) for n, y in rs if y == x))
    return DUP + "、".join(parts) if parts else ""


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
    step = step_of(doc)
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
        want = list(range(page, page + step))
        for who, y in (("a", a), ("b", b)):
            if y.get("pages") != want:
                raise Stop(f"{doc}：{who}-p{page:03d}.json の pages が {want} でない")
        out[page] = (a, b)
    bs = {int(re.search(r"b-p([0-9]+)\.json$", f).group(1)) for f in glob.glob(os.path.join(d, "b-p*.json"))}
    for p in sorted(bs - set(out)):
        raise Stop(f"{doc}：a-p{p:03d}.json が無い")
    return out


def load_tantou_yomi(root, doc):
    """担当部署の欄の読み。{"a": {page: [ji, ...]}, "b": {...}}（n の順）。読みのファイルが無ければ None。"""
    d = yomi_dir(root, doc)
    pa, pb = os.path.join(d, "tantou-a.tsv"), os.path.join(d, "tantou-b.tsv")
    if not os.path.exists(pa) and not os.path.exists(pb):
        return None
    out = {}
    for who, path in (("a", pa), ("b", pb)):
        if not os.path.exists(path):
            raise Stop(f"{doc}：{os.path.basename(path)} が無い")
        got = {}
        for r in htd.read_tsv(path, TANTOU_YOMI_COLS):
            got.setdefault(int(r["page"]), []).append((int(r["n"]), r["ji"]))
        for page, xs in got.items():
            if [n for n, _ in xs] != list(range(1, len(xs) + 1)):
                raise Stop(f"{doc}：{os.path.basename(path)} の p.{page} の n が 1 から順でない")
        out[who] = {p: [j for _, j in xs] for p, xs in got.items()}
    return out


def merge_tantou(xa, xb):
    """担当部署の欄の2人の読み（13.17 の「起票」）。(行 [(ji, note)] か None, シートの note, 違いの一覧)。"""
    if len(xa) != len(xb):
        return None, f"{COUNT_DIFF}（a {len(xa)}、b {len(xb)}）。担当部署の欄の行は書いていない", \
            [f"欄の数：a {len(xa)}、b {len(xb)}"]
    rows, diffs = [], []
    for n, (x, y) in enumerate(zip(xa, xb), 1):
        if x == y:
            rows.append((x, ""))
        else:
            rows.append(("", dnote("ji", x, y)))
            diffs.append(f"欄{n} ji：a「{x}」 b「{y}」")
    return rows, "", diffs


def place_tantou_yomi(root, outdir, out=print):
    """読み手の出力（<a|b>-taba-<N>.tsv）を検査し、報告書ごと・読み手ごとの tantou-a.tsv・tantou-b.tsv に置く（13.17）。
    字のある欄が無い画像の行（n と ji が空）は置かない。合わないものがあれば何も書かずに止まる。"""
    files = sorted(f for f in os.listdir(outdir) if re.fullmatch(r"[ab]-taba-[0-9]+\.tsv", f))
    if not files:
        raise Stop(f"{outdir} に <a|b>-taba-<N>.tsv が無い")
    errs = []
    got = {"a": {}, "b": {}}
    seen = {"a": set(), "b": set()}
    for fn in files:
        who = fn[0]
        rows = htd.read_tsv(os.path.join(outdir, fn), OUT_COLS)
        for i, r in enumerate(rows, 2):
            if not re.fullmatch(r"[1-9][0-9]*", r["page"]):
                errs.append(f"{fn} {i}行目：page が数でない")
                continue
            k = (r["doc"], int(r["page"]))
            if r["n"] == "":
                if r["ji"]:
                    errs.append(f"{fn} {i}行目：n が空なのに ji がある")
                if k in seen[who]:
                    errs.append(f"{fn} {i}行目：{k[0]} p.{k[1]} の行が2回出る")
                seen[who].add(k)
                continue
            if not re.fullmatch(r"[1-9][0-9]*", r["n"]):
                errs.append(f"{fn} {i}行目：n が数でない")
                continue
            if not r["ji"]:
                errs.append(f"{fn} {i}行目：ji が空（読めない字のある欄。表に置く前に人が見る）")
            xs = got[who].setdefault(k, [])
            if k in seen[who] and not xs:
                errs.append(f"{fn} {i}行目：{k[0]} p.{k[1]} の行が続いていない")
            seen[who].add(k)
            xs.append((int(r["n"]), r["ji"], r["memo"]))
    for who in "ab":
        for k, xs in got[who].items():
            if [n for n, _, _ in xs] != list(range(1, len(xs) + 1)):
                errs.append(f"{who}：{k[0]} p.{k[1]} の n が 1 から順でない")
    docs = sorted({d for who in "ab" for d, _ in seen[who]})
    for doc in docs:
        if not os.path.isdir(yomi_dir(root, doc)):
            errs.append(f"{doc}：シートの読みが無い")
            continue
        want = {(doc, p) for p in load_yomi(root, doc)}
        for who in "ab":
            have = {k for k in seen[who] if k[0] == doc}
            for k in sorted(want - have):
                errs.append(f"{who}：{doc} p.{k[1]} の行が無い")
            for k in sorted(have - want):
                errs.append(f"{who}：{doc} p.{k[1]} はシートの読みに無い")
    if errs:
        raise Stop("読み手の出力が合わない：\n  " + "\n  ".join(errs))
    for doc in docs:
        for who in "ab":
            rows = [dict(page=str(p), n=str(n), ji=j, memo=m)
                    for (d, p), xs in sorted(got[who].items()) if d == doc for n, j, m in xs]
            write_table(os.path.join(yomi_dir(root, doc), f"tantou-{who}.tsv"), TANTOU_YOMI_COLS, rows)
        out(f"{doc}：シート {len([k for k in seen['a'] if k[0] == doc])}、"
            f"欄 a {sum(len(xs) for k, xs in got['a'].items() if k[0] == doc)}、"
            f"b {sum(len(xs) for k, xs in got['b'].items() if k[0] == doc)}")
    return 0


def items(y, ran):
    sec = dict((r, s) for r, s, _ in RAN)[ran]
    return list(y.get(sec, {}).get(ran, []))


def kpi_rows(k):
    """読みの指標1つを、表の行の値の並びにする（上から。基準値の行、目標値の行、年度の行、年度の行の下の目標値の行）。"""
    rows = [dict(shu="kijun", nendo=k.get("kijun_midashi", ""), mokuhyo="", jisseki=k.get("kijun", ""),
                 tasseiritsu="")]
    for r in k.get("mokuhyochi", []):
        rows.append(dict(shu="mokuhyochi", nendo=r.get("midashi", ""), mokuhyo=r.get("atai", ""), jisseki="",
                         tasseiritsu=""))
    for r in k.get("rows", []):
        rows.append(dict(shu="nendo", nendo=r.get("nendo", ""), mokuhyo=r.get("mokuhyo", ""),
                         jisseki=r.get("jisseki", ""), tasseiritsu=r.get("tasseiritsu", "")))
    for r in k.get("mokuhyochi_shita", []):
        rows.append(dict(shu="mokuhyochi_shita", nendo=r.get("midashi", ""), mokuhyo=r.get("atai", ""), jisseki="",
                         tasseiritsu=""))
    return rows


DIFF = "2人の読みが違う"


def dnote(c, x, y):
    return f"{c} は{DIFF}（a「{x}」、b「{y}」）。書いていない"


# 人が決めた値（13.17 の「人が決めた値」）。note の「人が画像で決めた：<列>・<列> は<理由>（<日>、<人>）」
HUMAN = "人が画像で決めた："
DIFF_LABEL = {"項目": "line"}   # 項目の行の2人の読みの注は「項目 は…」と書く


def human_cols(note):
    """note の「人が画像で決めた：」に挙げた列。"""
    out = set()
    for part in (note or "").split("。"):
        if part.startswith(HUMAN):
            out.update(x.strip() for x in part[len(HUMAN):].split(" は")[0].split("・") if x.strip())
    return out


def diff_cols(note):
    """note の「<列> は2人の読みが違う」の列。"""
    return {DIFF_LABEL.get(c, c) for c in re.findall(r"(?:^|。)([^\s。]+) は" + DIFF, note or "")}


def diff_open(r):
    """2人の読みが違う注のうち、人が値を決めていないものがあるか（13.17 の段1 の細目）。"""
    note = r.get("note", "")
    if DIFF not in note:
        return False
    hc = human_cols(note)
    for part in note.split("。"):
        if DIFF not in part or part.startswith(COUNT_DIFF):   # 欄の数の違いは、担当部署の欄の照合で見る
            continue
        m = re.match(r"^([^\s。]+) は" + DIFF, part)
        if not m:
            return True
        c = DIFF_LABEL.get(m.group(1), m.group(1))
        if c not in hc or not r.get(c):
            return True
    return False


def merge(a, b, where):
    """2人の読みから、同じ値だけを取る。違う値は空にし、note に2人の読みを書く（13.17 の「起票」）。
    (値, 違いの一覧, 区切りだけ違う欄 {ran: note})。値の sheet_note・kpi の行の note・bun の項目の note に違いを書く。"""
    diffs, split = [], {}
    out = {"sheet_note": []}
    for c in SHEET_FIELDS:
        if a.get(c) != b.get(c):
            diffs.append(f"{where} {c}：a「{a.get(c)}」 b「{b.get(c)}」")
            out["sheet_note"].append(dnote(c, a.get(c), b.get(c)))
            out[c] = ""
        else:
            out[c] = a.get(c, "")
    ka, kb = a.get("gaibu", {}).get("kekka"), b.get("gaibu", {}).get("kekka")
    if ka != kb:
        diffs.append(f"{where} kekka：a「{ka}」 b「{kb}」")
        out["sheet_note"].append(dnote("kekka", ka, kb))
        out["kekka"] = ""
    else:
        out["kekka"] = ka or ""
    ia, ib = a.get("kpi", []), b.get("kpi", [])
    out["kpi"] = []
    if len(ia) != len(ib):
        diffs.append(f"{where} kpi：指標の数 a {len(ia)}、b {len(ib)}")
        out["sheet_note"].append(f"指標の数は{DIFF}（a {len(ia)}、b {len(ib)}）。KPI の行は書いていない")
        ia, ib = [], []
    for n, (x, y) in enumerate(zip(ia, ib), 1):
        rx, ry = kpi_rows(x), kpi_rows(y)
        if [(r["shu"], r["nendo"]) for r in rx] != [(r["shu"], r["nendo"]) for r in ry]:
            diffs.append(f"{where} 指標{n}：行が違う（a {len(rx)}、b {len(ry)}）")
            out["sheet_note"].append(f"指標{n} の行は{DIFF}。この指標の行は書いていない")
            out["kpi"].append(dict(shihyo="", rows=[]))
            continue
        shihyo, sn = x.get("shihyo", ""), []
        if x.get("shihyo") != y.get("shihyo"):
            diffs.append(f"{where} 指標{n} shihyo：a「{x.get('shihyo')}」 b「{y.get('shihyo')}」")
            sn = [dnote("shihyo", x.get("shihyo"), y.get("shihyo"))]
            shihyo = ""
        rows = []
        for r1, r2 in zip(rx, ry):
            r = dict(r1, note=list(sn))
            for c in ("mokuhyo", "jisseki", "tasseiritsu"):
                if r1[c] != r2[c]:
                    diffs.append(f"{where} 指標{n} {r1['nendo']} {c}：a「{r1[c]}」 b「{r2[c]}」")
                    r["note"].append(dnote(c, r1[c], r2[c]))
                    r[c] = ""
            rows.append(r)
        out["kpi"].append(dict(shihyo=shihyo, rows=rows))
    out["bun"] = {}
    for ran in RAN_ORDER:
        x, y = items(a, ran), items(b, ran)
        if x == y:
            out["bun"][ran] = [(v, "") for v in x]
        elif "".join(x) == "".join(y) and len(x) != len(y):
            note = f"項目の区切りは2人の読みで違う（a の {len(x)}、b の {len(y)}）。項目の数が多いほうを書いた"
            out["bun"][ran] = [(v, note) for v in (x if len(x) > len(y) else y)]
            split[ran] = note
        else:
            got = []
            for i in range(max(len(x), len(y))):
                u = x[i] if i < len(x) else ""
                v = y[i] if i < len(y) else ""
                if u == v:
                    got.append((u, ""))
                else:
                    diffs.append(f"{where} {ran} {i + 1}：a「{u[:30]}」 b「{v[:30]}」")
                    got.append(("", dnote("項目", u, v)))
            out["bun"][ran] = got
    return out, diffs, split


# ---- 起票 ----

def build(root, doc):
    pg = Pages(root, doc)
    yomi = load_yomi(root, doc)
    ty = load_tantou_yomi(root, doc)
    sheets, kpis, buns, tantous, diffs = [], [], [], [], []
    rep = dict(tantou2=[], tantou_ng=[], tantou_none=ty is None, tani_blank=[], tani_kakko=[], heads=[], split=[], kijun_apart=[],
               diffs=[])
    for page in sorted(yomi):
        a, b = yomi[page]
        m, d, split = merge(a, b, f"{doc} p.{page}")
        diffs += d
        rep["diffs"] += d
        rr = reread_sheet(pg, page, doc)
        notes = list(m["sheet_note"])
        if ty is not None:
            trs, tn, td = merge_tantou(ty["a"].get(page, []), ty["b"].get(page, []))
            if tn:
                notes.append(tn)
            for x in td:
                rep["diffs"].append(f"{doc} p.{page} 担当部署の{x}")
                rep["tantou_ng"].append((page, x))
            for n, (ji, note) in enumerate(trs or [], 1):
                tantous.append(dict(doc=doc, page=str(page), n=str(n), ji=ji, note=note))
            if trs and len(trs) > 1:
                rep["tantou2"].append((page, "・".join(f"「{j}」" for j, _ in trs)))
        hs = heads(pg, page)
        m["bun"] = combine(m["bun"], matome_head(hs, doc), f"{doc} p.{page}")
        hn = head_note(hs, doc)
        if hn:
            notes.append(hn)
            rep["heads"].append((page, hn))
        dn = dup_note([(ran, n, x) for ran in RAN_ORDER for n, (x, _) in enumerate(m["bun"][ran], 1)])
        if dn:
            notes.append(dn)
        sheets.append(dict(doc=doc, page=str(page), insatsu_page=rr["insatsu_page"], kihon_no=m["kihon_no"],
                           kihon=m["kihon"], no=m["no"], name=m["name"], houkou=m["houkou"],
                           tasseido=m["tasseido"], kekka=m["kekka"], note=join_note(*notes)))
        units = unit_tokens(pg, page)
        src = pg.flat2(page)
        for n, k in enumerate(m["kpi"], 1):
            kij = next((r["jisseki"] for r in k["rows"] if r["shu"] == "kijun"), "")
            for r in k["rows"]:
                note, tani = list(r["note"]), ""
                if r["shu"] == "kijun":
                    kn = kijun_note(r["jisseki"], src)
                    if kn:
                        note.append(kn)
                        rep["kijun_apart"].append((page, n, r["jisseki"]))
                if r["shu"] == "nendo" and is_report_year(r["nendo"], doc):
                    tani, tn = tani_of(kij, units)
                    if tn:
                        note.append(tn)
                        rep["tani_blank" if not tani else "tani_kakko"].append((page, n, k["shihyo"], tn))
                kpis.append(dict(doc=doc, page=str(page), no=m["no"], shihyo_n=str(n), shihyo=k["shihyo"],
                                 shu=r["shu"], nendo=r["nendo"], mokuhyo=r["mokuhyo"], jisseki=r["jisseki"],
                                 tasseiritsu=r["tasseiritsu"], tani=tani, note=join_note(*note)))
        for ran in RAN_ORDER:
            for n, (line, note) in enumerate(m["bun"][ran], 1):
                buns.append(dict(doc=doc, page=str(page), no=m["no"], ran=ran, n=str(n), line=line, note=note))
            if ran in split:
                rep["split"].append((page, ran, split[ran]))
    return sheets, kpis, buns, tantous, diffs, rep


def keep_human(rows, old_rows, keys, cols, decided=()):
    """道具が値を出せなかった列（空）に、既存の行の人が書いた値があれば保つ（13.9）。
    decided の列は、2人の読みが違って空にした列で、既存の行の note の「人が画像で決めた：」に挙がっているときだけ保つ（13.17）。"""
    kept = []
    old = {tuple(r.get(k, "") for k in keys): r for r in old_rows}
    for r in rows:
        o = old.get(tuple(r[k] for k in keys))
        if not o:
            continue
        for c in cols:
            if not r[c] and o.get(c):
                r[c] = o[c]
                kept.append("/".join(r[k] for k in keys) + " " + c)
        hc, dc = human_cols(o.get("note", "")), diff_cols(r["note"])
        for c in decided:
            if not r[c] and o.get(c) and c in hc and c in dc:
                r[c] = o[c]
                kept.append("/".join(r[k] for k in keys) + " " + c)
        hp = [x for x in o.get("note", "").split("。") if x.startswith("人が")]
        if hp:
            r["note"] = join_note(r["note"], *hp)
    return kept


def load_old_sheet(root):
    """既存の senryaku-sheet。列 tantou のある前の形（2026-11-29 まで）でも読む（人が書いた値を保つため）。"""
    path = os.path.join(struct_dir(root), "senryaku-sheet.tsv")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        head = f.readline().rstrip("\n").split("\t")
    return htd.read_tsv(path, OLD_SHEET_COLS if head == OLD_SHEET_COLS else SHEET_COLS)


def keep_human_count(T, old_T, S):
    """欄の数が2人の読みで違って行を書かないシートで、既存の欄の行のどれにも「人が画像で決めた：ji」があれば保つ（13.17）。"""
    kept = []
    have = {(r["doc"], r["page"]) for r in T}
    for s in S:
        k = (s["doc"], s["page"])
        if COUNT_DIFF not in s["note"] or k in have:
            continue
        olds = [r for r in old_T if (r["doc"], r["page"]) == k]
        if olds and all("ji" in human_cols(r["note"]) for r in olds):
            T.extend(dict(r) for r in olds)
            kept.append(f"{k[0]}/{k[1]} 担当部署の欄 {len(olds)}")
    T.sort(key=lambda r: (r["doc"], int(r["page"]), int(r["n"])))
    return kept


OLD_KPI_COLS = ["doc", "page", "no", "shihyo_n", "shihyo", "nendo", "mokuhyo", "jisseki", "tasseiritsu", "tani", "note"]


def load_old_kpi(root):
    """既存の senryaku-kpi。列 shu の無い前の形（2026-11-28 の令和7年度）なら、基準値の行を kijun、
    ほかを nendo として読む（人が書いた値を保つため）。"""
    path = os.path.join(struct_dir(root), "senryaku-kpi.tsv")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        head = f.readline().rstrip("\n").split("\t")
    if head != OLD_KPI_COLS:
        return kozo.load_table(root, "senryaku-kpi")
    rows = htd.read_tsv(path, OLD_KPI_COLS)
    for r in rows:
        r["shu"] = "kijun" if r["nendo"].startswith("基準値") else "nendo"
    return rows


def kian(root=ROOT, out=print):
    docs = yomi_docs(root)
    if not docs:
        raise Stop("data/struct/yomi/senryaku/ に読みが無い")
    S, K, B, T, D, reps = [], [], [], [], [], {}
    for doc in docs:
        s, k, b, t, d, rep = build(root, doc)
        S += s
        K += k
        B += b
        T += t
        D += d
        reps[doc] = rep
    kept = keep_human(S, load_old_sheet(root), ("doc", "page"), ["insatsu_page"],
                      ["kihon_no", "kihon", "no", "name", "houkou", "tasseido", "kekka"])
    kept += keep_human(K, load_old_kpi(root), ("doc", "page", "shihyo_n", "shu", "nendo"), ["tani"],
                       ["shihyo", "mokuhyo", "jisseki", "tasseiritsu"])
    kept += keep_human(B, kozo.load_table(root, "senryaku-bun"), ("doc", "page", "ran", "n"), [], ["line"])
    old_T = kozo.load_table(root, "senryaku-tantou")
    kept += keep_human(T, old_T, ("doc", "page", "n"), [], ["ji"])
    kept += keep_human_count(T, old_T, S)
    sd = struct_dir(root)
    write_table(os.path.join(sd, "senryaku-sheet.tsv"), SHEET_COLS, S)
    write_table(os.path.join(sd, "senryaku-kpi.tsv"), KPI_COLS, K)
    write_table(os.path.join(sd, "senryaku-bun.tsv"), BUN_COLS, B)
    write_table(os.path.join(sd, "senryaku-tantou.tsv"), TANTOU_COLS, T)
    out(f"senryaku-sheet {len(S)} 行、senryaku-kpi {len(K)} 行、senryaku-bun {len(B)} 行、senryaku-tantou {len(T)} 行")
    for doc, rep in reps.items():
        out(f"{doc}：シート {sum(1 for r in S if r['doc'] == doc)}、"
            f"指標 {len({(r['page'], r['shihyo_n']) for r in K if r['doc'] == doc})}、"
            f"KPI の行 {sum(1 for r in K if r['doc'] == doc)}、項目 {sum(1 for r in B if r['doc'] == doc)}")
        out(f"  2人の読みが違う値（書いていない）{len(rep['diffs'])}" + "".join(f"\n    {x}" for x in rep["diffs"]))
        if rep["tantou_none"]:
            out("  担当部署の欄の読み（tantou-a.tsv・tantou-b.tsv）が無い。担当部署の欄の行は書いていない")
        else:
            out(f"  担当部署の欄 {sum(1 for r in T if r['doc'] == doc)}、欄が2つ以上のシート {len(rep['tantou2'])}")
            out(f"  担当部署の欄で2人の読みが違うシート {len(rep['tantou_ng'])}" +
                "".join(f"\n    p.{p}：{w}" for p, w in rep["tantou_ng"]))
        ny = sum(1 for r in K if r["doc"] == doc and r["shu"] == "nendo" and is_report_year(r["nendo"], doc))
        out(f"  tani：報告書の年度の行 {ny}、書いた {ny - len(rep['tani_blank'])}、空 {len(rep['tani_blank'])}" +
            "".join(f"\n    p.{p} 指標{n}「{s}」：{w}" for p, n, s, w in rep["tani_blank"]))
        if rep["tani_kakko"]:
            out(f"  tani：括弧の字を除いて読んだ {len(rep['tani_kakko'])}" +
                "".join(f"\n    p.{p} 指標{n}「{s}」：{w}" for p, n, s, w in rep["tani_kakko"]))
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

def tid(r):
    return f"{r['doc']}/{r['page']}/{r['n']}"


def sid(r):
    return f"{r['doc']}/{r['page']}"


def kid(r):
    return f"{r['doc']}/{r['page']}/{r['shihyo_n']}/{r['shu']}/{r['nendo']}"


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

    def tantou_yomi(self, doc):
        k = ("t", doc)
        if k not in self.c:
            self.c[k] = load_tantou_yomi(self.root, doc) if os.path.isdir(yomi_dir(self.root, doc)) else None
        return self.c[k]

    def yomi(self, doc):
        k = ("y", doc)
        if k not in self.c:
            self.c[k] = load_yomi(self.root, doc) if os.path.isdir(yomi_dir(self.root, doc)) else {}
        return self.c[k]


def check(S, K, B, src, T=None):
    """段1（と KPI・担当部署の欄の段2）。行ごとに {fails:[(列, 理由)], agree}、シートごとに {pts, why}。
    T（担当部署の欄の行）を渡さなければ、src の data/struct/senryaku-tantou.tsv を読む。"""
    if T is None:
        T = kozo.load_table(src.root, "senryaku-tantou")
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
    for r in T:
        st(tid(r))
    docs = sorted({r["doc"] for r in S + K + B + T})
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
        pages = sorted({int(r["page"]) for r in S + K + B + T if r["doc"] == doc})
        ty = src.tantou_yomi(doc)
        for page in pages:
            sp = sheet_pts.setdefault((doc, page), dict(pts=0, why=[], nshihyo=0, tantou2=False, heads=False))
            srow = next((r for r in srows if r["page"] == str(page)), None)
            krows = [r for r in K if r["doc"] == doc and r["page"] == str(page)]
            brows = [r for r in B if r["doc"] == doc and r["page"] == str(page)]
            trows = sorted([r for r in T if r["doc"] == doc and r["page"] == str(page)], key=lambda r: int(r["n"]))
            src2 = pg.flat2(page)
            srcl = pg.flat_left(page)
            y = yomi.get(page)
            merged = None
            hs = heads(pg, page)
            mh = matome_head(hs, doc)
            if y:
                merged, d, _ = merge(y[0], y[1], "")
                merged["bun"] = combine(merged["bun"], mh, f"{doc} p.{page}")
            if srow is None:
                for r in krows + brows:
                    st(kid(r) if r in krows else bid(r))["fails"].append(("page", "シートの行が無い"))
                for r in trows:
                    st(tid(r))["fails"].append(("page", "シートの行が無い"))
                continue
            s = st(sid(srow))
            # (1) 読み直し
            if diff_open(srow):
                s["fails"].append(("note", DIFF))
            shc = human_cols(srow["note"])
            rr = reread_sheet(pg, page, doc)
            for c in ("kihon_no", "kihon", "no", "name", "houkou", "tasseido", "kekka", "insatsu_page"):
                if rr[c] is None:
                    s["fails"].append((c, "text_raw から読み直せない"))
                elif srow[c] != rr[c]:
                    s["fails"].append((c, f"text_raw から読み直した値「{rr[c]}」と違う"))
            # (6) 担当部署の欄
            check_tantou(s, srow, trows, ty, page, pg, src2, st, sp)
            hn = head_note(hs, doc)
            if hn:
                sp["heads"] = True
                if hn.split("。")[0] not in srow["note"]:
                    s["fails"].append(("note", f"見出しの注が無い（{hn}）"))
            # (5) 読みとの照合（シート）
            if merged is None:
                s["fails"].append(("doc", "2人の読みが無い"))
            else:
                for c in ("kihon_no", "kihon", "no", "name", "houkou", "tasseido", "kekka"):
                    if c in shc and merged[c] == "":
                        continue
                    if srow[c] != merged[c]:
                        s["fails"].append((c, f"読みの値「{merged[c]}」と違う"))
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
            moku_sig = None
            for n, rs in ind.items():
                # (4) 行の形
                if rs[0]["shu"] != "kijun" or sum(1 for r in rs if r["shu"] == "kijun") != 1:
                    for r in rs:
                        st(kid(r))["fails"].append(("shu", "基準値の行が先頭に1つだけでない"))
                order = [SHU.index(r["shu"]) if r["shu"] in SHU else -1 for r in rs]
                if -1 in order or order != sorted(order):
                    for r in rs:
                        st(kid(r))["fails"].append(("shu", "行の種類の並びが決まりと違う"))
                yrs = sorted([r["nendo"] for r in rs if r["shu"] == "nendo"])
                if yrs != sorted(labels):
                    for r in rs:
                        st(kid(r))["fails"].append(("nendo", f"年度の行 {len(yrs)} が text_raw の年度の字 {len(labels)} と合わない"))
                sig = [(r["shu"], r["nendo"]) for r in rs if r["shu"] in ("mokuhyochi", "mokuhyochi_shita")]
                if moku_sig is not None and sig != moku_sig:
                    for r in rs:
                        st(kid(r))["fails"].append(("nendo", "目標値の行が、ほかの指標と違う"))
                moku_sig = sig if moku_sig is None else moku_sig
                for r in rs:
                    if r["shu"] in ("mokuhyochi", "mokuhyochi_shita") and flat(r["nendo"]) not in srcl:
                        st(kid(r))["fails"].append(("nendo", "目標値の行の見出しが左のページの text_raw に無い"))
                kw = want_k[int(n) - 1] if merged and 0 < int(n) <= len(want_k) else None
                ka = kb = None
                if y and 0 < int(n) <= min(len(y[0].get("kpi", [])), len(y[1].get("kpi", []))):
                    ka, kb = y[0]["kpi"][int(n) - 1], y[1]["kpi"][int(n) - 1]
                if kw is not None and len(kw["rows"]) != len(rs):
                    for r in rs:
                        st(kid(r))["fails"].append(("nendo", f"行の数 {len(rs)} が読みの {len(kw['rows'])} と違う"))
                for i, r in enumerate(rs):
                    t = st(kid(r))
                    if diff_open(r):
                        t["fails"].append(("note", DIFF))
                    hc = human_cols(r["note"])
                    # (2) 字が在る
                    if flat(r["shihyo"]) not in src2:
                        t["fails"].append(("shihyo", "text_raw に無い"))
                    if flat(r["nendo"]) not in src2:
                        t["fails"].append(("nendo", "text_raw に無い"))
                    moku = r["shu"] in ("mokuhyochi", "mokuhyochi_shita")
                    for c in (() if moku else ("mokuhyo",)) + ("tasseiritsu",) + (() if r["shu"] == "kijun" else ("jisseki",)):
                        if r[c] and flat(r[c]) not in src2:
                            t["fails"].append((c, f"「{r[c]}」が text_raw に無い"))
                    if moku and r["mokuhyo"] and flat(r["mokuhyo"]) not in src2 and not kijun_note(r["mokuhyo"], src2):
                        t["fails"].append(("mokuhyo", f"目標値「{r['mokuhyo']}」が text_raw に無い"))
                    if r["shu"] == "kijun" and r["jisseki"] and flat(r["jisseki"]) not in src2:
                        if not kijun_note(r["jisseki"], src2):
                            t["fails"].append(("jisseki", f"基準値「{r['jisseki']}」が text_raw に無い"))
                        elif "基準値の数と単位が離れている" not in sp["why"]:
                            sp["why"].append("基準値の数と単位が離れている")
                    if r["shu"] == "nendo" and (not all(r[c] for c in ("mokuhyo", "jisseki", "tasseiritsu"))
                                  or not re.search(r"[0-9０-９]", r["mokuhyo"])):
                        if "測定しないか空の欄がある" not in sp["why"]:
                            sp["why"].append("測定しないか空の欄がある")
                    # tani
                    if r["shu"] == "nendo" and is_report_year(r["nendo"], r["doc"]):
                        tw, _ = tani_of(rs[0]["jisseki"], units)
                        if "tani" in hc and not tw and r["tani"]:
                            # 人が画像で決めた単位（13.17 の「人が決めた単位」）：字が text_raw に在ることを確かめる
                            if flat(r["tani"]) not in src2:
                                t["fails"].append(("tani", f"人が決めた単位「{r['tani']}」が text_raw に無い"))
                        elif r["tani"] != tw:
                            t["fails"].append(("tani", f"text_raw から読んだ単位「{tw}」と違う"))
                        if not r["tani"] and "tani が空の行がある" not in sp["why"]:
                            sp["why"].append("tani が空の行がある")
                    elif r["tani"]:
                        t["fails"].append(("tani", "報告書の年度の行でないのに単位がある"))
                    # (5) 読みとの照合と、段2（2人の読みが同じ）
                    if kw is not None and i < len(kw["rows"]):
                        w = kw["rows"][i]
                        if r["shihyo"] != kw["shihyo"] and not ("shihyo" in hc and kw["shihyo"] == ""):
                            t["fails"].append(("shihyo", "読みの値と違う"))
                        for c in ("shu", "nendo", "mokuhyo", "jisseki", "tasseiritsu"):
                            if c in hc and w[c] == "":
                                continue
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
            # (3) まとめた見出しの注の付いた項目は、2つの欄にあっても1つと数える
            allf = [flat(r["line"]) for r in brows if not (r["ran"] == "konnan" and RE_MATOME.search(r["note"]))]
            # まとめた見出しの注と、同じ欄に同じ字の項目の注（13.17 の段1 の細目）
            de = [r for r in brows if r["ran"] == "dekiteinai"]
            ko = [r for r in brows if r["ran"] == "konnan"]
            if mh:
                if [r["line"] for r in de] != [r["line"] for r in ko]:
                    for r in de + ko or [srow]:
                        st(bid(r) if r is not srow else sid(srow))["fails"].append(
                            ("line", "まとめた見出しのシートで dekiteinai と konnan の項目が同じでない"))
                for r in de + ko:
                    if MATOME.format(mh) not in r["note"]:
                        st(bid(r))["fails"].append(("note", "まとめた見出しの注が無い"))
            for r in brows:
                if (not mh or r["ran"] not in ("dekiteinai", "konnan")) and RE_MATOME.search(r["note"]):
                    st(bid(r))["fails"].append(("note", "まとめた見出しでないのに、まとめた見出しの注がある"))
            dn = dup_note([(r["ran"], int(r["n"]), r["line"]) for r in brows])
            if dn and dn not in srow["note"].split("。"):
                s["fails"].append(("note", f"同じ字の項目の注が無い（{dn}）"))
            if not dn and DUP in srow["note"]:
                s["fails"].append(("note", "同じ欄に同じ字の項目が無いのに、注がある"))
            for r in brows:
                t = st(bid(r))
                if diff_open(r):
                    t["fails"].append(("note", DIFF))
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
                for r, (x, _) in zip(rs, w):
                    if r["line"] != x and not ("line" in human_cols(r["note"]) and x == ""):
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


def check_tantou(s, srow, trows, ty, page, pg, src2, st, sp):
    """13.17 の段1 (6) と、担当部署の欄の段2（2人の読みが同じ）。"""
    sp["tantou2"] = len(trows) >= 2
    sp["ntantou"] = len(trows)
    if COUNT_DIFF in srow["note"] and not (trows and all("ji" in human_cols(r["note"]) for r in trows)):
        s["fails"].append(("tantou", COUNT_DIFF))
    if not trows:
        s["fails"].append(("tantou", "担当部署の欄の行が無い"))
        return
    ts = [st(tid(r)) for r in trows]
    for k, (r, t) in enumerate(zip(trows, ts), 1):
        if r["n"] != str(k):
            t["fails"].append(("n", "n が 1 から順でない"))
        if diff_open(r):
            t["fails"].append(("note", DIFF))
        if not r["ji"]:
            t["fails"].append(("ji", "空"))
        elif flat(r["ji"]) not in src2:
            t["fails"].append(("ji", f"「{r['ji']}」が text_raw に無い"))
    # (b) 2人の読みとの照合と段2
    if ty is None:
        for t in ts:
            t["fails"].append(("doc", "担当部署の欄の読みが無い"))
    else:
        xa, xb = ty["a"].get(page, []), ty["b"].get(page, [])
        human_all = all("ji" in human_cols(r["note"]) for r in trows)
        if len(xa) != len(xb) or len(trows) != len(xa):
            if not human_all:
                for t in ts:
                    t["fails"].append(("n", f"欄の数 {len(trows)} が読み（a {len(xa)}、b {len(xb)}）と違う"))
        else:
            for r, t, x, y in zip(trows, ts, xa, xb):
                w = x if x == y else ""
                if w == "" and "ji" in human_cols(r["note"]):
                    continue
                if r["ji"] != w:
                    t["fails"].append(("ji", f"読みの値「{w}」と違う"))
                if x == y:
                    t["agree"] = True
    # (c) 漏れの照らし合わせ
    joined = flat("".join(r["ji"] for r in trows))
    miss = [c for c in tantou_cands(pg, page) if flat(c) not in joined]
    if miss:
        for t in ts:
            t["fails"].append(("ji", "text_raw の担当部署の字「" + "」「".join(miss) + "」が、どの欄の字にも無い"))


def jiki_sheets(T, src):
    """欄の字に時期の字があるシート（13.17 の段4 (a)）。2人の読みが違って空にした欄は、どちらかの読みの字で見る。"""
    out = set()
    for r in T:
        if RE_JIKI.search(r["ji"]):
            out.add((r["doc"], int(r["page"])))
    for doc in {r["doc"] for r in T}:
        ty = src.tantou_yomi(doc)
        if not ty:
            continue
        for who in "ab":
            for page, xs in ty[who].items():
                if any(RE_JIKI.search(x) for x in xs):
                    out.add((doc, page))
    return out


RE_H4T_DONE = re.compile(H4T + " 欄が2つ以上")


def pick_tantou_h4(T, src, old_ledger):
    """担当部署の欄の H4 に当たるもの（13.17 の段4）。{(doc, page): 理由}。"""
    rows = {}
    for r in T:
        rows.setdefault((r["doc"], int(r["page"])), []).append(r)
    jiki = jiki_sheets(T, src)
    out = {k: "時期の字がある" for k in jiki}
    done = {}
    for o in old_ledger:
        if o["table"] == "senryaku-tantou" and o["reviewer"] and not o["reviewer"].startswith("auto:") \
                and RE_H4T_DONE.search(o["note"]):
            d, p, _ = o["row"].split("/")
            done[d] = (d, int(p))
    for doc in sorted({d for d, _ in rows}):
        if doc in done and done[doc] in rows:
            out.setdefault(done[doc], "欄が2つ以上")
            continue
        cands = [k for k, rs in rows.items() if k[0] == doc and len(rs) >= 2 and k not in jiki]
        if cands:
            out[sorted(cands, key=lambda k: (-len(rows[k]), k[1]))[0]] = "欄が2つ以上"
    for k in sorted(TANTOU_KAKUNIN):
        if k in rows or any((r["doc"], int(r["page"])) == k for r in T):
            out.setdefault(k, "列 tantou で要人確認だった")
    return out


def old_without_tantou(o):
    """前の台帳のシートの行（列 tantou がある）から、tantou を除いて作り直した key（13.17 の引き継ぎ）。無ければ None。"""
    cols = o["cols"].split(",")
    if o["table"] != "senryaku-sheet" or "tantou" not in cols:
        return None
    vals = o["value"].split("|")
    if len(vals) != len(cols):
        return None
    i = cols.index("tantou")
    cols, vals = cols[:i] + cols[i + 1:], vals[:i] + vals[i + 1:]
    return row_key(o["table"], o["row"], ",".join(cols), "|".join(vals), o["unit"], o["source"])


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


RE_H4_DONE = re.compile(r"(?:^|。)H4 (?:[0-9]+点|追加) ([^（。]+)")


def kept_h4(sheet_pts, old_ledger):
    """人の確認の印が付いた H4 のシート（13.17 の段4）。{(doc, page): (種類, 点, 理由)}。
    点と理由は、いまの難しさの点数（新しく「要人確認:H4」を付ける行に使う）。"""
    out = {}
    for r in old_ledger:
        if r["table"] != "senryaku-sheet" or not r["reviewer"] or r["reviewer"].startswith("auto:"):
            continue
        m = RE_H4_DONE.search(r["note"])
        if not m:
            continue
        doc, page = r["row"].split("/")
        sp = sheet_pts.get((doc, int(page)))
        if sp is None:
            continue
        out[(doc, int(page))] = (m.group(1).strip(), sp["pts"], sp["whys"])
    return out


def audit(S, K, B, res, sheet_pts, old_ledger, today=TODAY, T=(), h4t=None):
    h4t = h4t or {}
    h4 = pick_h4(sheet_pts)
    done = kept_h4(sheet_pts, old_ledger)
    for doc in {d for d, _ in done}:
        h4 = {k: v for k, v in h4.items() if k[0] != doc}
        h4.update({k: v for k, v in done.items() if k[0] == doc})
    old = {r["key"]: r for r in old_ledger}
    # 列 tantou をやめたときの引き継ぎ：人の印のある前のシートの行は、tantou を除いた key でも引く（13.17）
    for r in old_ledger:
        if r["reviewer"] and not r["reviewer"].startswith("auto:"):
            k = old_without_tantou(r)
            if k and k not in old:
                old[k] = r
    out = []
    stats = dict(pdftext=0, ai=0, ng=0)
    for table, rows, idf, cols in (("senryaku-sheet", S, sid, SHEET_AUDIT), ("senryaku-kpi", K, kid, KPI_AUDIT),
                                   ("senryaku-bun", B, bid, BUN_AUDIT), ("senryaku-tantou", T, tid, TANTOU_AUDIT)):
        for r in rows:
            s = res[idf(r)]
            value = "|".join(r[c] for c in cols)
            unit = r.get("tani", "") if table == "senryaku-kpi" else ""
            page = int(r["page"])
            source = f"{r['doc']} p.{page}-{page + 1}" if step_of(r["doc"]) == 2 else f"{r['doc']} p.{page}"
            key = row_key(table, idf(r), ",".join(cols), value, unit, source)
            good = not s["fails"]
            notes = []
            if table == "senryaku-tantou":
                if (r["doc"], page) in h4t:
                    notes.append(f"要人確認:{H4T} {h4t[(r['doc'], page)]}")
            elif (r["doc"], page) in h4:
                kind, pts, why = h4[(r["doc"], page)]
                notes.append(f"要人確認:H4 {pts}点 {kind}" + ("（" + "・".join(why) + "）" if why else ""))
            reviewer = "auto:pdftext"
            if not good:
                notes.insert(0, "要人確認:段1 " + "・".join(f"{c}：{m}" for c, m in s["fails"]))
            elif table == "senryaku-kpi" and r["tani"] and "tani" in human_cols(r["note"]):
                # 2人の読みに tani が無いので、人が画像で決めた単位は段2 で通さない（13.17）
                good = False
                notes.insert(0, "要人確認:段2 tani は人が画像で決めた値")
            elif table in ("senryaku-kpi", "senryaku-tantou"):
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
    S = load_old_sheet(root)
    K = kozo.load_table(root, "senryaku-kpi")
    B = kozo.load_table(root, "senryaku-bun")
    if not S:
        raise Stop("data/struct/senryaku-sheet.tsv が無い（先に senryaku-kian）")
    return S, K, B


def senryaku_check(root=ROOT, out=print, today=TODAY):
    S, K, B = load_all(root)
    T = kozo.load_table(root, "senryaku-tantou")
    src = Src(root)
    res, sp = check(S, K, B, src, T)
    path = os.path.join(struct_dir(root), "audit", "senryaku.tsv")
    old = htd.read_tsv(path, AUDIT_COLS) if os.path.exists(path) else []
    h4t = pick_tantou_h4(T, src, old)
    led, stats, h4 = audit(S, K, B, res, sp, old, today, T, h4t)
    # 施策検証結果一覧表の行（senryaku-ichiran）は、tools/kozo_senryaku_ichiran.py が書く。ここでは変えずに後ろに置く
    ichiran = [r for r in old if r["table"] == "senryaku-ichiran"]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_table(path, AUDIT_COLS, led + ichiran)
    out(f"台帳の行 {len(led)}：段1 で一致 {stats['pdftext']}（auto:pdftext）、段2 で一致 {stats['ai']}（auto:ai）、"
        f"要人確認:段1・段2 {stats['ng']}")
    for r in led:
        if r["note"].startswith("要人確認:段"):
            out(f"  {r['row']}\t{r['note']}")
    out(f"要人確認:H4 のシート {len(h4)}（行 {sum(1 for r in led if '要人確認:H4' in r['note'])}）")
    for (doc, page), (kind, pts, why) in sorted(h4.items()):
        out(f"  {doc}/{page}\t{kind}\t{pts}点\t{'・'.join(why)}")
    out(f"要人確認:{H4T} のシート {len(h4t)}（行 {sum(1 for r in led if '要人確認:' + H4T in r['note'])}）")
    for (doc, page), why in sorted(h4t.items()):
        out(f"  {doc}/{page}\t{why}\t欄 {sum(1 for r in T if r['doc'] == doc and r['page'] == str(page))}")
    out(f"台帳：{os.path.relpath(path, root)}。終了コード 0")
    return 0, res, led, stats


# ---- 段1 の道具の確かめ ----

MUTATIONS = ["取り組みの名前の字を変える", "担当部署の欄を抜く", "KPIの達成度を変える", "検証結果を変える",
             "印刷のページ番号を変える", "KPI の値を変える", "目標と実績を入れ替える", "単位を変える",
             "年度の行を抜く", "項目の字を変える", "項目を抜く", "目標値の行の値を変える", "まとめた見出しの注を消す",
             "担当部署の欄の字を変える"]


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
        T = kozo.load_table(data_root, "senryaku-tantou")
        src = Src(data_root)
        base, _ = check(S, K, B, src, T)
        total = [0] * len(MUTATIONS)
        found = [0] * len(MUTATIONS)
        missed = []
        cS = [r for r in S if not base[sid(r)]["fails"]]
        cK = [r for r in K if not base[kid(r)]["fails"]]
        cB = [r for r in B if not base[bid(r)]["fails"]]
        cT = [r for r in T if not base[tid(r)]["fails"]]

        def run(n, S2, K2, B2, targets, label, T2=None):
            total[n] += 1
            res, _ = check(S2, K2, B2, src, T if T2 is None else T2)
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
        multi = [r for r in cT if r["n"] != "1"]
        for r in spread(multi):
            T2 = [x for x in copy.deepcopy(T) if tid(x) != tid(r)]
            same = [tid(x) for x in T2 if (x["doc"], x["page"]) == (r["doc"], r["page"])] + [f"{r['doc']}/{r['page']}"]
            run(1, copy.deepcopy(S), copy.deepcopy(K), copy.deepcopy(B), same, tid(r), T2)
        for r in spread(cT):
            T2 = copy.deepcopy(T)
            x = T2[T.index(r)]
            x["ji"] = x["ji"][:-1] + ("館" if x["ji"][-1:] != "館" else "課")
            run(13, copy.deepcopy(S), copy.deepcopy(K), copy.deepcopy(B), [tid(r)], tid(r), T2)
        mut(2, "S", cS, sid, setc("tasseido", lambda v: "9" + v))
        mut(3, "S", cS, sid, setc("kekka", lambda v: "A" if v != "A" else "B"))
        mut(4, "S", cS, sid, setc("insatsu_page", lambda v: str(int(v) + 1) if v else "1"))
        mut(5, "K", [r for r in cK if re.search(r"[0-9]", r["jisseki"])], kid, setc("jisseki", lambda v: v + "9"))

        def swap(r):
            r["mokuhyo"], r["jisseki"] = r["jisseki"], r["mokuhyo"]
        mut(6, "K", [r for r in cK if r["shu"] == "nendo" and r["mokuhyo"] != r["jisseki"]], kid, swap)
        mut(7, "K", [r for r in cK if r["tani"]], kid, setc("tani", lambda v: v + "人"))
        for r in spread([r for r in cK if r["shu"] == "nendo"]):
            K2 = [x for x in copy.deepcopy(K) if kid(x) != kid(r)]
            same = [kid(x) for x in K2 if (x["doc"], x["page"], x["shihyo_n"]) == (r["doc"], r["page"], r["shihyo_n"])]
            run(8, copy.deepcopy(S), K2, copy.deepcopy(B), same, kid(r))
        mut(9, "B", cB, bid, setc("line", lambda v: v[:-1] + ("あ" if v[-1:] != "あ" else "い")))
        for r in spread(cB):
            B2 = [x for x in copy.deepcopy(B) if bid(x) != bid(r)]
            same = [bid(x) for x in B2 if (x["doc"], x["page"], x["ran"]) == (r["doc"], r["page"], r["ran"])]
            same.append(f"{r['doc']}/{r['page']}")
            run(10, copy.deepcopy(S), copy.deepcopy(K), B2, same, bid(r))
        mut(11, "K", [r for r in cK if r["shu"].startswith("mokuhyochi") and r["mokuhyo"]], kid,
            setc("mokuhyo", lambda v: "9" + v))
        mut(12, "B", [r for r in cB if RE_MATOME.search(r["note"])], bid,
            setc("note", lambda v: "。".join(x for x in v.split("。") if not RE_MATOME.search(x))))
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
        if len(argv) == 3 and argv[1] == "senryaku-tantou-yomi":
            return place_tantou_yomi(ROOT, argv[2])
    except Stop as e:
        print(f"止めた：{e}", file=sys.stderr)
        return 2
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
