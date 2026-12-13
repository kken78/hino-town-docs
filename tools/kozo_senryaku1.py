"""総合戦略（第1期）施策検証結果報告書の構造化（DOCS_SCHEMA.md §13.18・13.10）。標準ライブラリだけで動く。
tools/kozo.py から呼ぶ。

  python3 -B tools/kozo.py senryaku1-kian
        ページの画像の読み（data/struct/yomi/senryaku1/。読み手 a・b と、3人めの読み c）から、第1期の表
        （senryaku1-sheet・kpi・bun・tantou・ichiran・ichiran-comment・minaoshi）を起票する（tools/kozo_senryaku1_yomi.py）
  python3 -B tools/kozo.py senryaku1-check [<一覧の TSV>]
        表が読みから作り直した表と同じかを確かめ、形と検算、原典の文字の層を使える2冊（平成27年度・令和2年度）では
        原典の文字（data/text_raw/）からの値との照らし合わせをし（段1）、照合（報告書どうし、シートの検証結果、
        ①と達成率、達成率の検算、目標値の行）をし、検収の台帳 data/struct/audit/senryaku1.tsv を書く。
        一覧の TSV を指定すると、表に入れなかった所・2人の読みが違う所・段1 で合わない行・照合の違いを、そのファイルに書く
  python3 -B tools/kozo.py senryaku1-selftest
        段1 の道具に、誤りを入れた表を読ませて、誤りを見つけることを確かめる

原典の文字（text_raw）から表を起こす関数（build_sheet・build_ichiran・build_text）は、段1 の照らし合わせに使う。
第2期の表（senryaku-*.tsv）と検収の台帳 audit/senryaku.tsv は読まず、変えない。
"""
import copy
import os
import re
import sys
import unicodedata
from decimal import Decimal, ROUND_HALF_UP

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import htd  # noqa: E402
import kozo  # noqa: E402
import kozo_senryaku1_yomi as Y  # noqa: E402
from kozo import Stop, join_note, row_key, write_table, struct_dir, AUDIT_COLS  # noqa: E402

ROOT = htd.ROOT
TODAY = kozo.TODAY

# ---- 表と列（13.18） ----
SHEET_COLS = ["doc", "page", "sheet_page", "insatsu_page", "kihon_no", "kihon", "no", "name", "nendo", "shihyo_su",
              "kekka", "note"]
KPI_COLS = ["doc", "page", "no", "shihyo_n", "shihyo", "shu", "nendo", "mokuhyo", "jisseki", "tasseiritsu",
            "mokuhyo_ji", "jisseki_ji", "tasseiritsu_ji", "tani", "kazoe", "note"]
BUN_COLS = ["doc", "page", "no", "ran", "n", "line", "note"]
TANTOU_COLS = ["doc", "page", "n", "ji", "note"]
TEN = ["ten1", "ten2", "ten3", "ten4", "ten5"]
ICHIRAN_VAL = TEN + ["gokei", "ryo", "shitsu", "kekka"]
ICHIRAN_COLS = ["doc", "page", "kihon_no", "no", "nendo"] + ICHIRAN_VAL + ["note"]
COMMENT_COLS = ["doc", "page", "kihon_no", "no", "n", "line", "note"]
MINAOSHI_COLS = ["doc", "page", "no", "shihyo_n", "shihyo", "shu", "nendo", "riyu", "mae", "ato", "note"]
TABLES = {"senryaku1-sheet": ("senryaku1-sheet.tsv", SHEET_COLS), "senryaku1-kpi": ("senryaku1-kpi.tsv", KPI_COLS),
          "senryaku1-bun": ("senryaku1-bun.tsv", BUN_COLS), "senryaku1-tantou": ("senryaku1-tantou.tsv", TANTOU_COLS),
          "senryaku1-ichiran": ("senryaku1-ichiran.tsv", ICHIRAN_COLS),
          "senryaku1-ichiran-comment": ("senryaku1-ichiran-comment.tsv", COMMENT_COLS),
          "senryaku1-minaoshi": ("senryaku1-minaoshi.tsv", MINAOSHI_COLS)}
for _k, _v in TABLES.items():
    kozo.TABLES.setdefault(_k, _v)
AUDIT_FILE = "senryaku1.tsv"
SHOGO_COLS = ["kind", "doc", "page", "table", "row", "where", "note"]

# ---- 報告書（13.18 の「資料とページ」） ----
# シートの資料: 報告書の年度、シートのページの範囲、組み方
SHEET_DOCS = {"hyoka-h27-senryaku-kensho-2": dict(nendo="H27", pages=(2, 51), layout="h27"),
              "hyoka-r2-senryaku-kensho": dict(nendo="R2", pages=(35, 84), layout="r2")}
# 一覧表の資料: 報告書の年度、ページの範囲、年度の行（並びの順）、同じ報告書のシートの資料
ICHIRAN_DOCS = {"hyoka-h27-senryaku-kensho": dict(nendo="H27", pages=(25, 31), years=["H27"],
                                                  sheet="hyoka-h27-senryaku-kensho-2"),
                "hyoka-r2-senryaku-kensho": dict(nendo="R2", pages=(20, 33),
                                                 years=["H27", "H28", "H29", "H30", "R1", "R2"],
                                                 sheet="hyoka-r2-senryaku-kensho")}
# 基本目標の名前（令和2年度の報告書の目次 hyoka-r2-senryaku-kensho p.2 の字）と、施策の数
KIHON = {"1": "まちのたからで雇用を創る", "2": "出会いと発見で人の流れを作る",
         "3": "結婚・出産・子育ての希望をみんなで支えてかなえる",
         "4": "くらしやすい地域とつながり、安心して住み続けられるまちをつくる"}
N_SHISAKU = {"1": 10, "2": 11, "3": 15, "4": 14}
TITLE = "日野町くらし安心ひとづくり総合戦略施策検証シート"
ICHIRAN_TITLE = "施策検証結果一覧表"

# 欄（ran）。並びと、見出しの字
RAN = ["naiyo", "jokyo", "kongo", "seika", "dekiteinai", "konnan", "n4", "fumaete", "kadai", "n5", "comment"]
HEADS = {"実施していること": "seika", "実施できていないこと": "dekiteinai", "実施が困難なこと": "konnan",
         "基本目標、基本的方向を踏まえて": "fumaete", "今後の課題": "kadai"}
# 決まりの字と違う見出しを近い欄に入れる手がかり（13.18。当たったら note に原典の字を書く）
HEAD_NEAR = [("できていない", "dekiteinai"), ("困難", "konnan"), ("踏まえ", "fumaete"), ("課題", "kadai"),
             ("実施して", "seika")]
MARK_RAN = {"②": "jokyo", "施策 ②": "jokyo", "③": "kongo", "④": "n4", "⑤": "n5"}

LABELS_R2 = {"基本目標№", "基本目標", "基本的方向", "施策№", "施策内容", "指標名", "基準値", "（H26)", "担当部署", "達成率",
             "施策", "を踏まえて", "の状況", "①重要業績評価指標（ＫＰＩ）", "内部検証", "外部検証", "【取り組み状況】",
             "【今後の取り組み】", "⑥検証", "結果", "コメント", "目標", "実績"}
LABELS_H27 = {"基本目標№", "基本目標", "基本的方向", "施策№", "施策内容", "指標名", "基準値", "（H26)", "担当部署",
              "達成率 達成率 達成率", "【取り組み状況】 【今後の取り組み】", "⑥検証", "結果 コメント",
              "目標 実績 目標 実績 目標 実績", "①重要業績評価指標（ＫＰＩ） 内部検証 外部検証", "基本的方", "向を踏ま",
              "えての状", "況", "目標値"}

RE_YEAR = re.compile(r"^(H2[7-9]|H3[01]|R[12])$")
RE_NUM = re.compile(r"^(-|[0-9][0-9,]*(\.[0-9]+)?)$")
RE_RATE = re.compile(r"^[0-9]+\.[0-9]%$")
RE_HEAD = re.compile(r"^[《≪]?(.+?)[》≫]$")
RE_KEKKA = re.compile(r"^[SABCD]$")
RE_TANTOU = re.compile(r"^(\S{1,12}(課|館|室|局|センター|事務所)|関係課)$")
RE_UNIT = re.compile(r"^[^\s・。、0-9０-９《》≪≫【】①-⑥]{1,7}$")
RE_NOSHISAKU = re.compile(r"^([0-9]{1,2}) 施策(?: (.+))?$")
RE_PAGENO = re.compile(r"^[0-9]{1,3}$")
RE_KPITOK = re.compile(r"^(-|[0-9][0-9,]*(\.[0-9]+)?%?|H2[6-9]|H3[01]|（H31）|[^\s・。、0-9《》【】]{1,7})$")
RE_H27YR = re.compile(r"^(H2[7-9]|H3[01]|（H31）)(\s|$)")
RE_ICHI_NUM = re.compile(r"^[0-9]+(\.[0-9]+)?( [0-9]+(\.[0-9]+)?){5}$")
RE_ICHI_RYO = re.compile(r"^量[SABCD] [SABCD]$")
RE_SHITSU = re.compile(r"質[SABCD]")

ICHIRAN_NOTE_NENDO = "年度の列が無い（nendo は報告書の年度を補った）"
ICHIRAN_NOTE_SHITSU = "shitsu は text_raw で施策と結び付かない。書いていない"
NOTE_FOLD = "行の折り返しの改行を取った"


def flat(s):
    return re.sub(r"\s+", "", s)


def nfkc(s):
    return unicodedata.normalize("NFKC", s or "")


# ---- 原典の文字 ----

class Src:
    def __init__(self, root):
        self.root = root
        self.c = {}

    def pages(self, doc):
        if doc not in self.c:
            path = os.path.join(self.root, "data", "text_raw", doc + ".txt")
            if not os.path.exists(path):
                raise Stop(f"{path} が無い")
            with open(path, encoding="utf-8") as f:
                self.c[doc] = f.read().split("\f")
        return self.c[doc]

    def lines(self, doc, page):
        P = self.pages(doc)
        if not 1 <= page <= len(P):
            return []
        L = [x.strip() for x in P[page - 1].split("\n")]
        while L and L[-1] == "":
            L.pop()
        return L

    def flat(self, doc, page):
        return flat("\n".join(self.lines(doc, page)))


# ---- シートを読む ----

def longtext(x):
    return x is not None and (len(x) > 10 or x.startswith(("・", "○", "〇")))


def head_ran(x):
    """見出しの行なら (ran, 決まりの字と違えば原典の字)。見出しでなければ None。"""
    m = RE_HEAD.match(x)
    if not m:
        return None
    inner = m.group(1)
    if x[0] not in "《≪" and inner not in HEADS:
        return None
    if inner in HEADS:
        return HEADS[inner], ("" if x[0] in "《≪" else x)
    for w, ran in HEAD_NEAR:
        if w in inner:
            return ran, x
    return "?", x


