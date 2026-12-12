"""総合戦略（第1期）施策検証結果報告書の構造化（DOCS_SCHEMA.md §13.18・13.10）。標準ライブラリだけで動く。
tools/kozo.py から呼ぶ。

  python3 -B tools/kozo.py senryaku1-kian
        原典の文字（data/text_raw/）から、第1期の表（senryaku1-sheet・kpi・bun・tantou・ichiran）を起票する
  python3 -B tools/kozo.py senryaku1-check [<一覧の TSV>]
        表を原典の文字で照合・検算し（段1）、照合（報告書どうし、シートの検証結果、①と達成率）をし、
        検収の台帳 data/struct/audit/senryaku1.tsv を書く。一覧の TSV を指定すると、
        起こさなかった所・人が画像で確かめる所・照合の違いを、そのファイルに書く
  python3 -B tools/kozo.py senryaku1-selftest
        段1 の道具に、誤りを入れた表を読ませて、誤りを見つけることを確かめる

起票は、原典の文字の並びで欄が決まる所だけを書く。決まらない所（指標が2つ以上ある KPI の表、
数でない値の KPI の表、令和2年度の報告書の一覧表の質的検証の字）は書かず、シートの note か行の note に書く。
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
from kozo import Stop, join_note, row_key, write_table, struct_dir, AUDIT_COLS  # noqa: E402

ROOT = htd.ROOT
TODAY = kozo.TODAY

# ---- 表と列（13.18） ----
SHEET_COLS = ["doc", "page", "insatsu_page", "kihon_no", "kihon", "no", "name", "shihyo_su", "kekka", "note"]
KPI_COLS = ["doc", "page", "no", "shihyo_n", "shihyo", "shu", "nendo", "mokuhyo", "jisseki", "tasseiritsu", "tani",
            "kazoe", "note"]
BUN_COLS = ["doc", "page", "no", "ran", "n", "line", "note"]
TANTOU_COLS = ["doc", "page", "n", "ji", "note"]
TEN = ["ten1", "ten2", "ten3", "ten4", "ten5"]
ICHIRAN_VAL = TEN + ["gokei", "ryo", "shitsu", "kekka"]
ICHIRAN_COLS = ["doc", "page", "kihon_no", "no", "nendo"] + ICHIRAN_VAL + ["note"]
TABLES = {"senryaku1-sheet": ("senryaku1-sheet.tsv", SHEET_COLS), "senryaku1-kpi": ("senryaku1-kpi.tsv", KPI_COLS),
          "senryaku1-bun": ("senryaku1-bun.tsv", BUN_COLS), "senryaku1-tantou": ("senryaku1-tantou.tsv", TANTOU_COLS),
          "senryaku1-ichiran": ("senryaku1-ichiran.tsv", ICHIRAN_COLS)}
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


def build_all(root):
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


def kian(root=ROOT, out=print):
    S, K, B, T, I, M = build_all(root)
    d = struct_dir(root)
    for name, rows in (("senryaku1-sheet", S), ("senryaku1-kpi", K), ("senryaku1-bun", B),
                       ("senryaku1-tantou", T), ("senryaku1-ichiran", I)):
        fn, cols = TABLES[name]
        write_table(os.path.join(d, fn), cols, rows)
        out(f"{fn}：{len(rows)} 行")
    out(f"起こさなかった所：{len(M)}")
    for m in M:
        out(f"  {m['doc']} p.{m['page']} {m['where']}：{m['note']}")
    return 0, dict(sheet=S, kpi=K, bun=B, tantou=T, ichiran=I, mikaku=M)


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


AUDIT_SPEC = [("senryaku1-sheet", sid, ["insatsu_page", "kihon_no", "kihon", "no", "name", "shihyo_su", "kekka"], None),
              ("senryaku1-kpi", kid, ["shihyo", "shu", "nendo", "mokuhyo", "jisseki", "tasseiritsu", "tani", "kazoe"],
               "tani"),
              ("senryaku1-bun", bid, ["line"], None),
              ("senryaku1-tantou", tid, ["ji"], None),
              ("senryaku1-ichiran", iid, ["nendo"] + ICHIRAN_VAL, None)]


def load_all(root):
    return {name: kozo.load_table(root, name) for name in TABLES}


def check(T, src):
    """段1。{(table, row): [理由]}（合わない所）と、照合の違い [(kind, table, row, where, note)]。"""
    fails = {}

    def fail(table, row, msg):
        fails.setdefault((table, row), []).append(msg)

    S, K, B, TT, I = (T[n] for n in ("senryaku1-sheet", "senryaku1-kpi", "senryaku1-bun", "senryaku1-tantou",
                                       "senryaku1-ichiran"))
    built = None
    try:
        built = build_all(src.root)
    except Stop as e:
        for r in S:
            fail("senryaku1-sheet", sid(r), f"原典の文字から読み直せない（{e}）")
    # (5) 起票との照合：表が、原典の文字から読み直した表と同じ（手で書き換えた所を見つける）
    if built:
        bS, bK, bB, bT, bI, _ = built
        for name, rows, brows, f, cols in (("senryaku1-sheet", S, bS, sid, SHEET_COLS),
                                           ("senryaku1-kpi", K, bK, kid, KPI_COLS), ("senryaku1-bun", B, bB, bid, BUN_COLS),
                                           ("senryaku1-tantou", TT, bT, tid, TANTOU_COLS),
                                           ("senryaku1-ichiran", I, bI, iid, ICHIRAN_COLS)):
            bm = {f(r): r for r in brows}
            have = set()
            for r in rows:
                have.add(f(r))
                b = bm.get(f(r))
                if b is None:
                    fail(name, f(r), "原典の文字から読み直した表に、この行が無い")
                    continue
                diff = [c for c in cols if c != "note" and r.get(c, "") != b.get(c, "")]
                if diff:
                    fail(name, f(r), "原典の文字から読み直した値と違う：" + "・".join(diff))
            for k in bm:
                if k not in have:
                    fail(name, k, "原典の文字から読み直した表にある行が、表に無い")
    # シートの行
    sheets = {}
    for r in S:
        sheets[(r["doc"], r["page"])] = r
        fp = src.flat(r["doc"], int(r["page"]))
        L = src.lines(r["doc"], int(r["page"]))
        if TITLE not in fp:
            fail("senryaku1-sheet", sid(r), "ページにシートの題の字が無い")
        if r["kihon_no"] not in KIHON or r["kihon"] != KIHON[r["kihon_no"]]:
            fail("senryaku1-sheet", sid(r), "基本目標の番号と名前が合わない")
        if r["kihon"] not in L:
            fail("senryaku1-sheet", sid(r), "基本目標の名前の行が無い")
        if not r["name"] or flat(r["name"]) not in fp:
            fail("senryaku1-sheet", sid(r), "施策の名前の字が無い")
        if r["kekka"] and L.count(r["kekka"]) != 1:
            fail("senryaku1-sheet", sid(r), "検証結果の字の行が1つでない")
        if not r["kekka"]:
            fail("senryaku1-sheet", sid(r), "検証結果が空")
        last = [x for x in L if x][-1] if L else ""
        if r["insatsu_page"] != (last if RE_PAGENO.match(last) else ""):
            fail("senryaku1-sheet", sid(r), "印刷のページ番号が最後の行と違う")
    # 形：報告書ごとに施策50、基本目標ごとに1から順
    for doc in SHEET_DOCS:
        rs = [r for r in S if r["doc"] == doc]
        for kn, n in N_SHISAKU.items():
            nos = [r["no"] for r in rs if r["kihon_no"] == kn]
            if nos != [str(i) for i in range(1, n + 1)]:
                for r in rs:
                    if r["kihon_no"] == kn:
                        fail("senryaku1-sheet", sid(r), f"基本目標{kn} の施策の番号が1〜{n} の順でない")
    # 報告書どうしの施策の名前（第1期の6冊は同じ50施策。chosa 2.3）
    names = {}
    for r in S:
        if r["name"]:
            names.setdefault((r["kihon_no"], r["no"]), {})[r["doc"]] = r["name"]
    for r in S:
        if r["name"] and len(set(names[(r["kihon_no"], r["no"])].values())) > 1:
            fail("senryaku1-sheet", sid(r), "施策の名前が報告書どうしで違う")
    # KPI の行
    per = {}
    for r in K:
        per.setdefault((r["doc"], r["page"], r["shihyo_n"]), []).append(r)
        fp = src.flat(r["doc"], int(r["page"]))
        if (r["doc"], r["page"]) not in sheets:
            fail("senryaku1-kpi", kid(r), "シートの表に、そのシートが無い")
            continue
        if r["shihyo"] and flat(r["shihyo"]) not in fp:
            fail("senryaku1-kpi", kid(r), "指標名の字が無い")
        if r["shu"] == "kijun":
            seq = "（H26)" + r["jisseki"] + r["tani"]
        else:
            head = "（H31）" if r["shu"] == "mokuhyochi" else r["nendo"]
            seq = head + r["mokuhyo"] + r["tani"] + (r["jisseki"] + r["tani"] + r["tasseiritsu"] if r["jisseki"] else "")
        if flat(seq) not in fp:
            fail("senryaku1-kpi", kid(r), "年度と値の字の並びが text_raw に無い")
        if r["jisseki"] and r["shu"] != "kijun":
            if not rate_ok(r["mokuhyo"], r["jisseki"], r["tasseiritsu"]):
                fail("senryaku1-kpi", kid(r), "達成率の検算が合わない（実績÷目標と違う）")
        if r["kazoe"] not in ("ruikei", "nenkan", "wariai", "kimaranai"):
            fail("senryaku1-kpi", kid(r), "kazoe の値が決まりに無い")
    for (doc, page, n), rs in per.items():
        layout = SHEET_DOCS.get(doc, {}).get("layout")
        want = {"h27": {"基準値（H26)", "目標値（H31）", "H27", "H28", "H29", "H30", "H31"},
                "r2": {"基準値（H26)", "H27", "H28", "H29", "H30", "R1", "R2"}}.get(layout, set())
        got = [r["nendo"] for r in rs]
        if set(got) != want or len(got) != len(want):
            for r in rs:
                fail("senryaku1-kpi", kid(r), "指標の行の年度がそろっていない")
        if len({r["kazoe"] for r in rs}) != 1 or len({r["shihyo"] for r in rs}) != 1:
            for r in rs:
                fail("senryaku1-kpi", kid(r), "同じ指標の行で指標名か kazoe が違う")
    # 項目の行（13.17 の (3) と同じ）
    by_sheet = {}
    for r in B:
        by_sheet.setdefault((r["doc"], r["page"]), []).append(r)
    for key, rs in by_sheet.items():
        fp = src.flat(*key[:1], int(key[1]))
        for r in rs:
            f = flat(r["line"])
            if not f:
                fail("senryaku1-bun", bid(r), "項目の字が空")
                continue
            need = sum(1 for x in rs if f in flat(x["line"]))
            if fp.count(f) != need:
                fail("senryaku1-bun", bid(r), f"項目の字の text_raw に現れる回数 {fp.count(f)} が {need} でない")
            if r["ran"] not in RAN:
                fail("senryaku1-bun", bid(r), "ran が決まりに無い")
    # 担当部署の欄
    tcount = {}
    for r in TT:
        tcount[(r["doc"], r["page"])] = tcount.get((r["doc"], r["page"]), 0) + 1
    for r in TT:
        fp = src.flat(r["doc"], int(r["page"]))
        if not r["ji"] or flat(r["ji"]) not in fp:
            fail("senryaku1-tantou", tid(r), "欄の字が text_raw に無い")
        s = sheets.get((r["doc"], r["page"]))
        if s and s["shihyo_su"] and str(tcount[(r["doc"], r["page"])]) != s["shihyo_su"]:
            fail("senryaku1-tantou", tid(r), f"欄の数 {tcount[(r['doc'], r['page'])]} が指標の数 {s['shihyo_su']} と違う")
    for s in S:
        if (s["doc"], s["page"]) not in tcount:
            fail("senryaku1-sheet", sid(s), "担当部署の欄の行が無い")
    # 一覧表の行
    for r in I:
        L = src.lines(r["doc"], int(r["page"]))
        nums = " ".join(r[c] for c in TEN + ["gokei"])
        if nums not in L:
            fail("senryaku1-ichiran", iid(r), "①〜⑤と合計の並びが text_raw の行に無い")
        if f"{r['ryo']} {r['kekka']}" not in L:
            fail("senryaku1-ichiran", iid(r), "量的検証と検証結果の並びが text_raw の行に無い")
        if ICHIRAN_TITLE not in flat("\n".join(L)):
            fail("senryaku1-ichiran", iid(r), "ページに一覧表の題の字が無い")
        try:
            tot = sum(Decimal(r[c]) for c in TEN)
            if tot != Decimal(r["gokei"]):
                fail("senryaku1-ichiran", iid(r), f"gokei：①〜⑤の和 {tot} が合計 {r['gokei']} と違う")
        except Exception:
            fail("senryaku1-ichiran", iid(r), "点が数でない")
        if not re.fullmatch(r"量[SABCD]", r["ryo"]) or not RE_KEKKA.match(r["kekka"]) or \
                (r["shitsu"] and not re.fullmatch(r"質[SABCD]", r["shitsu"])):
            fail("senryaku1-ichiran", iid(r), "区分の字の形が決まりと違う")
        if r["shitsu"]:
            got = RE_SHITSU.findall(src.flat(r["doc"], int(r["page"])))
            if r["shitsu"] not in got:
                fail("senryaku1-ichiran", iid(r), "質的検証の字がページに無い")
    for doc, info in ICHIRAN_DOCS.items():
        rs = [r for r in I if r["doc"] == doc]
        pols = {}
        for r in rs:
            pols.setdefault((r["kihon_no"], r["no"]), []).append(r["nendo"])
        if len(info["years"]) > 1:
            bad = bool(rs)   # 年度の行が2つ以上の報告書は書かない（13.18）
        else:
            bad = len(pols) != 50 or any(v != info["years"] for v in pols.values())
        if bad:
            for r in rs:
                fail("senryaku1-ichiran", iid(r), "施策が50でないか、施策の年度の行がそろっていない")
    return fails, shogo(T)


# ---- 照合（検収ではない。違いを見つけて一覧に出す） ----

def numeq(a, b):
    try:
        return Decimal(nfkc(a).replace(",", "").rstrip("%")) == Decimal(nfkc(b).replace(",", "").rstrip("%"))
    except Exception:
        return nfkc(a) == nfkc(b)


def shogo(T):
    """[(kind, table, row, where, note)]。kind は a・b・c・k・kr・kt（13.18 の「照合」）。"""
    S, K, I = T["senryaku1-sheet"], T["senryaku1-kpi"], T["senryaku1-ichiran"]
    out = []
    sheet_of = {(r["doc"], r["kihon_no"], r["no"]): r for r in S}
    # (a) 一覧表の報告書の年度の行の検証結果と、シートの検証結果
    for r in I:
        info = ICHIRAN_DOCS[r["doc"]]
        if r["nendo"] != info["nendo"]:
            continue
        s = sheet_of.get((info["sheet"], r["kihon_no"], r["no"]))
        if s and s["kekka"] and s["kekka"] != r["kekka"]:
            out.append(("a", "senryaku1-ichiran", iid(r), f"{r['kihon_no']}-{r['no']} {r['nendo']}",
                        f"一覧表の検証結果「{r['kekka']}」、シート（{s['doc']} p.{s['page']}）の検証結果「{s['kekka']}」"))
    # (b) 報告書どうし：一覧表の平成27年度の行
    ia = {(r["kihon_no"], r["no"], r["nendo"]): r for r in I if r["doc"] == "hyoka-h27-senryaku-kensho"}
    for r in I:
        if r["doc"] != "hyoka-r2-senryaku-kensho" or r["nendo"] != "H27":
            continue
        o = ia.get((r["kihon_no"], r["no"], "H27"))
        if not o:
            continue
        diff = [c for c in ICHIRAN_VAL if r[c] and o[c] and nfkc(r[c]) != nfkc(o[c])]
        if diff:
            d = "、".join(f"{c}（平成27年度の報告書「{o[c]}」、令和2年度の報告書「{r[c]}」）" for c in diff)
            for x in (o, r):
                out.append(("b", "senryaku1-ichiran", iid(x), f"{r['kihon_no']}-{r['no']} H27", d))
    # (c) ①と、シートの KPI の達成率に「２．検証方法」の点を当てたもの（指標が1つのシートだけ）
    rate = {}
    for k in K:
        if k["shu"] == "nendo" and k["tasseiritsu"]:
            s = next((x for x in S if x["doc"] == k["doc"] and x["page"] == k["page"]), None)
            if s:
                rate[(k["doc"], s["kihon_no"], s["no"], k["nendo"])] = k["tasseiritsu"]
    for r in I:
        info = ICHIRAN_DOCS[r["doc"]]
        t = rate.get((info["sheet"], r["kihon_no"], r["no"], r["nendo"]))
        if t is None:
            continue
        try:
            want = ten1_of(t)
            if Decimal(r["ten1"]) != want:
                out.append(("c", "senryaku1-ichiran", iid(r), f"{r['kihon_no']}-{r['no']} {r['nendo']}",
                            f"①「{r['ten1']}」、シートの達成率「{t}」に検証方法の点を当てると {want}"))
        except Exception:
            pass
    # (k) 報告書どうし：KPI の同じ年度の値（載せ直し）。平成31年度＝令和元年度
    kp = {}
    for k in K:
        s = next((x for x in S if x["doc"] == k["doc"] and x["page"] == k["page"]), None)
        if s:
            kp[(k["doc"], s["kihon_no"], s["no"], k["nendo"])] = k
    pairs = [("基準値（H26)", "基準値（H26)"), ("H27", "H27"), ("H28", "H28"), ("H29", "H29"), ("H30", "H30"),
             ("H31", "R1"), ("目標値（H31）", "R1")]
    for s in S:
        if s["doc"] != "hyoka-h27-senryaku-kensho-2":
            continue
        for ya, yb in pairs:
            a = kp.get(("hyoka-h27-senryaku-kensho-2", s["kihon_no"], s["no"], ya))
            b = kp.get(("hyoka-r2-senryaku-kensho", s["kihon_no"], s["no"], yb))
            if not a or not b:
                continue
            cols = ["jisseki"] if ya.startswith("基準値") else (["mokuhyo"] if not a["jisseki"] or ya.startswith("目標値")
                                                               else ["mokuhyo", "jisseki", "tasseiritsu"])
            diff = [c for c in cols if a[c] and b[c] and not numeq(a[c], b[c])]
            tdiff = nfkc(a["tani"]) != nfkc(b["tani"])
            name_diff = a["shihyo"] != b["shihyo"]
            if diff or tdiff or name_diff:
                parts = [f"{c}（平成27年度の報告書「{a[c]}」、令和2年度の報告書「{b[c]}」）" for c in diff]
                if tdiff:
                    parts.append(f"単位の字（「{a['tani']}」、「{b['tani']}」）")
                if name_diff and ya == "基準値（H26)":
                    parts.append(f"指標名（「{a['shihyo']}」、「{b['shihyo']}」）")
                if not parts:
                    continue
                where = f"{s['kihon_no']}-{s['no']} {ya}" + (f"／{yb}" if ya != yb else "")
                capped = diff == ["tasseiritsu"] and Decimal(b["tasseiritsu"].rstrip("%")) == 100 and \
                    Decimal(a["tasseiritsu"].rstrip("%")) > 100
                kind = "kr" if capped else ("k" if diff else "kt")
                for x in (a, b):
                    out.append((kind, "senryaku1-kpi", kid(x), where, "、".join(parts)))
    return out


# ---- 段4 の抜き取り（H4） ----

def pick_h4(S, B, TT):
    """報告書ごとにシートを3枚（13.18）。{(doc, page): 枠の種類}"""
    out = {}
    tc = {}
    for r in TT:
        tc[(r["doc"], r["page"])] = tc.get((r["doc"], r["page"]), 0) + 1
    for doc in SHEET_DOCS:
        rs = sorted((r for r in S if r["doc"] == doc), key=lambda r: int(r["page"]))
        if not rs:
            continue
        first = next((r for r in rs if (r["kihon_no"], r["no"]) == ("1", "1")), rs[0])
        out[(doc, first["page"])] = "基本目標1 の最初の施策"
        two = [r for r in rs if tc.get((r["doc"], r["page"]), 0) >= 2 and (doc, r["page"]) not in out]
        if two:
            out[(doc, two[0]["page"])] = "担当部署の欄が2つ以上"
        head = [r for r in rs if "欄の見出しが決まりと違う" in r["note"] and (doc, r["page"]) not in out]
        if head:
            out[(doc, head[0]["page"])] = "欄の見出しが決まりと違う"
        else:
            k4 = next((r for r in rs if (r["kihon_no"], r["no"]) == ("4", "1") and (doc, r["page"]) not in out), None)
            if k4:
                out[(doc, k4["page"])] = "基本目標4 の最初の施策"
    return out


# ---- 検収の台帳 ----

def audit(T, fails, sg, old_ledger, today=TODAY):
    h4 = pick_h4(T["senryaku1-sheet"], T["senryaku1-bun"], T["senryaku1-tantou"])
    # 人の確認のある報告書の H4 は選び直さない（13.17 と同じ）
    done = {}
    for o in old_ledger:
        if o["reviewer"] and not o["reviewer"].startswith("auto:"):
            m = re.search(r"H4 ([^（。]+)", o["note"])
            if m and o["table"] in ("senryaku1-sheet", "senryaku1-kpi", "senryaku1-bun"):
                doc, page = o["row"].split("/")[:2]
                done[(doc, page)] = m.group(1)
    for doc in {k[0] for k in done}:
        h4 = {k: v for k, v in h4.items() if k[0] != doc}
        h4.update({k: v for k, v in done.items() if k[0] == doc})
    sgm = {}
    for kind, table, row, where, note in sg:
        sgm.setdefault((table, row), []).append(f"照合 ({kind}) {note}")
    old = {r["key"]: r for r in old_ledger}
    out = []
    stats = {}
    for table, f, cols, unit_col in AUDIT_SPEC:
        st = stats.setdefault(table, dict(ok=0, ng=0))
        rows = T[table]
        for r in rows:
            row = f(r)
            value = "|".join(r.get(c, "") for c in cols)
            if table == "senryaku1-sheet" or table == "senryaku1-ichiran":
                source = f"{r['doc']} p.{r['page']}"
            else:
                source = f"{r['doc']} p.{r['page']}"
            key = row_key(table, row, ",".join(cols), value, r.get(unit_col, "") if unit_col else "", source)
            notes = []
            good = True
            if (table, row) in fails:
                good = False
                notes.append("要人確認:段1 " + "・".join(fails[(table, row)]))
            if table == "senryaku1-ichiran":
                good = False
                notes.append("要人確認:段2 行と施策・年度の対応は text_raw の行の順によるもの。画像で確かめていない")
            if (table, row) in sgm:
                notes.append("要人確認:" + "。".join(sgm[(table, row)]))
            if table in ("senryaku1-sheet", "senryaku1-kpi", "senryaku1-bun"):
                pk = (r["doc"], r["page"])
                if pk in h4:
                    notes.append(f"要人確認:H4 {h4[pk]}")
            new = dict(key=key, table=table, row=row, cols=",".join(cols), value=value,
                       unit=r.get(unit_col, "") if unit_col else "", source=source,
                       checked="✓" if good else "", reviewer="auto:pdftext", date=today, note=join_note(*notes))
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
    src = Src(root)
    fails, sg = check(T, src)
    rows, stats, h4 = audit(T, fails, sg, load_ledger(root), today)
    write_table(ledger_path(root), AUDIT_COLS, rows)
    out(f"検収の台帳 data/struct/audit/{AUDIT_FILE}：{len(rows)} 行")
    for t, st in stats.items():
        out(f"  {t}：✓ {st['ok']}、checked が空 {st['ng']}")
    nf = {}
    for (t, _), v in fails.items():
        nf[t] = nf.get(t, 0) + 1
    out("段1 で合わない行：" + ("、".join(f"{t} {n}" for t, n in nf.items()) or "0"))
    for (t, row), v in sorted(fails.items()):
        out(f"  {t} {row}：{'・'.join(v)}")
    kinds = {}
    for x in sg:
        kinds[x[0]] = kinds.get(x[0], 0) + 1
    out("照合の違い（行）：" + ("、".join(f"({k}) {n}" for k, n in sorted(kinds.items())) or "0"))
    out("H4：" + "、".join(f"{d} p.{p}（{w}）" for (d, p), w in sorted(h4.items())))
    if list_path:
        lst = []
        for s in T["senryaku1-sheet"]:
            for part in s["note"].split("。"):
                if "書いていない" in part:
                    lst.append(dict(kind="起こさなかった所", doc=s["doc"], page=s["page"], table="senryaku1-sheet",
                                    row=sid(s), where=f"{s['kihon_no']}-{s['no']}", note=part))
        for (t, row), v in sorted(fails.items()):
            doc, page = row.split("/")[:2]
            lst.append(dict(kind="段1 で合わない", doc=doc, page=page, table=t, row=row, where="", note="・".join(v)))
        for kind, table, row, where, note in sg:
            doc, page = row.split("/")[:2]
            if table == "senryaku1-ichiran":
                r = next(x for x in T[table] if iid(x) == row)
                page = r["page"]
            else:
                page = row.split("/")[1]
            lst.append(dict(kind=f"照合 ({kind})", doc=doc, page=page, table=table, row=row, where=where, note=note))
        write_table(list_path, SHOGO_COLS, lst)
        out(f"一覧：{list_path}（{len(lst)} 行）")
    # 表が原典の文字から読み直した表と違う（手で書き換えた、道具と表が合わない）ときは終了コード 1
    code = 1 if any("原典の文字から読み直" in m for v in fails.values() for m in v) else 0
    out(f"終了コード {code}")
    return code, dict(fails=fails, shogo=sg, stats=stats, h4=h4, rows=rows)


# ---- selftest ----

MUTATIONS = ["施策の名前", "基本目標の番号", "検証結果", "印刷のページ番号", "KPI の目標", "KPI の実績", "KPI の目標と実績の入れ替え",
             "KPI の単位", "KPI の年度の行を抜く", "項目の字", "項目を抜く", "担当部署の欄の字", "一覧表の点", "一覧表の合計",
             "一覧表の量的検証", "一覧表の施策を抜く", "kazoe"]


def spread(rows, n=6):
    if len(rows) <= n:
        return list(rows)
    step = len(rows) / n
    return [rows[int(i * step)] for i in range(n)]


def selftest(root=ROOT, out=print):
    T = load_all(root)
    if not T["senryaku1-sheet"]:
        raise Stop("data/struct/senryaku1-sheet.tsv が無い（先に senryaku1-kian）")
    src = Src(root)
    base, _ = check(T, src)
    total = [0] * len(MUTATIONS)
    found = [0] * len(MUTATIONS)
    missed = []

    def run(n, T2, targets, label):
        total[n] += 1
        res, _ = check(T2, src)
        if any(k in res and k not in base for k in targets) or any(res.get(k) != base.get(k) for k in targets):
            found[n] += 1
        else:
            missed.append(f"{MUTATIONS[n]}：{label}")

    def mut(n, table, cands, f, fn, extra=()):
        for r in spread(cands):
            T2 = copy.deepcopy(T)
            i = T[table].index(r)
            fn(T2[table][i])
            run(n, T2, [(table, f(r))] + [(t, x) for t, x in extra], f(r))

    S, K, B, TT, I = (T[n] for n in ("senryaku1-sheet", "senryaku1-kpi", "senryaku1-bun", "senryaku1-tantou",
                                       "senryaku1-ichiran"))
    okS = [r for r in S if ("senryaku1-sheet", sid(r)) not in base]
    okK = [r for r in K if ("senryaku1-kpi", kid(r)) not in base]
    okK2 = [r for r in okK if r["jisseki"] and r["shu"] != "kijun" and r["mokuhyo"] != r["jisseki"]]
    okB = [r for r in B if ("senryaku1-bun", bid(r)) not in base]
    okT = [r for r in TT if ("senryaku1-tantou", tid(r)) not in base]
    okI = [r for r in I if ("senryaku1-ichiran", iid(r)) not in base]

    def setc(c, fn):
        def f(r):
            r[c] = fn(r[c])
        return f

    def bumpnum(v):
        return str(Decimal(v.replace(",", "")) + 1)
    mut(0, "senryaku1-sheet", okS, sid, setc("name", lambda v: v + "の推進"))
    mut(1, "senryaku1-sheet", okS, sid, setc("kihon_no", lambda v: str(int(v) % 4 + 1)))
    mut(2, "senryaku1-sheet", okS, sid, setc("kekka", lambda v: "D" if v != "D" else "S"))
    mut(3, "senryaku1-sheet", okS, sid, setc("insatsu_page", lambda v: str(int(v or 0) + 1)))
    mut(4, "senryaku1-kpi", [r for r in okK if r["mokuhyo"]], kid, setc("mokuhyo", bumpnum))
    mut(5, "senryaku1-kpi", [r for r in okK if r["jisseki"]], kid, setc("jisseki", bumpnum))
    mut(6, "senryaku1-kpi", okK2, kid, lambda r: r.update(mokuhyo=r["jisseki"], jisseki=r["mokuhyo"]))
    mut(7, "senryaku1-kpi", okK, kid, setc("tani", lambda v: v + "人"))
    for r in spread([x for x in okK if x["shu"] == "nendo"]):
        T2 = copy.deepcopy(T)
        T2["senryaku1-kpi"] = [x for x in T2["senryaku1-kpi"] if kid(x) != kid(r)]
        same = [("senryaku1-kpi", kid(x)) for x in T2["senryaku1-kpi"]
                if (x["doc"], x["page"], x["shihyo_n"]) == (r["doc"], r["page"], r["shihyo_n"])]
        run(8, T2, same + [("senryaku1-sheet", f"{r['doc']}/{r['page']}")], kid(r))
    mut(9, "senryaku1-bun", okB, bid, setc("line", lambda v: v[:-1] + "。" if not v.endswith("。") else v[:-1]))
    for r in spread(okB):
        T2 = copy.deepcopy(T)
        T2["senryaku1-bun"] = [x for x in T2["senryaku1-bun"] if bid(x) != bid(r)]
        run(10, T2, [("senryaku1-bun", bid(r))], bid(r))
    mut(11, "senryaku1-tantou", okT, tid, setc("ji", lambda v: v.replace("課", "室")))
    mut(12, "senryaku1-ichiran", okI, iid, setc("ten2", bumpnum))
    mut(13, "senryaku1-ichiran", okI, iid, setc("gokei", bumpnum))
    mut(14, "senryaku1-ichiran", okI, iid, setc("ryo", lambda v: "量D" if v != "量D" else "量S"))
    for r in spread(okI):
        T2 = copy.deepcopy(T)
        T2["senryaku1-ichiran"] = [x for x in T2["senryaku1-ichiran"]
                                   if (x["doc"], x["kihon_no"], x["no"]) != (r["doc"], r["kihon_no"], r["no"])]
        run(15, T2, [("senryaku1-ichiran", iid(x)) for x in T2["senryaku1-ichiran"] if x["doc"] == r["doc"]] +
            [("senryaku1-ichiran", iid(r))], iid(r))
    mut(16, "senryaku1-kpi", okK, kid, setc("kazoe", lambda v: "ruikei" if v != "ruikei" else "nenkan"))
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