def read_blocks(L, start, labels, layout):
    """シートのページの行を、欄の字・KPI の字・それ以外の行（loose）に分ける。"""
    o = dict(blocks={}, heads=[], kpi=[], loose=[], kekka=[])
    state = None
    prev = None   # KPI の字の並びの、前の字の種類（num・open）
    for k in range(start, len(L)):
        x = L[k]
        if x == "":
            continue
        nxt = L[k + 1] if k + 1 < len(L) else None
        if x in MARK_RAN:
            state = MARK_RAN[x]
            o["blocks"].setdefault(state, [])
            prev = None
            continue
        if layout == "h27" and RE_NOSHISAKU.match(x):
            state = None
            o["loose"].append(("text", x))
            prev = None
            continue
        h = head_ran(x)
        if h:
            state = h[0]
            o["heads"].append((x, h[0], h[1]))
            o["blocks"].setdefault(state, [])
            prev = None
            continue
        if RE_KEKKA.match(x):
            o["kekka"].append(x)
            state = "comment"
            o["blocks"].setdefault(state, [])
            prev = None
            continue
        if x in labels:
            state = None
            o["loose"].append(("label", x))
            prev = "num" if (layout == "h27" and x == "目標値") else None
            continue
        if RE_PAGENO.match(x) and (nxt is None or nxt == "施策" or (layout == "h27" and RE_NOSHISAKU.match(nxt or ""))
                                   or (layout == "r2" and longtext(nxt) and not RE_NUM.match(nxt))):
            state = None
            o["loose"].append(("digit", x))
            prev = None
            continue
        if layout == "r2":
            if RE_YEAR.match(x) or RE_RATE.match(x) or RE_NUM.match(x):
                state = None
                o["kpi"].append(x)
                prev = "num"
                continue
            if state is None and RE_UNIT.match(x) and prev in ("num", "open"):
                o["kpi"].append(x)
                prev = "open" if (x.count("（") + x.count("(") > x.count("）") + x.count(")")) else "unit"
                continue
        else:
            toks = x.split()
            is_kpi = bool(toks) and all(RE_KPITOK.match(t) for t in toks) and \
                any(re.match(r"^[0-9-]", t) or RE_H27YR.match(t) for t in toks)
            cont = prev == "num" and bool(re.fullmatch(r"[^\s・。、]{1,8}( \S+)*", x)) and len(x) < 40 and \
                bool(toks) and not RE_TANTOU.match(toks[0])
            if is_kpi or cont:
                state = None
                o["kpi"].append(x)
                prev = "num"
                continue
        prev = None
        if state is None:
            o["loose"].append(("text", x))
            continue
        o["blocks"][state].append(x)
    return o


def read_sheet(L, layout):
    """シート1枚（1ページ）の行から、欄・項目・KPI の字・担当部署を読む。読めない所は err に書く。"""
    o = dict(err=[], kijun=[], tantou=[], shihyo_lines=[], naiyo=[], name="", no="", kihon_no="", kihon="",
             insatsu_page="", stray=[])
    if layout == "r2":
        if not L or L[0] != "日野町くらし安心ひとづくり総合戦略" or "".join(L[1:8]) != "施策検証シート":
            o["err"].append("シートの題の行")
            return o
    elif not L or flat(L[0]) != TITLE:
        o["err"].append("シートの題の行")
        return o
    if "（H26)" not in L or "担当部署" not in L:
        o["err"].append("基準値と担当部署の見出しの行")
        return o
    i, j = L.index("（H26)"), L.index("担当部署")
    o["kijun"] = L[i + 1:j]
    o.update(read_blocks(L, j + 1, LABELS_R2 if layout == "r2" else LABELS_H27, layout))
    lo = o["loose"]
    used = set()

    def lab(name):
        return [n for n, (t, x) in enumerate(lo) if (t, x) == ("label", name)]

    if lo and lo[-1][0] == "digit":
        o["insatsu_page"] = lo[-1][1]
        used.add(len(lo) - 1)
    kn = [n for n, (t, x) in enumerate(lo) if t == "text" and x in KIHON.values()]
    if len(kn) != 1:
        o["err"].append(f"基本目標の名前の行が {len(kn)}")
    if layout == "r2":
        if len(kn) == 1:
            kn = kn[0]
            o["kihon"] = lo[kn][1]
            b = kn - 1
            while b >= 0 and lo[b][0] == "text":
                b -= 1
            if b < 0 or lo[b][0] != "digit":
                o["err"].append("基本目標№の行")
            else:
                o["kihon_no"] = lo[b][1]
                used |= set(range(b, kn + 1))
            n = kn + 1
            while n < len(lo) and lo[n][0] == "text" and lo[n][1][0] in "○〇":
                used.add(n)
                n += 1
            if not (n + 1 < len(lo) and lo[n][0] == "digit" and lo[n + 1] == ("label", "施策")):
                o["err"].append("施策№の行")
            else:
                o["no"] = lo[n][1]
                used |= {n, n + 1}
                n += 2
                if n < len(lo) and lo[n][0] == "text":
                    o["name"] = lo[n][1]
                    used.add(n)
                    n += 1
                while n < len(lo) and lo[n][0] == "text":
                    o["naiyo"].append(lo[n][1])
                    used.add(n)
                    n += 1
        ex, tr = lab("外部検証"), lab("【取り組み状況】")
        if len(ex) == 1 and len(tr) == 1 and ex[0] < tr[0]:
            for n in range(ex[0] + 1, tr[0]):
                if lo[n][0] == "text":
                    o["shihyo_lines"].append(lo[n][1])
                    used.add(n)
        co = lab("コメント")
        if len(co) == 1:
            n = co[0] + 1
            while n < len(lo) and lo[n][0] == "text" and RE_TANTOU.match(lo[n][1]):
                o["tantou"].append(lo[n][1])
                used.add(n)
                n += 1
    else:
        ns = [n for n, (t, x) in enumerate(lo) if t == "text" and RE_NOSHISAKU.match(x)]
        if len(ns) != 1 or ns[0] == 0 or lo[ns[0] - 1][0] != "digit":
            o["err"].append("施策№の行")
        else:
            n = ns[0]
            o["kihon_no"] = lo[n - 1][1]
            m = RE_NOSHISAKU.match(lo[n][1])
            o["no"], o["name"] = m.group(1), m.group(2) or ""
            if not o["name"]:
                o["noname"] = True
            used |= {n - 1, n}
            n += 1
            while n < len(lo) and lo[n][0] == "text":
                o["naiyo"].append(lo[n][1])
                used.add(n)
                n += 1
        if len(kn) == 1:
            o["kihon"] = lo[kn[0]][1]
            used.add(kn[0])
            n = kn[0] + 1
            while n < len(lo) and lo[n][0] == "text":   # 基本目標の文と基本的方向（持たない）
                used.add(n)
                n += 1
        co, mo = lab("結果 コメント"), lab("目標 実績 目標 実績 目標 実績")
        if len(co) == 1:
            n = co[0] + 1
            while n < len(lo) and lo[n][0] == "text" and all(RE_TANTOU.match(t) for t in lo[n][1].split()):
                o["tantou"] += lo[n][1].split()
                used.add(n)
                n += 1
        if len(mo) == 1:
            n = mo[0] + 1
            while n < len(lo) and lo[n][0] == "text":
                o["shihyo_lines"].append(lo[n][1])
                used.add(n)
                n += 1
    o["stray"] = [lo[n] for n in range(len(lo)) if n not in used and lo[n][0] != "label"]
    return o


# ---- KPI の字の並び ----

def tokens(lines):
    """KPI の字の行を字のかたまりにし、単位のかたまり（数でも年度でも率でもない字の続き）をつなぐ。
    [(種類, 字)]。種類は Y（年度）・M（目標値（H31））・N（数か「-」）・R（率）・U（単位）。"""
    raw = [t for x in lines for t in x.split()]
    out = []
    for t in raw:
        if RE_YEAR.match(t):
            out.append(["Y", t])
        elif t == "（H31）":
            out.append(["M", t])
        elif RE_RATE.match(t):
            out.append(["R", t])
        elif RE_NUM.match(t):
            out.append(["N", t])
        else:
            if out and out[-1][0] == "U":
                out[-1][1] += t
            else:
                out.append(["U", t])
    return [tuple(x) for x in out]


def kijun_values(lines):
    """基準値の欄の字（[(数, 単位)]）。数で始まらない字があれば None。"""
    tk = tokens(lines)
    out = []
    k = 0
    while k < len(tk):
        if tk[k][0] != "N" or k + 1 >= len(tk) or tk[k + 1][0] != "U":
            return None
        out.append((tk[k][1], tk[k + 1][1]))
        k += 2
    return out


def kpi_groups(lines):
    """指標1つの KPI の字を、年度ごとの組 {年度の字: [(種類, 字)…]} にする。決まりの形でなければ理由の字。"""
    tk = tokens(lines)
    groups = {}
    cur = None
    for t in tk:
        if t[0] in ("Y", "M"):
            if t[1] in groups:
                return f"年度の字「{t[1]}」が2回ある"
            cur = t[1]
            groups[cur] = []
        elif cur is None:
            return f"年度の字の前に「{t[1]}」がある"
        else:
            groups[cur].append(t)
    for y, g in groups.items():
        kinds = "".join(k for k, _ in g)
        if kinds not in ("NUNUR", "NU"):
            return f"{y} の字の並びが決まりの形でない（{' '.join(v for _, v in g)}）"
    return groups


def kazoe_of(shihyo, units):
    """累計か年度ごとかを、指標名と単位の字だけで決める（13.18。推し量らない）。"""
    ji = [shihyo] + list(units)
    has_r = [x for x in ji if "累計" in x]
    has_n = [x for x in ji if "年間" in x]
    if has_r and has_n:
        return "kimaranai", "字に「累計」と「年間」の両方がある"
    if has_r:
        return "ruikei", f"字「{has_r[0]}」"
    if has_n:
        return "nenkan", f"字「{has_n[0]}」"
    if any(u == "%" for u in units) or re.search(r"(率|割合)$", shihyo):
        return "wariai", "単位が「%」か、指標名が「率」「割合」で終わる"
    return "kimaranai", "字に「累計」「年間」が無い"


def rate_ok(mokuhyo, jisseki, rate):
    """達成率の検算（13.18）。実績÷目標×100 を小数1桁に四捨五入した値と同じか、100.0% で頭を打った値。
    目標が0のときは、実績も0なら目標と実績の入れ替えで変わらないので合うとする。"""
    try:
        t = Decimal(mokuhyo.replace(",", ""))
        a = Decimal(jisseki.replace(",", ""))
        r = Decimal(rate.rstrip("%"))
    except Exception:
        return False
    if t == 0:
        return a == 0
    v = (a / t * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return v == r or (r == Decimal("100.0") and v >= 100)


def rate_gyaku(mokuhyo, jisseki, rate):
    """減らすことを目標にする指標の達成率の検算（13.18）。合う求め方の名前の並び（合わなければ空）。
    gyaku：目標÷実績×100、sa：(目標×2−実績)÷目標×100。どちらも小数1桁に四捨五入し、100.0% で頭を打つ書き方は合うとする。
    実績が0で目標が0より大きいときの 目標÷実績 は、100 を超える値とみなす"""
    try:
        t = Decimal(mokuhyo.replace(",", ""))
        a = Decimal(jisseki.replace(",", ""))
        r = Decimal(rate.rstrip("%"))
    except Exception:
        return []

    def ok(v):
        return v is not None and (v.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP) == r or
                                  (r == Decimal("100.0") and v >= 100))
    out = []
    g = (t / a * 100) if a else (Decimal(0) if t == 0 else Decimal(10) ** 9)
    if ok(g):
        out.append("gyaku")
    if t and ok((t * 2 - a) / t * 100):
        out.append("sa")
    return out


RATE_SHIKI = {"gyaku": "目標÷実績×100", "sa": "(目標×2−実績)÷目標×100"}


def herasu_of(rows):
    """指標の行（1つのシートの1つの指標）から、減らすことを目標にする指標か。目標値の行（無ければ目標のある最後の年度の行）の
    目標が、基準値より小さいとき (True, 基準値, 目標)。決まらなければ (False, …)"""
    kj = next((x for x in rows if x["shu"] == "kijun"), None)
    last = next((x for x in rows if x["shu"] == "mokuhyochi" and x["mokuhyo"]), None) or \
        next((x for x in reversed(rows) if x["shu"] == "nendo" and x["mokuhyo"]), None)
    try:
        b = Decimal(kj["jisseki"].replace(",", ""))
        t = Decimal(last["mokuhyo"].replace(",", ""))
    except Exception:
        return False, "", ""
    return t < b, kj["jisseki"], last["mokuhyo"]


def ten1_of(rate):
    """第1期の報告書の「２．検証方法」の①の点（100% で10点、10%ごとに1点。h27 p.6、r2 p.5）。照合にだけ使う。"""
    r = Decimal(rate.rstrip("%"))
    if r >= 100:
        return 10
    return int(r // 10)


# ---- 項目 ----

def split_items(lines):
    """欄の行を項目にする。「・」か「■」で始まる行から新しい項目。折り返しの改行を取るだけで字を足さない。
    最初の「・」は付けない。"""
    items = []
    for x in lines:
        if x.startswith(("・", "■")) or not items:
            items.append(x[1:] if x.startswith("・") else x)
        else:
            items[-1] += x
    return [x for x in items if x != ""]


# ---- 起票 ----

def sheet_pages(src, doc):
    a, b = SHEET_DOCS[doc]["pages"]
    out = []
    for p in range(1, len(src.pages(doc)) + 1):
        L = src.lines(doc, p)
        if (L and flat(L[0]) == TITLE) or (len(L) > 8 and L[0] == "日野町くらし安心ひとづくり総合戦略"
                                          and "".join(L[1:8]) == "施策検証シート"):
            out.append(p)
    if out != list(range(a, b + 1)):
        raise Stop(f"{doc}：シートのページが {a}〜{b} でない（{out[:3]}… {len(out)}ページ）")
    return out


def build_sheet(src, doc, page):
    """シート1枚の行（シート、KPI、項目、担当部署）と、起こさなかった所。"""
    info = SHEET_DOCS[doc]
    L = src.lines(doc, page)
    o = read_sheet(L, info["layout"])
    notes = []
    if o["err"]:
        raise Stop(f"{doc} p.{page}：シートの形が読めない（{'・'.join(o['err'])}）")
    if o.get("noname"):
        notes.append("施策№の行に施策の名前の字が無い。name は書いていない")
    kij = kijun_values(o["kijun"])
    nshi = len(kij) if kij is not None else 0
    sheet = dict(doc=doc, page=str(page), insatsu_page=o["insatsu_page"], kihon_no=o["kihon_no"], kihon=o["kihon"],
                 no=o["no"], name=o["name"], shihyo_su=str(nshi) if kij is not None else "", kekka="", note="")
    if len(o["kekka"]) == 1:
        sheet["kekka"] = o["kekka"][0]
    else:
        notes.append(f"検証結果の字が {len(o['kekka'])}。書いていない")
    # 見出し
    bad_heads = [x for x, ran, diff in o["heads"] if diff]
    if bad_heads:
        notes.append("欄の見出しが決まりと違う：" + "・".join(f"「{x}」" for x in bad_heads))
    seen = {ran for _, ran, _ in o["heads"]}
    lack = [f"《{h}》" for h, ran in HEADS.items() if ran not in seen]
    if lack:
        notes.append("決まりの見出しが無い：" + "・".join(lack))
    if "?" in o["blocks"]:
        raise Stop(f"{doc} p.{page}：欄の決まらない見出しがある")
    # 項目
    bun = []
    blocks = dict(o["blocks"])
    blocks["naiyo"] = o["naiyo"]
    for ran in RAN:
        for n, line in enumerate(split_items(blocks.get(ran, [])), 1):
            bun.append(dict(doc=doc, page=str(page), no=o["no"], ran=ran, n=str(n), line=line, note=""))
    for ran in ("n4", "n5"):
        if any(b["ran"] == ran for b in bun):
            notes.append(f"{'④' if ran == 'n4' else '⑤'}の欄に見出しの無い字がある（ran {ran}）")
    # 担当部署
    tantou = [dict(doc=doc, page=str(page), n=str(n), ji=j, note="") for n, j in enumerate(o["tantou"], 1)]
    # KPI
    kpi = []
    mikaku = []
    yr_note = ""
    stray_kpi = [x for t, x in o["stray"]]
    if kij is None:
        notes.append("基準値の欄に数で始まらない字がある。KPI の行は書いていない")
        mikaku.append(("KPI の表", "基準値の欄に数で始まらない字がある（「" + "」「".join(o["kijun"]) + "」）"))
    elif nshi != 1:
        notes.append(f"指標が {nshi}。KPI の値の欄が text_raw の字の並びで決まらない。KPI の行は書いていない")
        mikaku.append(("KPI の表", f"指標が {nshi}（指標名の字「" + "」「".join(o["shihyo_lines"]) + "」）"))
    elif stray_kpi:
        notes.append("text_raw に、どの欄か決まらない字がある（「" + "」「".join(stray_kpi) +
                     "」）。KPI の行は書いていない")
        mikaku.append(("KPI の表", "どの欄か決まらない字（「" + "」「".join(stray_kpi) + "」）"))
    else:
        g = kpi_groups(o["kpi"])
        want = {"h27": ["（H31）", "H31", "H30", "H29", "H28", "H27"],
                "r2": ["R2", "R1", "H30", "H29", "H28", "H27"]}[info["layout"]]
        if isinstance(g, str):
            notes.append(f"KPI の表の字の並びが決まりの形でない（{g}）。KPI の行は書いていない")
            mikaku.append(("KPI の表", g))
        elif sorted(g) != sorted(want):
            notes.append(f"KPI の表の年度の字が決まりと違う（{'・'.join(g)}）。KPI の行は書いていない")
            mikaku.append(("KPI の表", "年度の字が決まりと違う（" + "・".join(g) + "）"))
        else:
            shihyo = "".join(o["shihyo_lines"])
            if len(o["shihyo_lines"]) != 1:
                yr_note = NOTE_FOLD if len(o["shihyo_lines"]) > 1 else "指標名の字が無い"
            units = [kij[0][1]] + [v for grp in g.values() for k, v in grp if k == "U"]
            kazoe, why = kazoe_of(shihyo, units)
            base = dict(doc=doc, page=str(page), no=o["no"], shihyo_n="1", shihyo=shihyo, kazoe=kazoe)
            kpi.append(dict(base, shu="kijun", nendo="基準値（H26)", mokuhyo="", jisseki=kij[0][0], tasseiritsu="",
                            tani=kij[0][1], note=join_note(yr_note, f"kazoe：{why}")))
            order = sorted(g, key=lambda y: ["（H31）", "H27", "H28", "H29", "H30", "H31", "R1", "R2"].index(y))
            for y in order:
                grp = g[y]
                vals = [v for k, v in grp if k == "N"]
                us = [v for k, v in grp if k == "U"]
                rate = [v for k, v in grp if k == "R"]
                note = ""
                if len(set(us)) > 1:
                    note = f"目標と実績の単位の字が違う（「{us[0]}」「{us[1]}」。tani は目標の単位）"
                row = dict(base, shu="mokuhyochi" if y == "（H31）" else "nendo",
                           nendo="目標値（H31）" if y == "（H31）" else y, mokuhyo=vals[0],
                           jisseki=vals[1] if len(vals) > 1 else "", tasseiritsu=rate[0] if rate else "",
                           tani=us[0], note=join_note(yr_note, note))
                kpi.append(row)
    sheet["note"] = join_note(*notes)
    return sheet, kpi, bun, tantou, mikaku


def ichiran_seq(src, doc, p):
    """一覧表の1ページの、点の行と、量的検証・検証結果の行の組の並び [(点の字, 区分の字)]。"""
    L = src.lines(doc, p)
    if ICHIRAN_TITLE not in flat("\n".join(L)):
        raise Stop(f"{doc} p.{p}：「{ICHIRAN_TITLE}」の字が無い")
    seq = []
    k = 0
    while k < len(L):
        if RE_ICHI_NUM.match(L[k]):
            if k + 1 >= len(L) or not RE_ICHI_RYO.match(L[k + 1]):
                raise Stop(f"{doc} p.{p}：点の行のあとに量的検証と検証結果の行が無い（{L[k]}）")
            seq.append((L[k].split(), L[k + 1].split()))
            k += 2
            continue
        if RE_ICHI_RYO.match(L[k]):
            raise Stop(f"{doc} p.{p}：点の行の無い量的検証の行（{L[k]}）")
        k += 1
    return seq


def build_ichiran(src, doc, sheets):
    """一覧表の行と、起こさなかった所。sheets は同じ報告書のシートの行（施策の並びと名前）。
    年度の行が1つの報告書（平成27年度）だけ書く。年度の行が2つ以上の報告書（令和2年度）は、年度の字が点の行と
    離れて出て、どの施策・年度の行か text_raw の字の並びで決まらないので、書かずにページごとに起こさなかった所とする。"""
    info = ICHIRAN_DOCS[doc]
    a, b = info["pages"]
    years = info["years"]
    pol = sorted(((r["kihon_no"], r["no"], r["name"]) for r in sheets if r["doc"] == info["sheet"]),
                 key=lambda x: (int(x[0]), int(x[1])))
    if len(pol) != 50:
        raise Stop(f"{doc}：同じ報告書のシートの施策が {len(pol)}（50 のはず）")
    rows, mikaku = [], []
    total = 0
    for p in range(a, b + 1):
        seq = ichiran_seq(src, doc, p)
        total += len(seq)
        if len(years) > 1:
            mikaku.append(dict(doc=doc, page=str(p), where="一覧表の点と区分の行",
                               note=f"点の行 {len(seq)}。年度の字（「Ｈ２７」など）と質的検証の字が点の行と離れて出て、"
                                    "どの施策・年度の行か決まらない"))
            continue
        here = pol[total - len(seq):total]
        fp = src.flat(doc, p)
        pos = [fp.find(flat(nm)) for _, _, nm in here]
        shitsu = {}
        if all(x >= 0 for x in pos) and pos == sorted(pos):
            for i, (kn, no, nm) in enumerate(here):
                seg = fp[pos[i]:pos[i + 1] if i + 1 < len(here) else len(fp)]
                got = RE_SHITSU.findall(seg)
                if len(got) == 1:
                    shitsu[(kn, no)] = got[0]
        for i, (kn, no, nm) in enumerate(here):
            nums, rk = seq[i]
            r = dict(doc=doc, page=str(p), kihon_no=kn, no=no, nendo=years[0],
                     ten1=nums[0], ten2=nums[1], ten3=nums[2], ten4=nums[3], ten5=nums[4], gokei=nums[5],
                     ryo=rk[0], shitsu=shitsu.get((kn, no), ""), kekka=rk[1], note="")
            r["note"] = join_note(ICHIRAN_NOTE_NENDO, "" if r["shitsu"] else ICHIRAN_NOTE_SHITSU)
            rows.append(r)
    if total != 50 * len(years):
        raise Stop(f"{doc}：一覧表の点の行が {total}（{50 * len(years)} のはず）")
    return rows, mikaku


def build_text(root):
    """原典の文字（text_raw）から読み直した表（平成27年度と令和2年度の報告書だけ）。段1 の照らし合わせに使う"""
    src = Src(root)
    S, K, B, T, M = [], [], [], [], []
    for doc in SHEET_DOCS:
        for p in sheet_pages(src, doc):
            s, k, b, t, m = build_sheet(src, doc, p)
            S.append(s)
            K += k
            B += b
            T += t
            M += [dict(doc=doc, page=str(p), where=w, note=n) for w, n in m]
    I = []
    for doc in ICHIRAN_DOCS:
        rows, mk = build_ichiran(src, doc, S)
        I += rows
        M += mk
    return S, K, B, T, I, M


# ---- 画像の読みからの起票（13.18 の「起票」） ----

C3_CNT = {}       # 最後の build_yomi で、c/c3.tsv の行を当てた数（kettei ごと）
C6_CNT = {}       # 最後の build_yomi で、c/c6.tsv の行を当てた数（kettei ごと）
C5_CNT = {}       # 最後の build_yomi で、c/c5.tsv の行を当てた数（kettei ごと）
F_HIKAKU = {}     # 最後の build_yomi で、表の字と読み手 f の字を比べた結果
GENTEN_CNT = {}   # 最後の build_yomi で、原典の文字の層を使える2冊の字の欄を原典の文字で引いた数（種類ごと）


def build_yomi(root):
    """読み（data/struct/yomi/senryaku1/）から7つの表を作る。返り値 ({表の名前: 行}, 一覧, 使わなかった c の行)"""
    T, L, unused = Y.build(root)
    GENTEN_CNT.clear()
    GENTEN_CNT.update(T.get("_genten", {}))
    C3_CNT.clear()
    C3_CNT.update(T.get("_c3", {}))
    C5_CNT.clear()
    C5_CNT.update(T.get("_c5", {}))
    C6_CNT.clear()
    C6_CNT.update(T.get("_c6", {}))
    F_HIKAKU.clear()
    if "_f" in T:
        F_HIKAKU.update(D=T["_f"][0], cnt=T["_f"][1], bad=T["_f"][2])
    out = {"senryaku1-sheet": T["sheet"], "senryaku1-kpi": T["kpi"], "senryaku1-bun": T["bun"],
           "senryaku1-tantou": T["tantou"], "senryaku1-ichiran": T["ichiran"],
           "senryaku1-ichiran-comment": T["comment"], "senryaku1-minaoshi": T["minaoshi"]}
    apply_kime_kakenai(root, out)
    apply_hito(root, out)
    return out, L, unused


KIME_KAKENAI = []   # 最後の build_yomi で、決まり zenkaku-hankaku で表の空の所に入れた字（行ごと）
RE_KAKENAI = re.compile(r"(?:([a-z_]+) は2人の読みが違う|2人の読みが、全角と半角か、空白か、「・」で違う)（[a-e]「(.*?)」、[a-e]「(.*?)」）。書いていない")


def apply_kime_kakenai(root, T):
    """決まり zenkaku-hankaku の続き（13.18 の段2）：2人の読みが字の幅だけ違って書いていない値に、同じ報告書のほかの所で多いほうの字
    （同じ数なら、同じ指標のほかの年度の行の同じ列の字で多いほう）を入れる。決まらなければ書かない"""
    KIME_KAKENAI.clear()
    if "zenkaku-hankaku" not in load_kime(root):
        return
    defcol = {"senryaku1-bun": "line", "senryaku1-ichiran-comment": "line", "senryaku1-tantou": "ji"}
    for name, rows in T.items():
        for r in rows:
            m = RE_KAKENAI.search(r.get("note", ""))
            if not m:
                continue
            col = m.group(1) or defcol.get(name)
            a, b = m.group(2), m.group(3)
            if not col or r.get(col, "") != "" or r.get(col + "_ji", "") != "" or not zenhan_dake(a, b) or len(a) != len(b):
                continue
            rep = REPORT_OF[r["doc"]]
            if name == "senryaku1-kpi" and col == "tani":
                texts = [x["tani"] for x in T["senryaku1-kpi"] if REPORT_OF[x["doc"]] == rep and x is not r and
                         not (x["doc"] == r["doc"] and x["page"] == r["page"] and x["shihyo_n"] == r["shihyo_n"])]
            else:
                texts = [x["line"] for x in T["senryaku1-bun"] if REPORT_OF[x["doc"]] == rep] + \
                        [x[c] for x in T["senryaku1-kpi"] if REPORT_OF[x["doc"]] == rep and x is not r
                         for c in ("mokuhyo_ji", "jisseki_ji", "tasseiritsu_ji") if x.get(c)]
            ji, kazu, how = [], [], "多いほう"
            for ca, cb in zip(a, b):
                if ca == cb:
                    ji.append(ca)
                    continue
                na, nb = sum(t.count(ca) for t in texts), sum(t.count(cb) for t in texts)
                if na == nb:
                    ji = None
                    break
                ji.append(ca if na > nb else cb)
                kazu.append(f"「{ca}」{na}・「{cb}」{nb}")
            if ji is None and name == "senryaku1-kpi":
                # 同じ指標のほかの年度の行の、同じ列の字
                vs = [x[col] for x in T["senryaku1-kpi"] if x["doc"] == r["doc"] and x["page"] == r["page"]
                      and x["shihyo_n"] == r["shihyo_n"] and x is not r and x.get(col) in (a, b)]
                if vs and vs.count(a) != vs.count(b):
                    ji = list(a if vs.count(a) > vs.count(b) else b)
                    kazu = [f"同じ指標のほかの年度の行「{a}」{vs.count(a)}・「{b}」{vs.count(b)}"]
                    how = "同じ指標のほかの年度の行で多いほう"
            if ji is None:
                continue
            ji = "".join(ji)
            put = col
            if name == "senryaku1-kpi" and col in ("mokuhyo", "jisseki", "tasseiritsu") and not Y.RE_NUMONLY.match(ji):
                put = col + "_ji"        # 数でない字は *_ji の列（13.18）
                if r.get(put, "") != "":
                    continue
            r[put] = ji
            msg = f"決まり zenkaku-hankaku：{col} は2人の読みが字の幅だけ違う（a「{a}」、b「{b}」）。同じ報告書のほかの所で多いほうの字「{ji}」にした（{'、'.join(kazu)}）" \
                if how == "多いほう" else f"決まり zenkaku-hankaku：{col} は2人の読みが字の幅だけ違う（a「{a}」、b「{b}」）。{how}の字「{ji}」にした（{'、'.join(kazu)}）"
            r["note"] = r["note"][:m.start()] + msg + r["note"][m.end():]
            KIME_KAKENAI.append((name, r["doc"], r["page"], col, a, b, ji, "、".join(kazu)))
    # 単位の字を入れた指標は、kazoe を決め直す（13.18。指標名と単位の字だけで決める。起票の道具と同じ決め方）
    for g in {(x[1], x[2]) for x in KIME_KAKENAI if x[0] == "senryaku1-kpi" and x[3] == "tani"}:
        for n in {r["shihyo_n"] for r in T["senryaku1-kpi"] if (r["doc"], r["page"]) == g}:
            rows = [r for r in T["senryaku1-kpi"] if (r["doc"], r["page"]) == g and r["shihyo_n"] == n]
            kz, why = Y.kazoe_of(rows[0]["shihyo"], [r["tani"] for r in rows if r["tani"]])
            for r in rows:
                r["kazoe"] = kz
            kj = next((r for r in rows if r["shu"] == "kijun"), rows[0])
            kj["note"] = re.sub(r"kazoe：[^。]*", f"kazoe：{why}", kj["note"]) if "kazoe：" in kj["note"] else \
                "。".join(v for v in (kj["note"], f"kazoe：{why}") if v)


# ---- 人が決めた字の表（13.18 の「人の確認」） ----

HITO_FILE = "hito.tsv"
HITO_COLS = ["table", "row", "col", "ji", "reviewer", "date", "memo"]


def hito_path(root):
    return os.path.join(Y.yomi_dir(root), HITO_FILE)


def load_hito(root):
    p = hito_path(root)
    return htd.read_tsv(p, HITO_COLS) if os.path.exists(p) else []


def apply_hito(root, T):
    """人が決めた字を、表のその行のその列に入れる。表に行か列が無ければ止める"""
    for i, h in enumerate(load_hito(root), 2):
        if h["table"] not in T:
            raise Stop(f"{HITO_FILE} の {i} 行：表 {h['table']} が無い")
        f = IDS[h["table"]]
        hit = [r for r in T[h["table"]] if f(r) == h["row"]]
        if len(hit) != 1 or h["col"] not in TABLES[h["table"]][1] or h["col"] in ("doc", "page", "note"):
            raise Stop(f"{HITO_FILE} の {i} 行：{h['table']} {h['row']} の列 {h['col']} に当てられない")
        r = hit[0]
        r[h["col"]] = h["ji"]
        mark = f"人が画像で決めた字（yomi/senryaku1/{HITO_FILE} の {i} 行）"
        r["note"] = (r["note"] + "。" if r.get("note") else "") + mark


def kian(root=ROOT, out=print):
    T, L, unused = build_yomi(root)
    d = struct_dir(root)
    for name, rows in T.items():
        fn, cols = TABLES[name]
        write_table(os.path.join(d, fn), cols, rows)
        out(f"{fn}：{len(rows)} 行")
    kinds = {}
    for x in L:
        kinds[x["kind"]] = kinds.get(x["kind"], 0) + 1
    out("表に入れなかった所：" + ("、".join(f"{k} {n}" for k, n in kinds.items()) or "0"))
    g = GENTEN_CNT
    out(f"原典の文字の層を使える2冊の字の欄：原典の文字と同じ {g.get('onaji', 0)}、原典の文字の字にした（全角と半角・空白・「・」だけの違い）"
        f" {g.get('haba', 0)}、2人の読みの違いを原典の文字で決めた {g.get('wakare-haba', 0) + g.get('wakare-chigau', 0)}、"
        f"2人の読みと原典の文字が違い原典の文字の字を採った {g.get('chigau', 0)}、原典の文字で引けない {g.get('kimaranai', 0)}")
    out("文字の層の無い4冊で、2人の読みが同じ所を画像で確かめた行（c/c3.tsv）：" +
        ("、".join(f"{k} {n}" for k, n in sorted(C3_CNT.items())) or "0"))
    out(f"2回めの読みの分かれた所と空白の決め方（c/c4.tsv）：当てた行 {len(Y.C4_USED)}")
    fd, fc, fb = F_HIKAKU.get("D", []), F_HIKAKU.get("cnt", {}), F_HIKAKU.get("bad", [])
    out(f"文字の層の無い4冊の、読み手 f の読みと表の字の違う所：{len(fd)}（全角と半角だけ {sum(1 for x in fd if x['haba'])}）、"
        f"比べられない所 {len(fb)}。画像で決めた行（c/c5.tsv）：" +
        ("、".join(f"{k} {n}" for k, n in sorted(C5_CNT.items())) or "0"))
    out("表に字の無かった項目を、読み手 f の読みと画像で決めた行（c/c6.tsv）：" +
        ("、".join(f"{k} {n}" for k, n in sorted(C6_CNT.items())) or "0"))
    out(f"決まり zenkaku-hankaku で、表の空の所に入れた字：{len(KIME_KAKENAI)} 行" +
        "".join(f"（{d} p.{p} {c}「{j}」：{k}）" for _, d, p, c, a, b, j, k in KIME_KAKENAI))
    out(f"3人めの読みのうち、表の値に当てなかった行：{len(unused)}（片方だけが読んだ欄、KPI の見直しの欄の形の違い、"
        "2人が同じ字を読んだ所の確かめなど）")
    return 0, dict(tables=T, ichiran=L, unused=unused)


# ---- 段1 の照合と検算 ----

def sid(r):
    return f"{r['doc']}/{r['page']}"


def kid(r):
    return f"{r['doc']}/{r['page']}/{r['shihyo_n']}/{r['shu']}/{r['nendo']}"


def bid(r):
    return f"{r['doc']}/{r['page']}/{r['ran']}/{r['n']}"


def tid(r):
    return f"{r['doc']}/{r['page']}/{r['n']}"


def iid(r):
    return f"{r['doc']}/{r['kihon_no']}-{r['no']}/{r['nendo']}"


def cid(r):
    return f"{r['doc']}/{r['kihon_no']}-{r['no']}/{r['n']}"


def mid(r):
    return f"{r['doc']}/{r['page']}/{r['shihyo_n']}/{r['shu']}/{r['nendo']}"


IDS = {"senryaku1-sheet": sid, "senryaku1-kpi": kid, "senryaku1-bun": bid, "senryaku1-tantou": tid,
       "senryaku1-ichiran": iid, "senryaku1-ichiran-comment": cid, "senryaku1-minaoshi": mid}
AUDIT_SPEC = [("senryaku1-sheet", ["insatsu_page", "kihon_no", "kihon", "no", "name", "nendo", "shihyo_su", "kekka"], None),
              ("senryaku1-kpi", ["shihyo", "shu", "nendo", "mokuhyo", "jisseki", "tasseiritsu", "mokuhyo_ji", "jisseki_ji",
                                 "tasseiritsu_ji", "tani", "kazoe"], "tani"),
              ("senryaku1-bun", ["line"], None),
              ("senryaku1-tantou", ["ji"], None),
              ("senryaku1-ichiran", ["nendo"] + ICHIRAN_VAL, None),
              ("senryaku1-ichiran-comment", ["line"], None),
              ("senryaku1-minaoshi", ["shihyo", "riyu", "mae", "ato"], None)]
TEXT_DOCS = set(SHEET_DOCS) | set(ICHIRAN_DOCS)   # 原典の文字の層を段1 に使える資料
REPORT_OF = {}
for _n, _info in Y.SHEET_SPANS.items():
    for _d, _a, _b in _info["spans"]:
        REPORT_OF[_d] = _n
for _n, (_d, _p, _y) in Y.ICHIRAN_SPANS.items():
    REPORT_OF[_d] = _n
REPORTS = list(Y.SHEET_SPANS)


def load_all(root):
    return {name: kozo.load_table(root, name) for name in TABLES}


RE_MATOME1 = re.compile(r"原典では、見出し「[^」]+」の下に、ひとまとめに書かれている")


def yomi_status(note):
    """行の note から、読みの状態。'empty'（2人の読みが違って書いていない値がある。起票の道具が「書いていない」と書く）、
    'c'（3人めの読みで決めた値がある）、'c5'（読み手 f の字と違う所を c/c5.tsv で画像の字にした値がある）、
    'c5-kimaranai'（読み手 f の字と違う所を画像で決められなかった）、'c6'（表に字の無かった項目を f の読みと画像で決め、
    2人の読みが同じ値にならない）、'genten'（原典の文字の層を使える2冊で、2人の読みがそろって原典の文字と違い、
    原典の文字の字を採った）、'ok'"""
    if "書いていない" in note:
        return "empty"
    if "3人めの読みで" in note or "2人とも読めなかった所" in note or "画像で確かめたが読めなかった" in note:
        return "c"
    if "c/c5.tsv" in note and ("（b。c/c5.tsv" in note or "（dochira-demo-nai。c/c5.tsv" in note):
        return "c5"
    if re.search(r"（(yomenai|miwakerarenai)。c/c5\.tsv の \d+ 行）。表の字のまま", note):
        return "c5-kimaranai"
    if "c/c6.tsv" in note and Y.C6_ONAJI not in note:
        return "c6"
    if "2人の読みと原典の文字が違う" in note:
        return "genten"
    return "ok"


def check(T, root):
    """段1。{(table, row): [理由]}（合わない所）と、照合の違い [(kind, table, row, where, note)]。"""
    fails = {}

    def fail(table, row, msg):
        fails.setdefault((table, row), []).append(msg)

    # (0) 起票との照合：表が、読みから作り直した表と同じ（手で書き換えた所を見つける）
    try:
        built, _, _ = build_yomi(root)
    except Exception as e:   # 読みが読めない
        raise Stop(f"読み（data/struct/yomi/senryaku1/）から表を作り直せない（{e}）")
    for name, f in IDS.items():
        cols = TABLES[name][1]
        bm = {f(r): r for r in built[name]}
        have = set()
        for r in T[name]:
            have.add(f(r))
            b = bm.get(f(r))
            if b is None:
                fail(name, f(r), "読みから作り直した表に、この行が無い")
                continue
            diff = [c for c in cols if r.get(c, "") != b.get(c, "")]
            if diff:
                fail(name, f(r), "読みから作り直した値と違う：" + "・".join(diff))
        for k in bm:
            if k not in have:
                fail(name, k, "読みから作り直した表にある行が、表に無い")
    S, K, B, TT, I = (T[n] for n in ("senryaku1-sheet", "senryaku1-kpi", "senryaku1-bun", "senryaku1-tantou",
                                       "senryaku1-ichiran"))
    src = Src(root)
    # (1) 形
    sheets = {(r["doc"], r["page"]): r for r in S}
    for rep in REPORTS:
        rs = [r for r in S if REPORT_OF.get(r["doc"]) == rep and r["page"] == r["sheet_page"]]
        for kn, n in N_SHISAKU.items():
            nos = [r["no"] for r in rs if r["kihon_no"] == kn]
            if nos != [str(i) for i in range(1, n + 1)]:
                for r in rs:
                    if r["kihon_no"] == kn:
                        fail("senryaku1-sheet", sid(r), f"基本目標{kn} の施策の番号が1〜{n} の順でない")
    names = {}
    for r in S:
        if r["kihon_no"] in KIHON and r["kihon"] and r["kihon"] != KIHON[r["kihon_no"]]:
            fail("senryaku1-sheet", sid(r), "基本目標の番号と名前が合わない")
        if r["kekka"] and not RE_KEKKA.match(r["kekka"]):
            fail("senryaku1-sheet", sid(r), "検証結果の字の形が決まりと違う")
        if r["name"]:
            names.setdefault((r["kihon_no"], r["no"]), set()).add(r["name"])
    # 担当部署の欄
    tcount = {}
    for r in TT:
        tcount[(r["doc"], r["page"])] = tcount.get((r["doc"], r["page"]), 0) + 1
    for s in S:
        if (s["doc"], s["page"]) not in tcount and "担当部署の欄の行は書いていない" not in s["note"]:
            fail("senryaku1-sheet", sid(s), "担当部署の欄の行が無い")
    # KPI：行の年度の並び、検算は照合へ
    per = {}
    for r in K:
        per.setdefault((r["doc"], r["page"], r["shihyo_n"]), []).append(r)
        if (r["doc"], r["page"]) not in sheets:
            fail("senryaku1-kpi", kid(r), "シートの表に、そのシートが無い")
        for c in ("mokuhyo", "jisseki"):
            if r[c] and not RE_NUM.match(r[c]):
                fail("senryaku1-kpi", kid(r), f"{c} が数の字でない")
        if r["tasseiritsu"] and not re.fullmatch(r"[0-9]+(\.[0-9]+)?%", r["tasseiritsu"]):
            fail("senryaku1-kpi", kid(r), "tasseiritsu が率の字でない")
        if r["kazoe"] not in ("ruikei", "nenkan", "wariai", "kimaranai"):
            fail("senryaku1-kpi", kid(r), "kazoe の値が決まりに無い")
    for (doc, page, n), rs in per.items():
        if [x["shu"] for x in rs] != sorted((x["shu"] for x in rs), key=["kijun", "nendo", "mokuhyochi"].index) or \
                sum(1 for x in rs if x["shu"] == "kijun") != 1:
            for r in rs:
                fail("senryaku1-kpi", kid(r), "指標の行の種類の並びが決まりと違う")
    # 一覧表
    for r in I:
        try:
            tot = sum(Decimal(r[c]) for c in TEN)
            if tot != Decimal(r["gokei"]):
                fail("senryaku1-ichiran", iid(r), f"gokei：①〜⑤の和 {tot} が合計 {r['gokei']} と違う")
        except Exception:
            if all(r[c] for c in TEN + ["gokei"]):
                fail("senryaku1-ichiran", iid(r), "点が数でない")
        if (r["ryo"] and not re.fullmatch(r"量[SABCD]", r["ryo"])) or (r["kekka"] and not RE_KEKKA.match(r["kekka"])) or \
                (r["shitsu"] and not re.fullmatch(r"質[SABCD]", r["shitsu"])):
            fail("senryaku1-ichiran", iid(r), "区分の字の形が決まりと違う")
    for rep, (doc, _pp, years) in Y.ICHIRAN_SPANS.items():
        rs = [r for r in I if r["doc"] == doc]
        pols = {}
        for r in rs:
            pols.setdefault((r["kihon_no"], r["no"]), []).append(r["nendo"])
        bad = [k for k, v in pols.items() if v != years]
        if len(pols) != 50 or bad:
            for r in rs:
                if len(pols) != 50 or (r["kihon_no"], r["no"]) in bad:
                    fail("senryaku1-ichiran", iid(r), "施策が50でないか、施策の年度の行がそろっていない")
    # (2) 原典の文字の層を使える資料（平成27年度と令和2年度の報告書）：原典の文字から読み直した値と照らす
    try:
        tS, tK, tB, tT, tI, _ = build_text(root)
    except Stop as e:
        tS, tK, tB, tT, tI = [], [], [], [], []
        for r in S:
            if r["doc"] in TEXT_DOCS:
                fail("senryaku1-sheet", sid(r), f"原典の文字から読み直せない（{e}）")
    ts = {sid(r): r for r in tS}
    for r in S:
        if r["doc"] not in TEXT_DOCS:
            continue
        t = ts.get(sid(r))
        if t is None:
            fail("senryaku1-sheet", sid(r), "原典の文字から読み直した表に、このシートが無い")
            continue
        diff = [c for c in ("insatsu_page", "kihon_no", "kihon", "no", "name", "kekka") if r[c] and t[c] and r[c] != t[c]]
        if diff:
            fail("senryaku1-sheet", sid(r), "原典の文字から読み直した値と違う：" + "・".join(diff))
        if r["shihyo_su"] and t["shihyo_su"] and r["shihyo_su"] != t["shihyo_su"]:
            fail("senryaku1-sheet", sid(r), f"指標の数 {r['shihyo_su']} が、原典の文字の基準値の欄の値の数 {t['shihyo_su']} と違う")
    tk = {}
    for r in tK:
        tk[(r["doc"], r["page"], r["shihyo_n"], r["shu"], "基準値（H26）" if r["shu"] == "kijun" else r["nendo"])] = r
    for r in K:
        if r["doc"] not in TEXT_DOCS:
            continue
        fp = src.flat(r["doc"], int(r["page"]))
        t = tk.get((r["doc"], r["page"], r["shihyo_n"], r["shu"], r["nendo"]))
        if t is not None:
            diff = [c for c in ("shihyo", "mokuhyo", "jisseki", "tasseiritsu") if r[c] != t[c]]
            if diff:
                fail("senryaku1-kpi", kid(r), "原典の文字から読み直した値と違う：" + "・".join(diff))
        else:
            for c in ("shihyo", "mokuhyo", "jisseki", "tasseiritsu", "mokuhyo_ji", "jisseki_ji", "tasseiritsu_ji"):
                if r[c] and flat(r[c]) not in fp:
                    fail("senryaku1-kpi", kid(r), f"{c} の字がページの原典の文字に無い")
    by_sheet = {}
    for r in B:
        by_sheet.setdefault((r["doc"], r["page"]), []).append(r)
    for key, rs in by_sheet.items():
        if key[0] not in TEXT_DOCS:
            continue
        fp = src.flat(key[0], int(key[1]))
        for r in rs:
            f = flat(r["line"])
            if not f:
                continue
            # まとめた見出しの項目は、原典に1回だけ書かれ、表では dekiteinai と konnan の両方にある（konnan のほうは数えない）
            need = sum(1 for x in rs if f in flat(x["line"]) and not (x["ran"] == "konnan" and RE_MATOME1.search(x["note"])))
            if fp.count(f) != need:
                fail("senryaku1-bun", bid(r), f"項目の字の原典の文字に現れる回数 {fp.count(f)} が {need} でない")
    for r in TT:
        if r["doc"] in TEXT_DOCS and r["ji"] and flat(r["ji"]) not in src.flat(r["doc"], int(r["page"])):
            fail("senryaku1-tantou", tid(r), "欄の字がページの原典の文字に無い")
    for r in T["senryaku1-ichiran-comment"]:
        if r["doc"] in TEXT_DOCS and r["line"] and flat(r["line"]) not in src.flat(r["doc"], int(r["page"])):
            fail("senryaku1-ichiran-comment", cid(r), "項目の字がページの原典の文字に無い")
    for r in I:
        if r["doc"] not in TEXT_DOCS or not r["page"]:
            continue
        L = src.lines(r["doc"], int(r["page"]))
        if all(r[c] for c in TEN + ["gokei"]) and " ".join(r[c] for c in TEN + ["gokei"]) not in L:
            fail("senryaku1-ichiran", iid(r), "①〜⑤と合計の並びがページの原典の文字の行に無い")
        if r["ryo"] and r["kekka"] and f"{r['ryo']} {r['kekka']}" not in L:
            fail("senryaku1-ichiran", iid(r), "量的検証と検証結果の並びがページの原典の文字の行に無い")
        if r["shitsu"] and r["shitsu"] not in RE_SHITSU.findall(src.flat(r["doc"], int(r["page"]))):
            fail("senryaku1-ichiran", iid(r), "質的検証の字がページの原典の文字に無い")
    ti = {iid(r): r for r in tI}
    for r in I:
        t = ti.get(iid(r))
        if t is not None:
            diff = [c for c in ICHIRAN_VAL if r[c] and t[c] and r[c] != t[c]]
            if diff:
                fail("senryaku1-ichiran", iid(r), "原典の文字から読み直した値と違う：" + "・".join(diff))
    return fails, shogo(T)


# ---- 照合（検収ではない。違いを見つけて一覧に出す） ----

def numeq(a, b):
    try:
        return Decimal(nfkc(a).replace(",", "").rstrip("%")) == Decimal(nfkc(b).replace(",", "").rstrip("%"))
    except Exception:
        return nfkc(a) == nfkc(b)


def report_sheet(S, rep, kihon_no, no):
    """報告書の、その施策のシートの行（2ページのシートは右のページ。報告書の年度の欄があるページ）"""
    rs = [r for r in S if REPORT_OF.get(r["doc"]) == rep and r["kihon_no"] == kihon_no and r["no"] == no]
    if not rs:
        return None
    return max(rs, key=lambda r: int(r["page"]))


def shogo(T):
    """[(kind, table, row, where, note)]。kind は a・b・c・r・m・k・kr・kt（13.18 の「照合」）と、
    違いではない rg（減らす指標の達成率の求め方と合う行）。"""
    S, K, I = T["senryaku1-sheet"], T["senryaku1-kpi"], T["senryaku1-ichiran"]
    out = []
    sheet_at = {(r["doc"], r["page"]): r for r in S}
    # (a) 一覧表の報告書の年度の行の検証結果と、シートの検証結果
    for r in I:
        rep = REPORT_OF.get(r["doc"])
        if r["nendo"] != rep or not r["kekka"]:
            continue
        s = report_sheet(S, rep, r["kihon_no"], r["no"])
        if s and s["kekka"] and s["kekka"] != r["kekka"]:
            out.append(("a", "senryaku1-ichiran", iid(r), f"{r['kihon_no']}-{r['no']} {r['nendo']}",
                        f"一覧表の検証結果「{r['kekka']}」、シート（{s['doc']} p.{s['page']}）の検証結果「{s['kekka']}」"))
            out.append(("a", "senryaku1-sheet", sid(s), f"{r['kihon_no']}-{r['no']} {r['nendo']}",
                        f"シートの検証結果「{s['kekka']}」、一覧表（{r['doc']} p.{r['page']}）の検証結果「{r['kekka']}」"))
    # (b) 報告書どうし：一覧表の同じ施策・同じ年度の行
    by = {}
    for r in I:
        by.setdefault((r["kihon_no"], r["no"], r["nendo"]), []).append(r)
    for k, rs in by.items():
        if len(rs) < 2:
            continue
        for c in ICHIRAN_VAL:
            vals = {nfkc(r[c]) for r in rs if r[c]}
            if len(vals) > 1:
                d = "、".join(f"{REPORT_OF[r['doc']]}の報告書「{r[c]}」" for r in rs if r[c])
                for r in rs:
                    out.append(("b", "senryaku1-ichiran", iid(r), f"{k[0]}-{k[1]} {k[2]}", f"{c}（{d}）"))
    # KPI を施策ごとに引く
    kp = {}
    for k in K:
        s = sheet_at.get((k["doc"], k["page"]))
        if s:
            kp.setdefault((REPORT_OF[k["doc"]], s["kihon_no"], s["no"]), []).append(k)
    # (c) ①と、シートの KPI の達成率に「２．検証方法」の点を当てたもの（指標が1つのシートだけ）
    for r in I:
        rep = REPORT_OF[r["doc"]]
        ks = [k for k in kp.get((rep, r["kihon_no"], r["no"]), []) if k["shu"] == "nendo" and k["nendo"] == r["nendo"]
              and k["tasseiritsu"]]
        if len({k["shihyo_n"] for k in kp.get((rep, r["kihon_no"], r["no"]), [])}) != 1 or len(ks) != 1 or not r["ten1"]:
            continue
        try:
            want = ten1_of(ks[0]["tasseiritsu"])
            if Decimal(r["ten1"]) != want:
                out.append(("c", "senryaku1-ichiran", iid(r), f"{r['kihon_no']}-{r['no']} {r['nendo']}",
                            f"①「{r['ten1']}」、シート（{ks[0]['doc']} p.{ks[0]['page']}）の達成率「{ks[0]['tasseiritsu']}」"
                            f"に検証方法の点を当てると {want}"))
        except Exception:
            pass
    # (r) 達成率の検算：実績÷目標×100 を小数1桁に四捨五入した値（100.0% で頭を打つ書き方を含む）と違う。
    # 減らすことを目標にする指標（herasu_of）で、減らす指標の求め方（rate_gyaku）と合う行は、違いではなく (rg) として注に書く
    shihyo_rows = {}
    for k in K:
        shihyo_rows.setdefault((k["doc"], k["page"], k["shihyo_n"]), []).append(k)
    for k in K:
        if k["shu"] != "kijun" and k["mokuhyo"] and k["jisseki"] and k["tasseiritsu"]:
            if not rate_ok(k["mokuhyo"], k["jisseki"], k["tasseiritsu"]):
                hr, kv, tv = herasu_of(shihyo_rows[(k["doc"], k["page"], k["shihyo_n"])])
                gy = rate_gyaku(k["mokuhyo"], k["jisseki"], k["tasseiritsu"]) if hr else []
                if gy:
                    out.append(("rg", "senryaku1-kpi", kid(k), f"p.{k['page']} 指標{k['shihyo_n']} {k['nendo']}",
                                f"減らすことを目標にする指標（目標値の目標「{tv}」が基準値「{kv}」より小さい）で、達成率「"
                                f"{k['tasseiritsu']}」は、{' か '.join(RATE_SHIKI[x] for x in gy)}（小数1桁に四捨五入。"
                                "100% を超えるときは 100.0%）と合う。報告書に求め方の説明は無い。数から当てた求め方"))
                    continue
                out.append(("r", "senryaku1-kpi", kid(k), f"p.{k['page']} 指標{k['shihyo_n']} {k['nendo']}",
                            f"達成率「{k['tasseiritsu']}」が、実績「{k['jisseki']}」÷目標「{k['mokuhyo']}」と合わない"))
    # (m) シートの中：最後の年度の行の目標と、目標値の行の目標
    pairs_m = {"目標値（H31）": "H31", "目標値（R2）": "R2"}
    per = {}
    for k in K:
        per.setdefault((k["doc"], k["page"], k["shihyo_n"]), {})[k["nendo"]] = k
    for key, d in per.items():
        for mh, y in pairs_m.items():
            a, b = d.get(mh), d.get(y)
            if a and b and a["mokuhyo"] and b["mokuhyo"] and not numeq(a["mokuhyo"], b["mokuhyo"]):
                for x in (a, b):
                    out.append(("m", "senryaku1-kpi", kid(x), f"p.{key[1]} 指標{key[2]}",
                                f"「{y}」の行の目標「{b['mokuhyo']}」と「{mh}」の行の目標「{a['mokuhyo']}」が違う"))
    # (k)・(kr)・(kt) 報告書どうし：KPI の同じ施策・同じ指標・同じ年度の値（平成31年度＝令和元年度）
    groups = {}
    for (rep, kn, no), ks in kp.items():
        for k in ks:
            y = "R1" if k["nendo"] == "H31" else k["nendo"]
            if k["shu"] == "mokuhyochi" or not k["shihyo"]:
                continue
            groups.setdefault((kn, no, k["shihyo"], y), []).append(k)
    for (kn, no, shihyo, y), ks in groups.items():
        if len({x["doc"] for x in ks}) < 2:
            continue
        cols = ["jisseki"] if y.startswith("基準値") else ["mokuhyo", "jisseki", "tasseiritsu"]
        parts = []
        kind = None
        for c in cols:
            vals = [x for x in ks if x[c]]
            if len({nfkc(x[c]).replace(",", "") for x in vals}) > 1 and \
                    any(not numeq(vals[0][c], x[c]) for x in vals[1:]):
                parts.append(f"{c}（" + "、".join(f"{REPORT_OF[x['doc']]}「{x[c]}」" for x in vals) + "）")
                if c == "tasseiritsu" and kind is None:
                    rs_ = [Decimal(x[c].rstrip("%")) for x in vals]
                    kind = "kr" if all(v == 100 or v > 100 for v in rs_) and any(v == 100 for v in rs_) else "k"
                else:
                    kind = "k"
        units = {nfkc(x["tani"]) for x in ks if x["tani"]}
        if not parts and len(units) > 1:
            kind = "kt"
            parts.append("単位の字（" + "、".join(f"{REPORT_OF[x['doc']]}「{x['tani']}」" for x in ks if x["tani"]) + "）")
        if parts:
            if kind == "kr" and len(parts) > 1:
                kind = "k"
            for x in ks:
                out.append((kind, "senryaku1-kpi", kid(x), f"{kn}-{no} {shihyo} {y}", "、".join(parts)))
    return out


# ---- 段4 の抜き取り（H4） ----

def pick_h4(S, B, TT):
    """報告書ごとにシートを3枚（13.18）。{(doc, sheet_page): 枠の種類}"""
    out = {}
    tc = {}
    for r in TT:
        tc[(r["doc"], r["page"])] = tc.get((r["doc"], r["page"]), 0) + 1
    for rep in REPORTS:
        rs = sorted((r for r in S if REPORT_OF.get(r["doc"]) == rep and r["page"] == r["sheet_page"]),
                    key=lambda r: (r["doc"], int(r["page"])))
        if not rs:
            continue
        first = next((r for r in rs if (r["kihon_no"], r["no"]) == ("1", "1")), rs[0])
        out[(first["doc"], first["page"])] = "基本目標1 の最初の施策"
        two = [r for r in rs if tc.get((r["doc"], r["page"]), 0) >= 2 and (r["doc"], r["page"]) not in out]
        if two:
            out[(two[0]["doc"], two[0]["page"])] = "担当部署の欄が2つ以上"
        allnote = {}
        for x in S:
            allnote.setdefault((x["doc"], x["sheet_page"]), []).append(x["note"])
        head = [r for r in rs if any("欄の見出しが決まりと違う" in n for n in allnote[(r["doc"], r["page"])])
                and (r["doc"], r["page"]) not in out]
        if head:
            out[(head[0]["doc"], head[0]["page"])] = "欄の見出しが決まりと違う"
        else:
            k4 = next((r for r in rs if (r["kihon_no"], r["no"]) == ("4", "1") and (r["doc"], r["page"]) not in out), None)
            if k4:
                out[(k4["doc"], k4["page"])] = "基本目標4 の最初の施策"
    return out


# ---- 検収の台帳 ----

# H4 の印を付ける表（担当部署の欄の行は 2026-12-13 に足した。13.18）
H4_TABLES = ("senryaku1-sheet", "senryaku1-kpi", "senryaku1-bun", "senryaku1-tantou")


KIME_FILE = "kime.tsv"
KIME_COLS = ["kime", "kimari", "kimeta", "hi", "konkyo"]
KIME_NAMES = {"zenkaku-hankaku"}


def load_kime(root):
    """決まりの表（yomi/senryaku1/kime.tsv。13.18 の段2）。{決まりの名前: 行}。知らない名前があれば止める"""
    p = os.path.join(Y.yomi_dir(root), KIME_FILE)
    if not os.path.exists(p):
        return {}
    import csv
    with open(p, encoding="utf-8", newline="") as fh:
        rd = csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE)
        if rd.fieldnames != KIME_COLS:
            raise Stop(f"{p} の列が違う：{rd.fieldnames}")
        out = {}
        for r in rd:
            if r["kime"] not in KIME_NAMES:
                raise Stop(f"{p} に知らない決まりの名前がある：{r['kime']}")
            out[r["kime"]] = r
    return out


def nfkc_ji(s):
    """字ごとに NFKC にした字（空白は残す）"""
    return "".join(unicodedata.normalize("NFKC", ch) if len(unicodedata.normalize("NFKC", ch)) == 1 else ch for ch in s or "")


def zenhan_dake(a, b, ji=""):
    """2つの読みの字と決めた字の違いが、全角か半角かだけか（決まり zenkaku-hankaku）"""
    xs = [a or "", b or ""] + ([ji] if ji else [])
    if any("〓" in x for x in xs) or len(set(xs)) < 2:
        return False
    return len({nfkc_ji(x) for x in xs}) == 1


def zenhan_c_rows(root):
    """3人めの読み（c/c1〜c6.tsv）の行のうち、全角か半角かだけの違いの行。{(ファイル, 行の番号)}（行の番号は見出しの行を1とする）"""
    import csv
    out = set()
    for f in ("c1", "c2", "c3", "c4", "c5", "c6"):
        p = os.path.join(Y.yomi_dir(root), "c", f + ".tsv")
        with open(p, encoding="utf-8", newline="") as fh:
            rd = list(csv.reader(fh, delimiter="\t", quoting=csv.QUOTE_NONE))
        h = rd[0]
        for i, x in enumerate(rd[1:]):
            d = dict(zip(h, x))
            for k in ("a", "b", "ji"):
                v = d.get(k, "")
                if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
                    d[k] = v[1:-1].replace('""', '"')
            if zenhan_dake(d.get("a", ""), d.get("b", ""), d.get("ji", "")):
                out.add((f, i + 2))
    return out


def audit(T, fails, sg, old_ledger, today=TODAY, root=ROOT):
    kime = load_kime(root)
    zenhan = zenhan_c_rows(root) if "zenkaku-hankaku" in kime else set()
    hito = {}
    for h in load_hito(root):
        hito[(h["table"], h["row"])] = h
    h4 = pick_h4(T["senryaku1-sheet"], T["senryaku1-bun"], T["senryaku1-tantou"])
    sheet_page = {(r["doc"], r["page"]): r["sheet_page"] for r in T["senryaku1-sheet"]}
    # 人の確認のある報告書の H4 は選び直さない（13.17 と同じ）
    done = {}
    for o in old_ledger:
        if o["reviewer"] and not o["reviewer"].startswith("auto:"):
            m = re.search(r"H4 ([^（。]+)", o["note"])
            if m and o["table"] in H4_TABLES:
                doc, page = o["row"].split("/")[:2]
                done[(doc, sheet_page.get((doc, page), page))] = m.group(1)
    for rep in {REPORT_OF.get(k[0]) for k in done}:
        h4 = {k: v for k, v in h4.items() if REPORT_OF.get(k[0]) != rep}
        h4.update({k: v for k, v in done.items() if REPORT_OF.get(k[0]) == rep})
    sgm, rgm = {}, {}
    for kind, table, row, where, note in sg:
        if kind == "rg":    # 違いではない（減らす指標の達成率の求め方）。要人確認にしない
            rgm.setdefault((table, row), []).append(f"達成率の求め方 (rg) {note}")
            continue
        sgm.setdefault((table, row), []).append(f"照合 ({kind}) {note}")
    old = {r["key"]: r for r in old_ledger}
    out = []
    stats = {}
    for table, cols, unit_col in AUDIT_SPEC:
        st = stats.setdefault(table, dict(ok=0, ng=0))
        f = IDS[table]
        for r in T[table]:
            row = f(r)
            value = "|".join(r.get(c, "") for c in cols)
            source = f"{r['doc']} p.{r['page']}"
            key = row_key(table, row, ",".join(cols), value, r.get(unit_col, "") if unit_col else "", source)
            notes = []
            good = True
            reviewer = "auto:ai"
            ys = yomi_status(r.get("note", ""))
            if (table, row) in fails:
                good = False
                reviewer = "auto:pdftext"
                notes.append("要人確認:段1 " + "・".join(fails[(table, row)]))
            if ys == "empty":
                good = False
                notes.append("要人確認:段2 2人の読みが違って書いていない値がある")
            elif ys == "c":
                good = False
                notes.append("要人確認:段2 3人めの読みで決めた値がある")
            elif ys == "genten":
                good = False
                notes.append("要人確認:段2 2人の読みと原典の文字が違う（原典の文字の字を採った）")
            elif ys == "c5":
                good = False
                notes.append("要人確認:段2 読み手 f の字と違う所を画像で決めた値がある")
            elif ys == "c5-kimaranai":
                good = False
                notes.append("要人確認:段2 読み手 f の字と違う所を画像で決められなかった（表の字のまま）")
            elif ys == "c6":
                good = False
                notes.append("要人確認:段2 表に字の無かった項目を、読み手 f の読みと画像で決めた")
            if "〓" in value:
                good = False
                notes.append("要人確認:段2 読めない字「〓」がある")
            if good and "決まり zenkaku-hankaku：" in r.get("note", ""):
                reviewer = "auto:kime"
            # 決まり zenkaku-hankaku：段2 の理由が、全角か半角かだけの違いの c の行だけによる行（13.18 の段2）
            refs = [(m.group(1), int(m.group(2))) for m in re.finditer(r"c/(c\d)\.tsv の (\d+) 行", r.get("note", ""))]
            if not good and zenhan and refs and ys in ("c", "c5", "c5-kimaranai", "c6") and (table, row) not in fails \
                    and "〓" not in value and all(x in zenhan for x in refs):
                good, reviewer = True, "auto:kime"
                notes = ["段1 原典の文字と照らした" if r["doc"] in TEXT_DOCS else "段1 は形と検算だけ（原典の文字の層を使えない）",
                         "決まり zenkaku-hankaku（yomi/senryaku1/kime.tsv）：全角か半角かだけの違いは人の確認の対象にしない（"
                         + "・".join(f"c/{f}.tsv の {g} 行" for f, g in sorted(set(refs))) + "）"]
            elif good:
                notes.append("段1 原典の文字と照らした" if r["doc"] in TEXT_DOCS else
                             "段1 は形と検算だけ（原典の文字の層を使えない）")
                fo = [x for x in ("name は f の読みとも同じ", "shihyo・tani は f の読みとも同じ", "f の読みとも同じ")
                      if x in r.get("note", "")]
                if fo:
                    notes.append(fo[0])
                if "全角か半角かは画像で見分けられない" in r.get("note", ""):
                    notes.append("全角か半角かは画像で見分けられない（c/c5.tsv。決まりの字にした）")
                if Y.C6_ONAJI in r.get("note", ""):
                    notes.append("表に字の無かった項目を、読み手 f の読みと画像で決めた（c/c6.tsv。2人の読みが同じ）")
                mk = re.search(r"決まり zenkaku-hankaku：[^。]*。[^。]*", r.get("note", ""))
                if mk:
                    notes.append(mk.group(0).replace("決まり zenkaku-hankaku：", "決まり zenkaku-hankaku（yomi/senryaku1/kime.tsv）："))
            if (table, row) in hito:
                h = hito[(table, row)]
                good, reviewer = True, h["reviewer"]
                notes = [f"人が確認：違う。画像の字にした（{h['date']}）", h.get("memo", "")]
            if (table, row) in rgm:
                notes.append("。".join(rgm[(table, row)]))
            if (table, row) in sgm:
                notes.append("要人確認:" + "。".join(sgm[(table, row)]))
            if table in H4_TABLES:
                pk = (r["doc"], sheet_page.get((r["doc"], r["page"]), r["page"]))
                if pk in h4:
                    notes.append(f"要人確認:H4 {h4[pk]}")
            new = dict(key=key, table=table, row=row, cols=",".join(cols), value=value,
                       unit=r.get(unit_col, "") if unit_col else "", source=source,
                       checked="✓" if good else "", reviewer=reviewer, date=today, note=join_note(*notes))
            if (table, row) in hito:
                new["date"] = hito[(table, row)]["date"]
            o = old.get(key)
            if o:
                if o["reviewer"] and not o["reviewer"].startswith("auto:"):
                    for c in ("checked", "reviewer", "date", "note"):
                        new[c] = o[c]
                elif o["checked"] == new["checked"] and o["reviewer"] == new["reviewer"] and o["note"] == new["note"]:
                    new["date"] = o["date"]
            out.append(new)
            st["ok" if new["checked"] == "✓" else "ng"] += 1
    return out, stats, h4


def ledger_path(root):
    return os.path.join(struct_dir(root), "audit", AUDIT_FILE)


def load_ledger(root):
    p = ledger_path(root)
    return htd.read_tsv(p, AUDIT_COLS) if os.path.exists(p) else []


def senryaku1_check(root=ROOT, out=print, today=TODAY, list_path=None):
    T = load_all(root)
    if not T["senryaku1-sheet"]:
        raise Stop("data/struct/senryaku1-sheet.tsv が無い（先に senryaku1-kian）")
    fails, sg = check(T, root)
    rows, stats, h4 = audit(T, fails, sg, load_ledger(root), today, root)
    write_table(ledger_path(root), AUDIT_COLS, rows)
    out(f"検収の台帳 data/struct/audit/{AUDIT_FILE}：{len(rows)} 行")
    for t, st in stats.items():
        out(f"  {t}：✓ {st['ok']}、checked が空 {st['ng']}")
    nf = {}
    for (t, _), v in fails.items():
        nf[t] = nf.get(t, 0) + 1
    out("段1 で合わない行：" + ("、".join(f"{t} {n}" for t, n in nf.items()) or "0"))
    for (t, row), v in sorted(fails.items())[:200]:
        out(f"  {t} {row}：{'・'.join(v)}")
    kinds = {}
    for x in sg:
        if x[0] != "rg":
            kinds[x[0]] = kinds.get(x[0], 0) + 1
    out("照合の違い（行）：" + ("、".join(f"({k}) {n}" for k, n in sorted(kinds.items())) or "0"))
    out(f"減らす指標の求め方と合う達成率 (rg)：{sum(1 for x in sg if x[0] == 'rg')} 行（違いではない。台帳の note に書く）")
    out("H4：" + "、".join(f"{d} p.{p}（{w}）" for (d, p), w in sorted(h4.items())))
    if list_path:
        _, L, unused = build_yomi(root)
        lst = []
        for x in L:
            lst.append(dict(kind=x["kind"], doc=x["doc"], page=x["page"], table="", row="", where=x["where"],
                            note=x["note"]))
        for name, f in IDS.items():
            for r in T[name]:
                if yomi_status(r.get("note", "")) == "empty":
                    lst.append(dict(kind="2人の読みが違って書いていない", doc=r["doc"], page=r["page"], table=name,
                                    row=f(r), where="", note=r["note"]))
                elif yomi_status(r.get("note", "")) == "c":
                    lst.append(dict(kind="3人めの読みで決めた", doc=r["doc"], page=r["page"], table=name, row=f(r),
                                    where="", note=r["note"]))
                elif yomi_status(r.get("note", "")) == "c6":
                    lst.append(dict(kind="表に字の無かった項目を f の読みと画像で決めた", doc=r["doc"], page=r["page"],
                                    table=name, row=f(r), where="", note=r["note"]))
                elif yomi_status(r.get("note", "")) in ("c5", "c5-kimaranai"):
                    lst.append(dict(kind="読み手 f の字と違う所を画像で決めた" if yomi_status(r["note"]) == "c5"
                                    else "読み手 f の字と違う所を画像で決められなかった", doc=r["doc"], page=r["page"],
                                    table=name, row=f(r), where="", note=r["note"]))
        for (t, row), v in sorted(fails.items()):
            doc, page = row.split("/")[:2]
            if t in ("senryaku1-ichiran", "senryaku1-ichiran-comment"):
                page = ""
            lst.append(dict(kind="段1 で合わない", doc=doc, page=page, table=t, row=row, where="", note="・".join(v)))
        for kind, table, row, where, note in sg:
            doc, page = row.split("/")[:2]
            if table == "senryaku1-ichiran":
                r = next(x for x in T[table] if iid(x) == row)
                page = r["page"]
            lst.append(dict(kind=f"照合 ({kind})", doc=doc, page=page, table=table, row=row, where=where, note=note))
        write_table(list_path, SHOGO_COLS, lst)
        out(f"一覧：{list_path}（{len(lst)} 行）")
    # 表が読みから作り直した表と違う（手で書き換えた、道具と表が合わない）ときは終了コード 1
    code = 1 if any("読みから作り直" in m for v in fails.values() for m in v) else 0
    out(f"終了コード {code}")
    return code, dict(fails=fails, shogo=sg, stats=stats, h4=h4, rows=rows)


# ---- selftest ----

MUTATIONS = ["施策の名前", "基本目標の番号", "検証結果", "印刷のページ番号", "KPI の目標", "KPI の実績", "KPI の目標と実績の入れ替え",
             "KPI の単位", "KPI の年度の行を抜く", "項目の字", "項目を抜く", "担当部署の欄の字", "一覧表の点", "一覧表の合計",
             "一覧表の量的検証", "一覧表の施策を抜く", "kazoe", "一覧表のコメント", "KPI の見直しの値"]


def spread(rows, n=6):
    if len(rows) <= n:
        return list(rows)
    step = len(rows) / n
    return [rows[int(i * step)] for i in range(n)]


def selftest(root=ROOT, out=print):
    """表に誤りを1つずつ入れ、段1 が見つけることを確かめる。誤りは、原典の文字の層を使える資料と使えない資料の両方に入れる"""
    T = load_all(root)
    if not T["senryaku1-sheet"]:
        raise Stop("data/struct/senryaku1-sheet.tsv が無い（先に senryaku1-kian）")
    base, _ = check(T, root)
    total = [0] * len(MUTATIONS)
    found = [0] * len(MUTATIONS)
    missed = []

    def run(n, T2, targets, label):
        total[n] += 1
        res, _ = check(T2, root)
        if any(k in res and k not in base for k in targets) or any(res.get(k) != base.get(k) for k in targets):
            found[n] += 1
        else:
            missed.append(f"{MUTATIONS[n]}：{label}")

    def mut(n, table, cands, f, fn):
        for r in spread(cands, 3):
            T2 = copy.deepcopy(T)
            i = T[table].index(r)
            fn(T2[table][i])
            run(n, T2, [(table, f(r))], f(r))

    S, K, B, TT, I, C, M = (T[n] for n in ("senryaku1-sheet", "senryaku1-kpi", "senryaku1-bun", "senryaku1-tantou",
                                             "senryaku1-ichiran", "senryaku1-ichiran-comment", "senryaku1-minaoshi"))

    def ok(table, rows, f):
        good = [r for r in rows if (table, f(r)) not in base]
        a = [r for r in good if r["doc"] in TEXT_DOCS]
        b = [r for r in good if r["doc"] not in TEXT_DOCS]
        return spread(a, 3) + spread(b, 3)
    okS = ok("senryaku1-sheet", S, sid)
    okK = ok("senryaku1-kpi", [r for r in K if r["mokuhyo"] and r["jisseki"] and r["shu"] == "nendo"
                               and r["mokuhyo"] != r["jisseki"]], kid)
    okB = ok("senryaku1-bun", [r for r in B if r["line"]], bid)
    okT = ok("senryaku1-tantou", [r for r in TT if r["ji"]], tid)
    okI = ok("senryaku1-ichiran", [r for r in I if r["ten2"]], iid)
    okC = ok("senryaku1-ichiran-comment", [r for r in C if r["line"]], cid)
    okM = ok("senryaku1-minaoshi", [r for r in M if r["mae"]], mid)

    def setc(c, fn):
        def f(r):
            r[c] = fn(r[c])
        return f

    def bumpnum(v):
        return str(Decimal(v.replace(",", "")) + 1)
    mut(0, "senryaku1-sheet", [r for r in okS if r["name"]], sid, setc("name", lambda v: v + "の推進"))
    mut(1, "senryaku1-sheet", [r for r in okS if r["kihon_no"]], sid, setc("kihon_no", lambda v: str(int(v) % 4 + 1)))
    mut(2, "senryaku1-sheet", okS, sid, setc("kekka", lambda v: "D" if v != "D" else "S"))
    mut(3, "senryaku1-sheet", okS, sid, setc("insatsu_page", lambda v: str(int(v or 0) + 1)))
    mut(4, "senryaku1-kpi", okK, kid, setc("mokuhyo", bumpnum))
    mut(5, "senryaku1-kpi", okK, kid, setc("jisseki", bumpnum))
    mut(6, "senryaku1-kpi", okK, kid, lambda r: r.update(mokuhyo=r["jisseki"], jisseki=r["mokuhyo"]))
    mut(7, "senryaku1-kpi", okK, kid, setc("tani", lambda v: v + "人"))
    for r in spread(okK, 3):
        T2 = copy.deepcopy(T)
        T2["senryaku1-kpi"] = [x for x in T2["senryaku1-kpi"] if kid(x) != kid(r)]
        run(8, T2, [("senryaku1-kpi", kid(r))], kid(r))
    mut(9, "senryaku1-bun", okB, bid, setc("line", lambda v: v[:-1] + "。" if not v.endswith("。") else v[:-1]))
    for r in spread(okB, 3):
        T2 = copy.deepcopy(T)
        T2["senryaku1-bun"] = [x for x in T2["senryaku1-bun"] if bid(x) != bid(r)]
        run(10, T2, [("senryaku1-bun", bid(r))], bid(r))
    mut(11, "senryaku1-tantou", okT, tid, setc("ji", lambda v: v.replace("課", "室")))
    mut(12, "senryaku1-ichiran", okI, iid, setc("ten2", bumpnum))
    mut(13, "senryaku1-ichiran", okI, iid, setc("gokei", bumpnum))
    mut(14, "senryaku1-ichiran", okI, iid, setc("ryo", lambda v: "量D" if v != "量D" else "量S"))
    for r in spread(okI, 3):
        T2 = copy.deepcopy(T)
        T2["senryaku1-ichiran"] = [x for x in T2["senryaku1-ichiran"]
                                   if (x["doc"], x["kihon_no"], x["no"]) != (r["doc"], r["kihon_no"], r["no"])]
        run(15, T2, [("senryaku1-ichiran", iid(r))], iid(r))
    mut(16, "senryaku1-kpi", okK, kid, setc("kazoe", lambda v: "ruikei" if v != "ruikei" else "nenkan"))
    mut(17, "senryaku1-ichiran-comment", okC, cid, setc("line", lambda v: v + "。"))
    mut(18, "senryaku1-minaoshi", okM, mid, setc("mae", lambda v: "1" + v))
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


def main(argv):
    try:
        if len(argv) == 2 and argv[1] == "senryaku1-kian":
            return kian()[0]
        if len(argv) in (2, 3) and argv[1] == "senryaku1-check":
            return senryaku1_check(list_path=argv[2] if len(argv) == 3 else None)[0]
        if len(argv) == 2 and argv[1] == "senryaku1-selftest":
            return selftest()
    except Stop as e:
        print(f"止めた：{e}", file=sys.stderr)
        return 2
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
