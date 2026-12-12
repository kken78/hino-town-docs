"""総合戦略（第1期）施策検証結果報告書の、ページの画像からの読み（DOCS_SCHEMA.md §13.18 の「画像の読みからの起票」）。
標準ライブラリだけで動く。tools/kozo_senryaku1.py から呼ぶ。

読み（data/struct/yomi/senryaku1/）：
  a/<資料の id>-p<ページ>.json・b/<同じ>.json  読み手 a・b の出力（1ページ1ファイル。手で直さない）
  c/c1.tsv・c/c2.tsv                            3人めの読み（a と b が分かれた所と、読めなかった所を画像で決めたもの）
  c-basho.tsv                                   c の basho が字の並び（mae・ato）でない行の、表の中の所（作業者が書いた）
  d/<資料の id>-p<ページ>.json・e/<同じ>.json  2回めの読みの読み手 d・e の出力（一覧表のコメントの列と、平成28年度の枠）
  c/c4.tsv                                      d と e が分かれた所と、2冊の欄の項目で a と b が空白だけで違う所の決め方
  f/<資料の id>-p<ページ>.json                  文字の層の無い4冊のシートの文の欄を、直さずに写す指示で読み直した読み手 f の出力
  c/c5.tsv                                      表の字と f の字が違う所を、画像で決めたもの
  shiji.md・shiji-c.md・bun-chigai.tsv           読み手への指示と、c に渡した分かれた所の一覧

読み手ごとの形の違い（欄の名前の字、年度の行の見出し、値と単位を分けるか、項目の頭の「・」、担当部署の欄の形）を
そろえてから比べ、2人の読みが同じ値と、c が画像で決めた値だけを表に書く。
"""
import csv
import difflib
import json
import os
import re
import unicodedata

# ---- 報告書とページ（13.18 の「報告書と資料」） ----
# シートの資料：(資料の id, 最初のページ, 最後のページ)、1枚のページ数、報告書の年度
SHEET_SPANS = {
    "H27": dict(spans=[("hyoka-h27-senryaku-kensho-2", 2, 51)], per=1),
    "H28": dict(spans=[("hyoka-h28-senryaku-kensho", 30, 49), ("hyoka-h28-senryaku-kensho-2", 1, 52),
                       ("hyoka-h28-senryaku-kensho-3", 1, 28)], per=2),
    "H29": dict(spans=[("hyoka-h29-senryaku-kensho-2", 2, 22), ("hyoka-h29-senryaku-kensho-3", 1, 29)], per=1),
    "H30": dict(spans=[("hyoka-h30-senryaku-kensho-2", 2, 51)], per=1),
    "R1": dict(spans=[("hyoka-r1-senryaku-kensho-2", 2, 51)], per=1),
    "R2": dict(spans=[("hyoka-r2-senryaku-kensho", 35, 84)], per=1),
}
# 一覧表の資料：報告書の年度 → (資料の id, ページの範囲, 年度の行)
ICHIRAN_SPANS = {
    "H27": ("hyoka-h27-senryaku-kensho", (25, 31), ["H27"]),
    "H28": ("hyoka-h28-senryaku-kensho", (22, 28), ["H28"]),
    "H29": ("hyoka-h29-senryaku-kensho", (19, 28), ["H27", "H28", "H29"]),
    "H30": ("hyoka-h30-senryaku-kensho", (19, 29), ["H27", "H28", "H29", "H30"]),
    "R1": ("hyoka-r1-senryaku-kensho", (19, 32), ["H27", "H28", "H29", "H30", "R1"]),
    "R2": ("hyoka-r2-senryaku-kensho", (20, 33), ["H27", "H28", "H29", "H30", "R1", "R2"]),
}
KIHON = {"1": "まちのたからで雇用を創る", "2": "出会いと発見で人の流れを作る",
         "3": "結婚・出産・子育ての希望をみんなで支えてかなえる",
         "4": "くらしやすい地域とつながり、安心して住み続けられるまちをつくる"}
YEARS = ["H27", "H28", "H29", "H30", "H31", "R1", "R2"]
# 欄（ran）の並び。sai_sagatta・sai_hikui・tantouka は平成28年度の報告書の、シートの下の枠
RAN = ["naiyo", "jokyo", "kongo", "seika", "dekiteinai", "konnan", "n4", "fumaete", "kadai", "n5", "comment",
       "sai_sagatta", "sai_hikui", "tantouka"]
HEAD_KIMARI = {"seika": "《実施していること》", "dekiteinai": "《実施できていないこと》", "konnan": "《実施が困難なこと》",
               "fumaete": "《基本目標、基本的方向を踏まえて》", "kadai": "《今後の課題》"}
WAKU_HEAD = {"sai_sagatta": "【評価が下がったことに対しての懇話会からの再コメント】",
             "sai_hikui": "【評価が低いままのことに対しての懇話会からの再コメント】",
             "tantouka": "【担当課からのコメント】"}
CELLS = ["mokuhyo", "jisseki", "tasseiritsu"]
ICHI_VAL = ["ten1", "ten2", "ten3", "ten4", "ten5", "gokei", "ryo", "shitsu", "kekka"]
RE_NUMCELL = re.compile(r"^([0-9][0-9,]*(?:\.[0-9]+)?%?)\s*([^0-9〓]*)$")
RE_NUMONLY = re.compile(r"^[0-9][0-9,]*(\.[0-9]+)?%?$")


def nk(s):
    return unicodedata.normalize("NFKC", "" if s is None else str(s))


def nz(s, dot=True):
    """c に渡した分かれた所の一覧と同じ形（NFKC、空白を除く、「・」を除く）。"""
    s = re.sub(r"\s+", "", nk(s))
    return s.replace("・", "") if dot else s


def yomi_dir(root):
    return os.path.join(root, "data", "struct", "yomi", "senryaku1")


def sheet_pages():
    """[(報告書の年度, 資料の id, 左のページ, [そのシートのページ])]"""
    out = []
    for nendo, info in SHEET_SPANS.items():
        for doc, p1, p2 in info["spans"]:
            for p in range(p1, p2 + 1, info["per"]):
                out.append((nendo, doc, p, list(range(p, p + info["per"]))))
    return out


class Yomi:
    def __init__(self, root):
        self.root = root
        self.d = yomi_dir(root)
        self.cache = {}

    def load(self, r, doc, page):
        k = (r, doc, page)
        if k not in self.cache:
            f = os.path.join(self.d, r, f"{doc}-p{page}.json")
            if os.path.exists(f):
                with open(f, encoding="utf-8") as fp:
                    self.cache[k] = json.load(fp)
            else:
                self.cache[k] = None
        return self.cache[k]

    def c_rows(self):
        out = []
        for name in ("c1.tsv", "c2.tsv"):
            f = os.path.join(self.d, "c", name)
            if not os.path.exists(f):
                continue
            with open(f, encoding="utf-8", newline="") as fp:
                for i, r in enumerate(csv.DictReader(fp, delimiter="\t", quoting=csv.QUOTE_NONE)):
                    r = {k: (v or "") for k, v in r.items()}
                    for k in ("a", "b", "basho"):   # 引用符でくくった字（「"」を含む欄）
                        v = r[k]
                        if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
                            r[k] = v[1:-1].replace('""', '"')
                    r["_file"] = f"c/{name}"
                    r["_gyo"] = str(i + 2)
                    out.append(r)
        return out

    def c_basho(self):
        f = os.path.join(self.d, "c-basho.tsv")
        if not os.path.exists(f):
            return []
        with open(f, encoding="utf-8", newline="") as fp:
            return [{k: (v or "") for k, v in r.items()} for r in csv.DictReader(fp, delimiter="\t",
                                                                                 quoting=csv.QUOTE_NONE)]


# ---- 読み手ごとの形をそろえる ----

def ran_of(lab, maru=""):
    L = (maru or "") + str(lab or "")
    L = L.replace("≪", "《").replace("≫", "》")
    if "KPIの見直し" in L:
        return "minaoshi"
    if "再コメント" in L:
        return "sai_sagatta" if "下がった" in L else ("sai_hikui" if "低いまま" in L else "?")
    if "担当課からのコメント" in L:
        return "tantouka"
    if "コメント" in L:
        return "comment"
    if "施策内容" in L:
        return "naiyo"
    if "見出し" in L:
        return "n4" if "④" in L else ("n5" if "⑤" in L else "?")
    if "できていない" in L and "困難" in L:
        return "?"
    for w, r in (("できていない", "dekiteinai"), ("困難", "konnan"), ("踏まえ", "fumaete"), ("課題", "kadai"),
                 ("実施して", "seika")):
        if w in L:
            return r
    if "取り組み状況" in L or L.strip() == "②":
        return "jokyo"
    if "今後の取り組み" in L or L.strip() == "③":
        return "kongo"
    return "?"


def head_of(lab):
    """欄の見出しの字（《》の見出しだけ。≪≫ は《》にそろえる）"""
    L = str(lab or "").replace("≪", "《").replace("≫", "》")
    L = re.sub(r"^[②③④⑤]", "", L)
    m = re.search(r"(《?[^《》【】]*》)", L)
    return m.group(1) if m else ""


def line_of(s):
    s = str(s or "").strip()
    return s[1:] if s.startswith("・") else s


def row_label(shu, nendo):
    s = nk(shu).replace(" ", "")
    n = nk(nendo).replace(" ", "")
    if s == "kijun" or s.startswith("基準値"):
        return ("kijun", "基準値（H26）")
    if s.startswith("目標値"):
        m = re.search(r"\((H31|R2)\)", s) or re.search(r"\((H31|R2)\)", "(" + n + ")")
        return ("mokuhyochi", f"目標値（{m.group(1)}）") if m else None
    if s in YEARS:
        return ("nendo", s)
    if s in ("nendo", "年度") and n in YEARS:
        return ("nendo", n)
    return None


def cell_of(v, unit=None):
    """(値の字, 値の右の単位の字)。単位を別に書いた読みは unit に渡す"""
    v = str(v or "").strip()
    if unit is not None:
        return v, str(unit or "").strip()
    m = RE_NUMCELL.match(v)
    if m and m.group(2).strip():
        return m.group(1), m.group(2).strip()
    return v, ""


def canon_kpi(d):
    out = []
    for k in d.get("kpi") or []:
        rows = []
        bad = []
        for g in k.get("gyo") or []:
            lab = row_label(g.get("shu"), g.get("nendo"))
            if lab is None:
                bad.append(f"{g.get('shu')}/{g.get('nendo')}")
                continue
            r = dict(shu=lab[0], nendo=lab[1])
            for c in CELLS:
                u = g.get(c + "_tani") if (c + "_tani") in g else None
                r[c], r[c + "_u"] = cell_of(g.get(c), u)
            r["tani_gyo"] = str(g.get("tani") or "").strip()
            rows.append(r)
        out.append(dict(shihyo=str(k.get("shihyo") or "").strip(), tani=str(k.get("tani") or "").strip(),
                        rows=rows, bad=bad))
    return out


def canon_bun(d):
    """[(ran, 見出しの字, 項目の字)]（読み手の順）。KPI の見直しの欄は除く"""
    out = []
    for b in d.get("bun") or []:
        r = ran_of(b.get("ran"), b.get("maru", ""))
        if r == "minaoshi":
            continue
        if r == "?" and is_matome(b.get("ran")):
            out.append((MATOME_RAN, matome_head(b.get("ran")), line_of(b.get("line"))))
            continue
        out.append((r, head_of(b.get("ran")), line_of(b.get("line"))))
    return out


# まとめた見出し（13.18。13.17 と同じ）：「できていないこと」と「困難なこと」を両方含む④の見出しの項目は、両方の欄に入れる
MATOME_RAN = "matome"
MATOME_NOTE = "原典では、見出し「{}」の下に、ひとまとめに書かれている"


def is_matome(lab):
    L = str(lab or "").replace("≪", "《").replace("≫", "》")
    return "できていない" in L and "困難" in L


def matome_head(lab):
    return re.sub(r"^[④]", "", str(lab or "").replace("≪", "《").replace("≫", "》")).strip()


def canon_tantou(d):
    out = []
    for t in d.get("tantou") or []:
        out.append(str((t.get("ji") if isinstance(t, dict) else t) or "").strip())
    return out


def canon_minaoshi(d, shihyo_names):
    """[{shihyo, riyu, rows:[(nendo, mae, ato)]}]（読み手の順）。"""
    out = []
    by = {}

    def get(name):
        if name not in by:
            by[name] = dict(shihyo=name, riyu=None, rows=[])
            out.append(by[name])
        return by[name]
    km = d.get("kpi_minaoshi") or (d.get("sheet") or {}).get("kpi_minaoshi") or []
    for x in km:
        e = get(str(x.get("shihyo") or "").strip())
        e["riyu"] = str(x.get("riyu") or "").strip()
        for g in x.get("gyo") or []:
            mae, ato = str(g.get("mae") or "").strip(), str(g.get("ato") or "").strip()
            if mae or ato:
                e["rows"].append((nk(g.get("nendo")).strip(), mae, ato))
    for b in d.get("bun") or []:
        lab = str(b.get("ran") or "")
        if "KPIの見直し" not in lab:
            continue
        line = str(b.get("line") or "").strip()
        m = re.search(r"指標名\s*(.+?)\s*(見直した理由|年度・前・後)$", lab)
        if m:   # a の形：見出しに指標名
            e = get(m.group(1).strip())
            if m.group(2) == "見直した理由":
                e["riyu"] = line
            else:
                parts = [x.strip() for x in line.split("｜")]
                if len(parts) == 3:
                    e["rows"].append((nk(parts[0]), parts[1], parts[2]))
                else:
                    e.setdefault("bad", []).append(line)
            continue
        # b の形：項目の頭に「<指標名>：」
        name, sep, rest = line.partition("：")
        if not sep:
            continue
        name = name.strip()
        if "見直した理由" in lab:
            get(name)["riyu"] = rest.strip()
        elif "前・後" in lab:
            e = get(name)
            for y, mae, ato in re.findall(r"(H\d\d|R\d)\s*前「(.*?)」後「(.*?)」", rest):
                e["rows"].append((y, mae.strip(), ato.strip()))
    return out


def kihon_no_of(x):
    for v in (x.get("kihon_no"), x.get("kihon")):
        v = nk(v).strip()
        if re.fullmatch(r"[1-4]", v):
            return v
        m = re.match(r"^\(([1-4])\)", v)
        if m:
            return m.group(1)
        for k, name in KIHON.items():
            if v and v == name:
                return k
    return ""


def canon_ichiran(d, years):
    out = []
    for x in d.get("ichiran") or []:
        no = nk(x.get("no")).strip()
        nendo = nk(x.get("nendo")).replace(" ", "")
        if len(years) == 1:
            nendo = years[0]
        r = dict(kihon_no=kihon_no_of(x), no=no, nendo=nendo, name=str(x.get("name") or "").strip(), hokan="")
        for c in ICHI_VAL:
            r[c] = str(x.get(c) or "").strip()
        cm = x.get("comment")
        if isinstance(cm, list):
            r["comment"] = [line_of(v) for v in cm if str(v).strip()]
        elif isinstance(cm, str) and cm.strip():
            r["comment"] = [line_of(v) for v in cm.split("\n") if v.strip()]
        else:
            r["comment"] = None
        out.append(r)
    return out


# ---- 欄の文を比べ、c の決めた所を当てる ----

def flat_index(s, dot=True):
    """nz(s) の字ごとに、もとの字の位置"""
    out_s, idx = [], []
    for i, ch in enumerate(s):
        t = nz(ch, dot)
        for x in t:
            out_s.append(x)
            idx.append(i)
    return "".join(out_s), idx


def raw_span(s, idx, i1, i2):
    if i1 < len(idx):
        a = idx[i1]
    else:
        a = len(s)
    if i2 > i1:
        b = idx[i2 - 1] + 1
    else:
        b = a
    return a, b


class Kettei:
    """c の決めた所。bun-chigai の (doc, page, mae, a, b, ato) で引く"""

    def __init__(self, yomi):
        self.rows = yomi.c_rows()
        self.by = {}
        self.by_ab = {}
        self.basho = yomi.c_basho()
        for r in self.rows:
            m = re.match(r"^mae=(.*)／ato=(.*)$", r["basho"], re.S) or \
                re.match(r"^mae「(.*)」ato「(.*)」$", r["basho"], re.S)
            if not m:
                continue
            r["_mae"], r["_ato"] = m.group(1), m.group(2)
            self.by.setdefault((r["doc"], r["page"], r["_mae"], r["a"], r["b"], r["_ato"]), []).append(r)
            self.by_ab.setdefault((r["doc"], r["page"], r["a"], r["b"]), []).append(r)
        self.used = set()
        self.c4 = c4_rows(yomi)
        self.c4_used = set()

    def find(self, doc, page, mae, a, b, ato):
        c = self.by.get((doc, str(page), mae, a, b, ato))
        if not c:
            c = self.by_ab.get((doc, str(page), a, b))
            if c and len({(x["kettei"], x["ji"]) for x in c}) != 1:
                c = None
        if c:
            x = next((x for x in c if (x["_file"], x["_gyo"]) not in self.used), c[0])
            self.used.add((x["_file"], x["_gyo"]))
            return x
        return None


# ---- c/c4.tsv（13.18 の「起票」の c4） ----
# 一覧表のコメント（読み手 d・e）の分かれた所：basho「comment <kihon_no>-<no> <n>：mae「…」ato「…」」、a・b は d・e の字
# 2冊の欄の項目の空白だけの違い（読み手 a・b）：basho「<ran>：mae「…」ato「…」」（前と後ろの字は nz の字）、a・b は空白の字
C4_FILE = "c4.tsv"
C4_USED = set()     # 最後の build で当てた c4 の行
RE_C4_COMMENT = re.compile(r"^comment ([1-4])-(\d+) (\d+)：mae「(.*)」ato「(.*)」$", re.S)
RE_C4_WS = re.compile(r"^(\S+)：mae「(.*)」ato「(.*)」$", re.S)
C4_PDF = "原典の PDF の文字の層"    # riyu がこの字で始まる空白の行は、PDF の文字の層で決めた（要人確認にしない）


def c4_rows(yomi):
    f = os.path.join(yomi.d, "c", C4_FILE)
    if not os.path.exists(f):
        return []
    out = []
    with open(f, encoding="utf-8", newline="") as fp:
        for i, r in enumerate(csv.DictReader(fp, delimiter="\t", quoting=csv.QUOTE_NONE)):
            r = {k: (v or "") for k, v in r.items()}
            r["_file"], r["_gyo"] = f"c/{C4_FILE}", str(i + 2)
            m = RE_C4_COMMENT.match(r["basho"])
            if m:
                r["_kind"] = "comment"
                r["_kn"], r["_no"], r["_n"], r["_mae"], r["_ato"] = m.groups()
            else:
                m = RE_C4_WS.match(r["basho"])
                r["_kind"] = "ws" if m else "?"
                if m:
                    r["_ran"], r["_mae"], r["_ato"] = m.groups()
            out.append(r)
    return out


def ws_soroe(K, doc, page, ran, xa, xb):
    """2人の欄の文（項目か、項目の区切りが違う欄のつないだ字）の、空白だけが違う所を c4 の行でそろえる。
    返り値 (xa, xb, notes)。c4 の行の前の字と後ろの字のあいだの空白が、a と b の字と同じときだけ当てる"""
    notes = []
    for c in getattr(K, "c4", []):
        if c["_kind"] != "ws" or c["doc"] != doc or c["page"] != str(page) or c["_ran"] != ran:
            continue
        fa, ia = flat_index(xa)
        fb, ib = flat_index(xb)
        if fa != fb:
            continue
        ks = [k for k in range(1, len(fa)) if fa[:k].endswith(c["_mae"]) and fa[k:].startswith(c["_ato"])]
        if len(ks) != 1:
            continue
        k = ks[0]
        ga, gb = xa[ia[k - 1] + 1:ia[k]], xb[ib[k - 1] + 1:ib[k]]
        if ga != c["a"] or gb != c["b"] or c["kettei"] not in ("a", "b"):
            continue
        w = ga if c["kettei"] == "a" else gb
        xa = xa[:ia[k - 1] + 1] + w + xa[ia[k]:]
        xb = xb[:ib[k - 1] + 1] + w + xb[ib[k]:]
        K.c4_used.add(c["_gyo"])
        where = f"{c['kettei']}。{c['_file']} の {c['_gyo']} 行"
        if c["riyu"].startswith(C4_PDF):
            notes.append(f"2人の読みが空白だけで違う所（a「{c['a']}」、b「{c['b']}」）を、原典の PDF の文字の層の空白で決めた（{where}）")
        else:
            notes.append(f"2人の読みが空白だけで違う所（a「{c['a']}」、b「{c['b']}」）を3人めの読みで決めた（{where}）")
    return xa, xb, notes


def comment_kettei(K, doc, page, kn, no, n, xd, xe):
    """一覧表のコメントの項目1つの、d と e の分かれた所を c4 の行で決める。返り値 (字か None, notes)"""
    notes = []
    for c in getattr(K, "c4", []):
        if c["_kind"] != "comment" or c["doc"] != doc or c["page"] != str(page) or \
                (c["_kn"], c["_no"], c["_n"]) != (kn, no, str(n)):
            continue
        pd, pe = c["_mae"] + c["a"] + c["_ato"], c["_mae"] + c["b"] + c["_ato"]
        if xd.count(pd) != 1 or xe.count(pe) != 1:
            continue
        k = c["kettei"]
        if k == "d":
            ji = c["a"]
        elif k == "e":
            ji = c["b"]
        elif k == "dochira-demo-nai" and c["ji"]:
            ji = c["ji"]
        else:
            ji = "〓" * (len(c["ji"]) if c["ji"] and set(c["ji"]) == {"〓"} else
                        (len(c["a"]) if len(c["a"]) == len(c["b"]) and c["a"] else 1))
        xd = xd.replace(pd, c["_mae"] + ji + c["_ato"])
        xe = xe.replace(pe, c["_mae"] + ji + c["_ato"])
        K.c4_used.add(c["_gyo"])
        where = f"{k}。{c['_file']} の {c['_gyo']} 行"
        if k in ("d", "e", "dochira-demo-nai") and (c["ji"] or k != "dochira-demo-nai"):
            notes.append(f"2人の読みが違う所（d「{c['a']}」、e「{c['b']}」）を3人めの読みで決めた（{where}）")
        else:
            notes.append(f"3人めの読みで読めない所（d「{c['a']}」、e「{c['b']}」）を「〓」にした（{where}）")
    if xd != xe:
        return None, notes
    return xd, notes


def page_flat(items):
    """欄の文の全部を nz でつないだ字と、項目ごとの始まり"""
    s, offs = "", []
    for (_, _, line) in items:
        offs.append(len(s))
        s += nz(line)
    return s, offs


def merge_bun(doc, page, A, Bb, K):
    """2人の欄の文（canon_bun）から、項目の行を作る。
    返り値：(rows [dict(ran, head, n, line, note)], katahou [(ran, 読み手, 項目の数)], heads {ran: (a の見出し, b の見出し)}, notes)"""
    rows, katahou, sheet_notes = [], [], []
    # 項目の字が空の項目（見出しだけの欄）は除く。両方の読みで見出しだけの欄は、heads に (「（見出しだけ）」) を入れる
    ea = {x[0] for x in A} - {x[0] for x in A if x[2]}
    eb = {x[0] for x in Bb} - {x[0] for x in Bb if x[2]}
    A = [x for x in A if x[2]]
    Bb = [x for x in Bb if x[2]]
    ra = [x[0] for x in A]
    rb = [x[0] for x in Bb]
    sa, sb = set(ra), set(rb)
    for r in sorted(sa - sb, key=RAN.index if all(x in RAN for x in sa - sb) else str):
        katahou.append((r, "a", ra.count(r)))
    for r in sorted(sb - sa, key=RAN.index if all(x in RAN for x in sb - sa) else str):
        katahou.append((r, "b", rb.count(r)))
    # ページの全体の字で、c に渡したのと同じ形の分かれた所を作る（c の mae と ato は、この字の並び）
    PA, offa = page_flat(A)
    PB, offb = page_flat(Bb)
    heads = {}
    for r in sorted(ea & eb, key=lambda x: RAN.index(x) if x in RAN else 99):
        heads[r] = ("（見出しだけ）", "（見出しだけ）")
    for r in sorted((ea | eb) - (ea & eb) - sa - sb, key=str):
        katahou.append((r, "a" if r in ea else "b", 0))
    for r in RAN + [MATOME_RAN]:
        if r not in sa or r not in sb:
            continue
        ia = [i for i, x in enumerate(A) if x[0] == r]
        ib = [i for i, x in enumerate(Bb) if x[0] == r]
        ha = sorted({A[i][1] for i in ia})
        hb = sorted({Bb[i][1] for i in ib})
        heads[r] = ("／".join(ha), "／".join(hb))
        if len(ia) == len(ib):
            pairs = list(zip(ia, ib))
            for n, (i, j) in enumerate(pairs, 1):
                xa, xb, wn = ws_soroe(K, doc, page, r, A[i][2], Bb[j][2])
                line, note = merge_item(doc, page, xa, xb, PA, offa[i], PB, offb[j], K)
                rows.append(dict(ran=r, head=A[i][1] if A[i][1] == Bb[j][1] else "", n=n, line=line,
                                 note="。".join(x for x in wn + [note] if x), _g={"line": (xa, xb, line)}))
        else:
            more, who = (ia, "a") if len(ia) > len(ib) else (ib, "b")
            src = A if who == "a" else Bb
            ja = "".join(A[i][2] for i in ia)
            jb = "".join(Bb[j][2] for j in ib)
            ja, jb, wn = ws_soroe(K, doc, page, r, ja, jb)
            line, note = merge_item(doc, page, ja, jb, PA, offa[ia[0]], PB, offb[ib[0]], K)
            note = "。".join(x for x in wn + [note] if x)
            base = f"項目の区切りは2人の読みで違う（a の {len(ia)}、b の {len(ib)}）。項目の数が多いほうの区切りで書いた"
            if line:
                joined = "".join(src[i][2] for i in more)
                cuts = [0]
                for i in more[:-1]:
                    cuts.append(cuts[-1] + len(src[i][2]))
                pos = [map_pos(joined, line, c) for c in cuts] + [len(line)]
                for n, i in enumerate(more, 1):
                    piece = line[pos[n - 1]:pos[n]]
                    # 区切る所が、そろえた空白に当たるとき：その読みの項目に無い頭と終わりの空白は、項目に入れない
                    if not src[i][2][:1].isspace():
                        piece = piece.lstrip()
                    if not src[i][2][-1:].isspace():
                        piece = piece.rstrip()
                    rows.append(dict(ran=r, head=src[i][1], n=n, line=piece,
                                     note="。".join(x for x in (base, note) if x),
                                     _g={"line": (piece, piece, piece)}))
            else:
                for n, i in enumerate(more, 1):
                    rows.append(dict(ran=r, head=src[i][1], n=n, line="",
                                     note=f"項目の区切りは2人の読みで違う（a の {len(ia)}、b の {len(ib)}）。{note}"))
    if any(x["ran"] == MATOME_RAN for x in rows):
        ha, hb = heads[MATOME_RAN]
        out = []
        for x in rows:
            if x["ran"] != MATOME_RAN:
                out.append(x)
                continue
            for r in ("dekiteinai", "konnan"):
                y = dict(x, ran=r, _g=dict(x.get("_g", {})))
                y["note"] = "。".join(v for v in (MATOME_NOTE.format(ha if ha == hb else f"{ha}」「{hb}"), x["note"]) if v)
                out.append(y)
        if len({(x["ran"], x["n"]) for x in out}) != len(out):
            raise ValueError("まとめた見出しの項目と、同じ欄の項目が重なる")
        rows = sorted(out, key=lambda x: RAN.index(x["ran"]))
    return rows, katahou, heads


def map_pos(x, y, i):
    """x の位置 i に当たる y の位置（x を y に変えた違いの外の位置）"""
    sm = difflib.SequenceMatcher(None, x, y, autojunk=False)
    for t, i1, i2, j1, j2 in sm.get_opcodes():
        if i1 <= i < i2 or (i == i1 and t == "insert"):
            return j1 + (i - i1 if t == "equal" else 0)
    return len(y)


def merge_item(doc, page, xa, xb, PA, oa, PB, ob, K):
    """項目1つ。(line, note)。2人の字が同じか、違う所がすべて c で決まったときだけ字を書く"""
    if xa == xb:
        return xa, ("読めない字「〓」がある" if "〓" in xa else "")
    fa, ia = flat_index(xa)
    fb, ib = flat_index(xb)
    sm = difflib.SequenceMatcher(None, fa, fb, autojunk=False)
    ops = [o for o in sm.get_opcodes() if o[0] != "equal"]
    outa, outb = xa, xb
    rep_a, rep_b = [], []
    notes = []
    unresolved = []
    for t, i1, i2, j1, j2 in ops:
        u, v = fa[i1:i2], fb[j1:j2]
        mae = PA[max(0, oa + i1 - 12):oa + i1]
        ato = PA[oa + i2:oa + i2 + 12]
        c = K.find(doc, page, mae, u, v, ato)
        if c is None:
            unresolved.append(f"a「{u}」、b「{v}」")
            continue
        sa_ = raw_span(xa, ia, i1, i2)
        sb_ = raw_span(xb, ib, j1, j2)
        k = c["kettei"]
        if k == "a":
            ra_, rb_ = xa[sa_[0]:sa_[1]], xa[sa_[0]:sa_[1]]
        elif k == "b":
            ra_, rb_ = xb[sb_[0]:sb_[1]], xb[sb_[0]:sb_[1]]
        elif k == "dochira-demo-nai" and c["ji"]:
            ra_ = rb_ = c["ji"]
        else:
            n = len(c["ji"]) if c["ji"] and set(c["ji"]) == {"〓"} else (len(u) if len(u) == len(v) and u else 1)
            ra_ = rb_ = "〓" * n
            notes.append(f"3人めの読みで読めない所（a「{u}」、b「{v}」）を「〓」にした（{c['_file']} の {c['_gyo']} 行）")
        rep_a.append((sa_, ra_))
        rep_b.append((sb_, rb_))
        if k in ("a", "b", "dochira-demo-nai") and c["ji"]:
            notes.append(f"2人の読みが違う所（a「{u}」、b「{v}」）を3人めの読みで決めた（{k}。{c['_file']} の {c['_gyo']} 行）")
        elif k in ("a", "b"):
            notes.append(f"2人の読みが違う所（a「{u}」、b「{v}」）を3人めの読みで決めた（{k}。{c['_file']} の {c['_gyo']} 行）")
    if unresolved:
        return "", "2人の読みが違う（" + "、".join(unresolved[:3]) + ("、ほか" if len(unresolved) > 3 else "") + \
            "）。3人めの読みに無い。書いていない"
    for (span, txt) in sorted(rep_a, key=lambda x: -x[0][0]):
        outa = outa[:span[0]] + txt + outa[span[1]:]
    for (span, txt) in sorted(rep_b, key=lambda x: -x[0][0]):
        outb = outb[:span[0]] + txt + outb[span[1]:]
    if outa != outb:
        d = first_diff(outa, outb)
        return "", f"2人の読みが、全角と半角か、空白か、「・」で違う（a「{d[0]}」、b「{d[1]}」）。書いていない"
    if "〓" in outa:
        notes.append("読めない字「〓」がある")
    return outa, "。".join(notes)


def first_diff(x, y):
    sm = difflib.SequenceMatcher(None, x, y, autojunk=False)
    for t, i1, i2, j1, j2 in sm.get_opcodes():
        if t != "equal":
            return x[max(0, i1 - 3):i2 + 3], y[max(0, j1 - 3):j2 + 3]
    return x, y


def apply_basho(rows, doc, page, K):
    """c の basho が字の並びでない行（c-basho.tsv）を当てる。返り値は当てた行の数と、当てられなかった行"""
    bad = []
    n = 0
    for b in K.basho:
        if b["doc"] != doc or b["page"] != str(page) or b["table"] != "senryaku1-bun":
            continue
        c = next((r for r in K.rows if r["_file"] == b["file"] and r["_gyo"] == b["gyo"]), None)
        if c is None:
            bad.append(f"{b['file']} の {b['gyo']} 行が無い")
            continue
        K.used.add((c["_file"], c["_gyo"]))
        tgt = [r for r in rows if r["ran"] == b["ran"] and str(r["n"]) == b["n"]]
        pat = b["mae"] + b["ji_mae"] + b["ato"]
        if len(tgt) != 1 or tgt[0]["line"].count(pat) != 1:
            bad.append(f"{b['file']} の {b['gyo']} 行：{b['ran']} {b['n']} に「{pat}」が1回だけでない")
            continue
        if c["kettei"] in ("a", "b", "dochira-demo-nai") and c["ji"]:
            r = tgt[0]
            r["line"] = r["line"].replace(pat, b["mae"] + c["ji"] + b["ato"])
            r["note"] = "。".join(x for x in (r["note"].replace("読めない字「〓」がある", "").strip("。"),
                                              f"2人とも読めなかった所（「{b['ji_mae']}」）を3人めの読みで決めた（{c['_file']} の {c['_gyo']} 行）")
                                  if x)
            if "〓" in r["line"]:
                r["note"] += "。読めない字「〓」がある"
            n += 1
    return n, bad


def kpi_kettei(K, doc, page, shihyo_n, nendo, col):
    """c の KPI の値の行。basho の字（「指標1 H27 の実績」など）から引く"""
    colj = {"mokuhyo": "目標", "jisseki": "実績", "tasseiritsu": "達成率"}[col]
    for r in K.rows:
        if r["doc"] != doc or r["page"] != str(page):
            continue
        m = re.match(r"^指標(\d+)", r["basho"])
        if not m or m.group(1) != str(shihyo_n):
            continue
        b = r["basho"]
        yb = nk(b)
        if nendo.startswith("基準値"):
            if "基準値" not in b:
                continue
        elif nendo.startswith("目標値"):
            if nk(nendo) not in yb:
                continue
        elif not re.search(r"(?<![0-9A-Z])" + nendo + r"(?![0-9])", yb) or "基準値" in b or "目標値" in b:
            continue
        if not re.search(colj + r"(の欄)?$", b.replace("の行の", "の")):
            continue
        K.used.add((r["_file"], r["_gyo"]))
        return r
    return None


# ---- 原典の文字の層を使える2冊の字の欄（13.18 の「原典の文字の層を使える2冊の字の欄」） ----
# 字の欄は、原典の文字（data/text_raw/）の字を採る。2人の読みは、ページの原典の文字の中の所を決めるのに使う。
# 空白は、原典の文字では決まらない（pdftotext は全角の空白の並びを半角の空白1つにする）ので、2人の読みの空白を使う。
GENTEN_DOCS = ("hyoka-h27-senryaku-kensho-2", "hyoka-r2-senryaku-kensho", "hyoka-h27-senryaku-kensho")
GENTEN_COLS = {"sheet": ("kihon", "name"), "kpi": ("shihyo", "mokuhyo_ji", "jisseki_ji", "tasseiritsu_ji", "tani"),
               "bun": ("line",), "tantou": ("ji",), "comment": ("line",)}
GENTEN_FUZZY_MIN = 8      # これより短い字は、字の並びが同じ所だけで引く
GENTEN_MATCH = 0.9        # 近い並びで引くとき、読みの字のうち原典の文字と同じ字の割合の下限


def nmap(s):
    """NFKC にし空白を除いた字と、字ごとのもとの位置"""
    out, idx = [], []
    for i, ch in enumerate(s or ""):
        if ch.isspace():
            continue
        for x in nk(ch):
            if not x.isspace():
                out.append(x)
                idx.append(i)
    return "".join(out), idx


def with_ws(t, r):
    """原典の文字の字 t（空白なし）に、読み r の空白を、同じ所に入れる"""
    tn, tidx = nmap(t)
    rn, _ = nmap(r)
    runs, k, cur = [], 0, ""
    for ch in r:
        if ch.isspace():
            cur += ch
            continue
        if cur:
            runs.append((k, cur))
            cur = ""
        k += len(nmap(ch)[0])
    out = t
    for k, run in sorted(runs, key=lambda x: -x[0]):
        pt = map_pos(rn, tn, k)
        pos = tidx[pt] if pt < len(tidx) else len(t)
        out = out[:pos] + run + out[pos:]
    return out


class Genten:
    def __init__(self, root):
        self.root = root
        self.c = {}

    def page(self, doc, page):
        k = (doc, int(page))
        if k not in self.c:
            if doc not in self.c:
                path = os.path.join(self.root, "data", "text_raw", doc + ".txt")
                with open(path, encoding="utf-8") as fp:
                    self.c[doc] = fp.read().split("\f")
            P = self.c[doc]
            L = [x.strip() for x in P[int(page) - 1].split("\n")] if 1 <= int(page) <= len(P) else []
            raw = "\n".join(L)
            pn, idx = nmap(raw)
            self.c[k] = (raw, pn, idx)
        return self.c[k]

    def chars(self, doc, page, span):
        raw, pn, idx = self.page(doc, page)
        i, j = span
        return re.sub(r"\s+", "", raw[idx[i]:idx[j - 1] + 1])

    def place(self, doc, page, cand, mae=""):
        """読み cand の、ページの原典の文字の中の所（NFKC にし空白を除いた字の位置 (i, j)）と、決まらないときの理由"""
        raw, pn, idx = self.page(doc, page)
        cn, _ = nmap(cand)
        mn, _ = nmap(mae)
        if not cn:
            return None, "読みの字が無い"
        hits, s = [], 0
        while True:
            i = pn.find(mn + cn, s)
            if i < 0:
                break
            hits.append((i + len(mn), i + len(mn) + len(cn)))
            s = i + 1
        if hits:
            if len({self.chars(doc, page, h) for h in hits}) == 1:
                return hits[0], ""
            return None, "原典の文字に同じ字の並びが2か所以上あり、字の形が違う"
        if len(cn) < GENTEN_FUZZY_MIN or mn:
            return None, "原典の文字に同じ字の並びが無い"
        m = difflib.SequenceMatcher(None, pn, cn, autojunk=False).find_longest_match(0, len(pn), 0, len(cn))
        lo, hi = max(0, m.a - m.b - 20), min(len(pn), m.a + (len(cn) - m.b) + 20)
        blocks = [b for b in difflib.SequenceMatcher(None, pn[lo:hi], cn, autojunk=False).get_matching_blocks() if b.size]
        if not blocks or sum(b.size for b in blocks) < GENTEN_MATCH * len(cn):
            return None, "原典の文字に近い字の並びが無い"
        b0, b1 = blocks[0], blocks[-1]
        i = max(0, lo + b0.a - b0.b)
        j = min(len(pn), lo + b1.a + b1.size + (len(cn) - b1.b - b1.size))
        return (i, j), ""

    def ji(self, doc, page, a, b, maes=None):
        """(原典の文字の字, 決まらないときの理由)"""
        res, why = {}, ""
        for who, v in (("a", a), ("b", b)):
            if not v:
                continue
            pl = None
            for mae in (maes or []) + [""]:
                pl, why = self.place(doc, page, v, mae)
                if pl:
                    break
            if pl:
                res[who] = (pl, with_ws(self.chars(doc, page, pl), v))
        if not res:
            return None, why or "読みの字が無い"
        if len({x[0] for x in res.values()}) > 1:
            return None, "2人の読みが、原典の文字の別の所に当たる"
        if len({x[1] for x in res.values()}) > 1:
            return None, "2人の読みが空白だけで違う（空白は原典の文字では決まらない）"
        return next(iter(res.values()))[1], ""


def drop_notes(note, col):
    """原典の文字の字を採った欄の、2人の読みの違いの注を除く"""
    base = col[:-3] if col.endswith("_ji") else col
    pats = [r"2人の読みが違う（.*?）。3人めの読みに無い。書いていない",
            r"2人の読みが、全角と半角か、空白か、「・」で違う（a「.*?」、b「.*?」）。書いていない",
            re.escape(base) + r" は2人の読みが違う（a「.*?」、b「.*?」）。書いていない"]
    if col == "tani":
        pats += [r"(mokuhyo|jisseki|tasseiritsu) の単位 は2人の読みが違う（a「.*?」、b「.*?」）。書いていない"]
    for p in pats:
        note = re.sub(p, "", note)
    return "。".join(x for x in note.split("。") if x)


def apply_genten(T, root, lst):
    """原典の文字の層を使える2冊の字の欄を、原典の文字の字にする。返り値は欄ごとの数"""
    G = Genten(root)
    cnt = {}
    for t, cols in GENTEN_COLS.items():
        table = "senryaku1-" + ("ichiran-comment" if t == "comment" else t)
        for r in T[t]:
            g = r.get("_g") or {}
            if r["doc"] not in GENTEN_DOCS:
                continue
            for col in cols:
                if col not in g:
                    continue
                a, b, merged = g[col][:3]
                maes = g[col][3] if len(g[col]) > 3 else None
                if not a and not b:
                    continue
                name = col[:-3] if col.endswith("_ji") else col
                val, why = G.ji(r["doc"], r["page"], a, b, maes)
                if val is None:
                    cnt["kimaranai"] = cnt.get("kimaranai", 0) + 1
                    r["note"] = "。".join(x for x in (r["note"], f"{name} は原典の文字で引けない（{why}）") if x)
                    lst("原典の文字で引けない", r["doc"], r["page"], f"{table} {col}",
                        f"{why}。a「{a}」、b「{b}」")
                    continue
                if val == merged:
                    cnt["onaji"] = cnt.get("onaji", 0) + 1
                    continue
                r[col] = val
                note = drop_notes(r["note"], col)
                if "〓" not in val:
                    note = "。".join(x for x in note.split("。") if x != "読めない字「〓」がある")
                ya = a if a == b else ""
                if ya and nz(ya) != nz(val):
                    d = first_diff(ya, val)
                    kind = "chigau"
                    msg = f"{name} は原典の文字の字を採った（2人の読み「{d[0]}」、原典の文字「{d[1]}」。2人の読みと原典の文字が違う）"
                elif ya:
                    d = first_diff(ya, val)
                    kind = "haba"
                    msg = f"{name} は原典の文字の字にした（2人の読み「{d[0]}」、原典の文字「{d[1]}」。全角と半角・空白・「・」だけの違い）"
                else:
                    da, db = first_diff(a, val), first_diff(b, val)
                    if nz(a) == nz(val) or nz(b) == nz(val):
                        kind = "wakare-haba"
                        msg = f"{name} は2人の読みが違う所（a「{da[0]}」、b「{db[0]}」）を原典の文字の字「{da[1] if a != val else db[1]}」で決めた"
                    else:
                        kind = "wakare-chigau"
                        msg = f"{name} は原典の文字の字を採った（a「{da[0]}」、b「{db[0]}」、原典の文字「{da[1]}」。" \
                              "2人の読みと原典の文字が違う）"
                cnt[kind] = cnt.get(kind, 0) + 1
                r["note"] = "。".join(x for x in (note, msg) if x)
                if t == "kpi" and col.endswith("_ji") and RE_NUMONLY.match(val):
                    lst("原典の文字で引けない", r["doc"], r["page"], f"{table} {col}", f"原典の文字の字「{val}」が数の字")
    return cnt


# ---- 文字の層の無い4冊の、直して読んだ字の確かめ（13.18 の「c3」） ----
# 2人の読みが同じ字のうち、OCR の下書きと違う所の候補を、3人めが画像で1字ずつ確かめたもの（c/c3.tsv）。
# 列は c1・c2 と同じ。a は2人の読みの字、b は OCR の下書きの字。basho は「<ran> <n>：mae「<前の字>」ato「<後ろの字>」」
# （前の字と後ろの字は、表の項目の字のまま）。kettei が b・dochira-demo-nai で ji があれば、その字にする。
C3_FILE = "c3.tsv"
RE_C3_BASHO = re.compile(r"^(\S+) (\d+)：mae「(.*)」ato「(.*)」$", re.S)


def c3_rows(yomi):
    f = os.path.join(yomi.d, "c", C3_FILE)
    if not os.path.exists(f):
        return []
    with open(f, encoding="utf-8", newline="") as fp:
        out = []
        for i, r in enumerate(csv.DictReader(fp, delimiter="\t", quoting=csv.QUOTE_NONE)):
            r = {k: (v or "") for k, v in r.items()}
            r["_file"], r["_gyo"] = f"c/{C3_FILE}", str(i + 2)
            out.append(r)
        return out


def apply_c3(T, yomi, lst):
    """返り値は kettei ごとの数"""
    cnt = {}
    rows = {(r["doc"], r["page"], r["ran"], r["n"]): r for r in T["bun"]}
    for c in c3_rows(yomi):
        m = RE_C3_BASHO.match(c["basho"])
        r = rows.get((c["doc"], c["page"], m.group(1), m.group(2))) if m else None
        if r is None:
            lst("c を当てられない", c["doc"], c["page"], "", f"{c['_file']} の {c['_gyo']} 行：項目が無い")
            continue
        pat = m.group(3) + c["a"] + m.group(4)
        if r["line"].count(pat) != 1:
            lst("c を当てられない", c["doc"], c["page"], f"{r['ran']} {r['n']}",
                f"{c['_file']} の {c['_gyo']} 行：「{pat}」が項目に1回だけでない")
            continue
        k = c["kettei"]
        cnt[k] = cnt.get(k, 0) + 1
        where = f"{c['_file']} の {c['_gyo']} 行"
        if k in ("b", "dochira-demo-nai") and c["ji"]:
            r["line"] = r["line"].replace(pat, m.group(3) + c["ji"] + m.group(4))
            msg = f"2人の読みが同じ所（「{c['a']}」。OCR の下書きは「{c['b']}」）を、3人めの読みで画像の字「{c['ji']}」にした（{k}。{where}）"
        elif k == "a":
            msg = f"2人の読みが同じ所（「{c['a']}」）は、OCR の下書き（「{c['b']}」）と違うので画像で確かめ、2人の読みのとおりだった（{where}）"
        else:
            msg = f"2人の読みが同じ所（「{c['a']}」。OCR の下書きは「{c['b']}」）は、画像で確かめたが読めなかった（{k}。{where}）。" \
                  "2人の読みのまま"
        r["note"] = "。".join(x for x in (r["note"], msg) if x)
    return cnt


# ---- 文字の層の無い4冊の、読み手 f の直さずに写す読み（13.18 の「直さずに写す読み直し」） ----
# f/<資料の id>-p<ページ>.json を表の字と字の並びで比べ、違う所を c/c5.tsv（画像で決めたもの）で決める。
F_DOCS = ("hyoka-h28-senryaku-kensho", "hyoka-h28-senryaku-kensho-2", "hyoka-h28-senryaku-kensho-3",
          "hyoka-h29-senryaku-kensho-2", "hyoka-h29-senryaku-kensho-3", "hyoka-h30-senryaku-kensho-2",
          "hyoka-r1-senryaku-kensho-2")
C5_FILE = "c5.tsv"
RE_C5_BASHO = re.compile(r"^(\S+(?: \d+)?)：mae「(.*)」ato「(.*)」$", re.S)
RE_F_HEAD = re.compile(r"^[《≪]?[^《》≪≫]*[》≫]$")
KARA = "\x00"    # 表に字の無い項目（比べない）


def f_sq(s):
    return re.sub(r"\s+", "", s or "")


def f_canon(d):
    """f の読みを、{name, shihyo:[(名前, 単位)], tantou:[字], bun:{ran: [項目の字]}} にそろえる。"""
    bun = {}
    cur = None
    for b in d.get("bun") or []:
        lab, line = str(b.get("ran") or ""), str(b.get("line") or "")
        if lab in ("④", "⑤"):
            if RE_F_HEAD.match(line.strip()):
                cur = ran_of(lab + line.strip())
                bun.setdefault(cur, [])
                continue
            bun.setdefault(cur or ("n4" if lab == "④" else "n5"), []).append(line)
            continue
        cur = None
        L = lab.replace("≪", "《").replace("≫", "》")
        if "できていない" in L and "困難" in L:
            bun.setdefault("dekiteinai", []).append(line)
            bun.setdefault("konnan", []).append(line)
            continue
        r = ran_of(lab)
        if r in ("?", "minaoshi"):
            continue
        bun.setdefault(r, []).append(line)
    shihyo = []
    for x in d.get("shihyo") or []:
        x = str(x)
        if "｜" in x:
            nm, _, un = x.partition("｜")
        elif "／" in x:
            nm, _, un = x.rpartition("／")
        else:
            nm, un = x, ""
        shihyo.append((nm, "" if un.strip() == "（単位の字なし）" else un))
    tantou = [str(t.get("ji") if isinstance(t, dict) else t or "") for t in d.get("tantou") or []]
    return dict(name=str(d.get("name") or ""), shihyo=shihyo, tantou=tantou, bun=bun)


def f_spans(ts, fs):
    """表の字 ts と f の字 fs の違う所 [(i1, i2, j1, j2)]"""
    sm = difflib.SequenceMatcher(None, ts, fs, autojunk=False)
    return [(i1, i2, j1, j2) for op, i1, i2, j1, j2 in sm.get_opcodes() if op != "equal"]


def f_join(lines):
    """項目の字をつなぐ。返り値 (つないだ字, [(項目の番号, 行の中の位置)]（つないだ字の1字ずつ）)"""
    t, pos = "", []
    for k, line in enumerate(lines):
        if not line:
            t += KARA
            pos.append((k, -1))
            continue
        s = line.strip()
        off = line.index(s) if s else 0
        if s.startswith("・"):
            s, off = s[1:], off + 1
        for i, ch in enumerate(s):
            if not ch.isspace():
                t += ch
                pos.append((k, off + i))
    return t, pos


def f_fields(T):
    """4冊の表の、f と比べる所。{(doc, page): {欄: (種類, 行の並び)}}"""
    out = {}
    for r in T["sheet"]:
        if r["doc"] in F_DOCS:
            out.setdefault((r["doc"], r["page"]), {})
            if r["page"] == r["sheet_page"] or r["doc"] not in F_DOCS[:3]:
                out[(r["doc"], r["page"])]["name"] = ("name", [r])
    for r in T["kpi"]:
        if r["doc"] in F_DOCS:
            out.setdefault((r["doc"], r["page"]), {}).setdefault(f"kpi {r['shihyo_n']}", ("kpi", []))[1].append(r)
    for r in T["tantou"]:
        if r["doc"] in F_DOCS:
            out.setdefault((r["doc"], r["page"]), {})[f"tantou {r['n']}"] = ("tantou", [r])
    for r in T["bun"]:
        if r["doc"] in F_DOCS:
            out.setdefault((r["doc"], r["page"]), {}).setdefault(r["ran"], ("bun", []))[1].append(r)
    for v in out.values():
        for k, (kind, rows) in v.items():
            if kind == "bun":
                rows.sort(key=lambda r: int(r["n"]))
    return out


def f_pairs(T, Y):
    """表と f の、比べる組。[(doc, page, 欄, 表の字, f の字, 行の並び, 表の字の位置)]。表に字の無い所は比べない。
    比べられない所（指標や担当部署の欄の数が違う、片方だけにある欄）は、2つめの返り値"""
    P, bad = [], []
    F = f_fields(T)
    for (doc, page), fl in sorted(F.items(), key=lambda x: (x[0][0], int(x[0][1]))):
        d = Y.load("f", doc, page)
        if d is None:
            bad.append((doc, page, "f の読みが無い"))
            continue
        if d.get("shurui") != "シート":
            if any(k for k in fl):
                bad.append((doc, page, "f は「そのほか」とした"))
            continue
        x = f_canon(d)
        if "name" in fl:
            r = fl["name"][1][0]
            P.append((doc, page, "name", f_sq(r["name"]), f_sq(x["name"]), [r], None))
        ns = sorted([k for k in fl if k.startswith("kpi ")], key=lambda k: int(k.split()[1]))
        if len(ns) != len(x["shihyo"]):
            bad.append((doc, page, f"指標の数が違う（表 {len(ns)}、f {len(x['shihyo'])}）"))
        for k, (nm, un) in zip(ns, x["shihyo"]):
            rows = fl[k][1]
            n = k.split()[1]
            if rows[0]["shihyo"]:
                P.append((doc, page, f"shihyo {n}", f_sq(rows[0]["shihyo"]), f_sq(nm), rows, None))
            tanis = [r["tani"] for r in rows if r["shu"] != "kijun"] or [rows[0]["tani"]]
            if any(r["tani"] for r in rows):
                if f_sq(un) in {f_sq(r["tani"]) for r in rows}:
                    P.append((doc, page, f"tani {n}", f_sq(un), f_sq(un), rows, None))
                else:
                    t0 = max(tanis, key=lambda t: (tanis.count(t), -tanis.index(t)))
                    P.append((doc, page, f"tani {n}", f_sq(t0), f_sq(un), rows, None))
        ts = sorted([k for k in fl if k.startswith("tantou ")], key=lambda k: int(k.split()[1]))
        if len(ts) != len(x["tantou"]):
            bad.append((doc, page, f"担当部署の欄の数が違う（表 {len(ts)}、f {len(x['tantou'])}）"))
        for k, ji in zip(ts, x["tantou"]):
            r = fl[k][1][0]
            P.append((doc, page, k, f_sq(r["ji"]), f_sq(ji), [r], None))
        fb = {k: v for k, v in x["bun"].items()}
        tr = [k for k in fl if fl[k][0] == "bun"]
        fo = [r for r in fb if r not in tr and fb[r]]
        to = [r for r in tr if r not in fb]
        for r in fo:
            if not to:
                break
            best = max(to, key=lambda t: difflib.SequenceMatcher(
                None, "".join(y["line"] for y in fl[t][1]), "".join(fb[r]), autojunk=False).ratio())
            bad.append((doc, page, f"欄の名前が違う（表 {best}、f {r}）。字を比べた"))
            fb[best] = fb.pop(r)
            to.remove(best)
        for ran in sorted(set(tr) | {k for k in fb if fb[k]}):
            if ran not in tr:
                bad.append((doc, page, f"欄 {ran} は f だけにある（{len(fb[ran])} 項目）"))
                continue
            if ran not in fb:
                bad.append((doc, page, f"欄 {ran} は表だけにある"))
                continue
            rows = fl[ran][1]
            t, pos = f_join([y["line"] for y in rows])
            f_, _ = f_join(fb[ran])
            P.append((doc, page, ran, t, f_.replace(KARA, ""), rows, pos))
    return P, bad


def f_hikaku(T, Y):
    """表と f の違う所の一覧 [dict(doc, page, ran, i1, i2, mae, a, b, ato, haba)] と、比べた数と、比べられない所。
    3つの読みがそろって同じ行の note に「f の読みとも同じ」を書く（13.18）。"""
    P, bad = f_pairs(T, Y)
    D = []
    cnt = {}
    for doc, page, ran, ts, fs, rows, pos in P:
        sp = f_spans(ts, fs)
        kind = "bun" if pos is not None else ran.split()[0]
        sp2 = []
        for i1, i2, j1, j2 in sp:
            if KARA in ts[i1:i2]:
                continue
            sp2.append((i1, i2))
            a, b = ts[i1:i2], fs[j1:j2]
            D.append(dict(doc=doc, page=page, ran=ran, i1=i1, i2=i2, a=a, b=b, mae=ts[max(0, i1 - 40):i1],
                          ato=ts[i2:i2 + 40], haba=nk(a) == nk(b), ts=ts, fs=fs, j1=j1, j2=j2))
        if kind == "bun":
            n = len({k for k, c in pos if c >= 0})
            cnt[(doc, "bun")] = cnt.get((doc, "bun"), 0) + n
            for k, row in enumerate(rows):
                if not row["line"]:
                    continue
                idx = [i for i, (kk, c) in enumerate(pos) if kk == k]
                lo, hi = idx[0], idx[-1] + 1
                touch = any((i1 < hi and i2 > lo) or (i1 == i2 and lo <= i1 <= hi) for i1, i2 in sp2)
                if not touch:
                    row["note"] = "。".join(x for x in (row["note"], "f の読みとも同じ") if x)
        else:
            cnt[(doc, kind)] = cnt.get((doc, kind), 0) + 1
            if not sp:
                if kind == "name":
                    rows[0]["note"] = "。".join(x for x in (rows[0]["note"], "name は f の読みとも同じ") if x)
                elif kind == "tantou":
                    rows[0]["note"] = "。".join(x for x in (rows[0]["note"], "f の読みとも同じ") if x)
    # KPI：指標名と単位が両方とも同じ指標の行
    same = {}
    for doc, page, ran, ts, fs, rows, pos in P:
        if ran.startswith(("shihyo ", "tani ")):
            k = (doc, page, ran.split()[1])
            same[k] = same.get(k, True) and ts == fs
    for r in T["kpi"]:
        if same.get((r["doc"], r["page"], r["shihyo_n"])) and r["tani"] and r["shihyo"]:
            r["note"] = "。".join(x for x in (r["note"], "shihyo・tani は f の読みとも同じ") if x)
    return D, cnt, bad


def c5_rows(yomi):
    f = os.path.join(yomi.d, "c", C5_FILE)
    if not os.path.exists(f):
        return []
    with open(f, encoding="utf-8", newline="") as fp:
        out = []
        for i, r in enumerate(csv.DictReader(fp, delimiter="\t", quoting=csv.QUOTE_NONE)):
            r = {k: (v or "") for k, v in r.items()}
            r["_file"], r["_gyo"] = f"c/{C5_FILE}", str(i + 2)
            out.append(r)
        return out


def c5_note(c, kettei=None):
    k = kettei or c["kettei"]
    where = f"{c['_file']} の {c['_gyo']} 行"
    head = f"表の字「{c['a']}」と読み手 f の字「{c['b']}」が違う所"
    if k in ("b", "dochira-demo-nai"):
        return f"{head}を、画像の字「{c['ji']}」にした（{k}。{where}）"
    if k == "a":
        return f"{head}を画像で確かめ、表の字のとおりだった（{where}）"
    if k == "yomenai":
        return f"{head}は、画像で確かめたが決められなかった（yomenai。{where}）。表の字のまま"
    return f"{head}は、画像で見分けられない（miwakerarenai。{where}）。表の字のまま"


def haba_dake(a, b):
    """違いが字の幅だけ（NFKC で同じ字。「〜」と「～」を含む）"""
    w = lambda x: nk(x.replace("〜", "～"))
    return a != b and w(a) == w(b)


def f_nendo(doc):
    return doc.split("-")[1]


def haba_kimeru(T, rows):
    """全角か半角かを画像で見分けられない所（kettei miwakerarenai で、幅だけの違い）の字を、決まりで選ぶ（13.18）。
    rows は c5 の行（_ran を付けたもの）。返り値 {行の番号: (字, 表の字の数, f の字の数)}"""
    out = {}
    places = [c for c in rows if c["kettei"] == "miwakerarenai" and haba_dake(c["a"], c["b"])]
    tani_ex = {(c["doc"], c["page"], c["_ran"].split()[1]) for c in places if c["_ran"].startswith("tani ")}
    tani = {}
    for r in T["kpi"]:
        if r["doc"] in F_DOCS and r["shu"] != "kijun":
            tani.setdefault((r["doc"], r["page"], r["shihyo_n"]), []).append(r["tani"])
    for c in places:
        y = f_nendo(c["doc"])
        if c["_ran"].startswith("tani "):
            texts = [max(v, key=v.count) for k, v in tani.items() if f_nendo(k[0]) == y and k not in tani_ex]
            sub = {}
        else:
            texts = [r["line"] for r in T["bun"] if r["doc"] in F_DOCS and f_nendo(r["doc"]) == y]
            sub = {}
            for d in places:
                if not d["_ran"].startswith(("tani ", "name", "shihyo ", "tantou ")) and f_nendo(d["doc"]) == y:
                    sub[d["a"]] = sub.get(d["a"], 0) + 1
        na = sum(t.count(c["a"]) for t in texts) - sub.get(c["a"], 0)
        nb = sum(t.count(c["b"]) for t in texts) - sub.get(c["b"], 0)
        out[c["_gyo"]] = (c["a"] if na >= nb else c["b"], na, nb)
    return out


def c5_note_haba(c, ji, na, nb):
    where = f"{c['_file']} の {c['_gyo']} 行"
    head = f"表の字「{c['a']}」と読み手 f の字「{c['b']}」の違いは字の幅だけで、全角か半角かは画像で見分けられない（miwakerarenai。{where}）"
    if na == nb:
        return f"{head}。その報告書のほかの所は「{c['a']}」{na}・「{c['b']}」{nb}で同じ数のため、2人の読み a・b の字「{ji}」にした"
    return f"{head}。その報告書のほかの所で多いほうの字「{ji}」にした（「{c['a']}」{na}・「{c['b']}」{nb}）"


def apply_c5(T, yomi, lst):
    """返り値は kettei ごとの数"""
    cnt = {}
    P, _ = f_pairs(T, yomi)
    pairs = {(doc, page, ran): (ts, rows, pos) for doc, page, ran, ts, fs, rows, pos in P}
    todo = {}
    C5 = c5_rows(yomi)
    for c in C5:
        m = RE_C5_BASHO.match(c["basho"])
        c["_ran"] = m.group(1) if m else ""
    HB = haba_kimeru(T, C5)
    for c in C5:
        m = RE_C5_BASHO.match(c["basho"])
        k = c["kettei"]
        if not m or k not in ("a", "b", "dochira-demo-nai", "yomenai", "miwakerarenai") or \
                (k == "dochira-demo-nai" and not c["ji"]):
            lst("c5 を当てられない", c["doc"], c["page"], c["basho"], f"{c['_file']} の {c['_gyo']} 行：形が違う")
            continue
        ran, mae, ato = m.groups()
        key = (c["doc"], c["page"], ran)
        x = pairs.get(key)
        if x is None:
            lst("c5 を当てられない", c["doc"], c["page"], c["basho"], f"{c['_file']} の {c['_gyo']} 行：欄が無い")
            continue
        ts, rows, pos = x
        pat = mae + c["a"] + ato
        if ran.startswith("tani "):
            hit = [r for r in rows if f_sq(r["tani"]).count(pat) == 1]
            if not hit:
                lst("c5 を当てられない", c["doc"], c["page"], c["basho"], f"{c['_file']} の {c['_gyo']} 行：単位の字に無い")
                continue
            if k in ("b", "dochira-demo-nai"):
                lst("c5 を当てられない", c["doc"], c["page"], c["basho"],
                    f"{c['_file']} の {c['_gyo']} 行：単位の字を変える決め方は、まだ道具に無い")
                continue
            for r in hit:
                if c["_gyo"] in HB:
                    ji, na, nb = HB[c["_gyo"]]
                    if ji != c["a"]:
                        v = f_sq(r["tani"])
                        r["tani"] = v.replace(pat, mae + ji + ato, 1)
                    msg = c5_note_haba(c, ji, na, nb)
                else:
                    msg = c5_note(c)
                r["note"] = "。".join(y for y in (r["note"], msg) if y)
            cnt[k] = cnt.get(k, 0) + 1
            continue
        if ts.count(pat) != 1:
            lst("c5 を当てられない", c["doc"], c["page"], c["basho"], f"{c['_file']} の {c['_gyo']} 行：「{pat}」が欄に1回だけでない")
            continue
        i1 = ts.index(pat) + len(mae)
        todo.setdefault(key, []).append((i1, i1 + len(c["a"]), c))
    for key, lst_ in todo.items():
        ts, rows, pos = pairs[key]
        for i1, i2, c in sorted(lst_, key=lambda x: -x[0]):
            k = c["kettei"]
            cnt[k] = cnt.get(k, 0) + 1
            new = c["b"] if k == "b" else c["ji"]
            msg = c5_note(c)
            if c["_gyo"] in HB:
                new, na, nb = HB[c["_gyo"]]
                msg = c5_note_haba(c, new, na, nb)
                if new != c["a"]:
                    k = "b"   # 字を置き換える
            if pos is None:
                r = rows[0]
                col = "name" if key[2] == "name" else ("shihyo" if key[2].startswith("shihyo") else "ji")
                if k in ("b", "dochira-demo-nai"):
                    tgt = rows if col == "shihyo" else [r]
                    for rr in tgt:
                        v = f_sq(rr[col])
                        rr[col] = v[:i1] + new + v[i2:]
                for rr in (rows if col == "shihyo" else [r]):
                    rr["note"] = "。".join(y for y in (rr["note"], msg) if y)
                continue
            # 欄の項目：つないだ字の位置を、項目と行の中の位置に戻す
            if i2 > i1:
                ks = {pos[i][0] for i in range(i1, i2)}
                k0 = pos[i1][0]
                if len(ks) != 1:
                    lst("c5 を当てられない", c["doc"], c["page"], c["basho"],
                        f"{c['_file']} の {c['_gyo']} 行：違う所が項目をまたぐ")
                    continue
                c0, c1 = pos[i1][1], pos[i2 - 1][1] + 1
            else:
                if i1 > 0 and pos[i1 - 1][1] >= 0:
                    k0, c0 = pos[i1 - 1][0], pos[i1 - 1][1] + 1     # 前の字の後ろに入れる
                else:
                    k0, c0 = pos[i1][0], pos[i1][1]
                c1 = c0
            r = rows[k0]
            if k in ("b", "dochira-demo-nai"):
                r["line"] = r["line"][:c0] + new + r["line"][c1:]
            r["note"] = "。".join(y for y in (r["note"], msg) if y)
    cnt["haba"] = len(HB)
    return cnt


# 表に字の無い項目を、読み手 f の読みと画像で決めたもの（c/c6.tsv。13.18）
C6_FILE = "c6.tsv"
RE_C6_BASHO = re.compile(r"^(\S+) (\d+)$")
C6_ONAJI = "ji は f の字と同じで、2人の読みの片方とも同じ"


def apply_c6(T, yomi, lst):
    """返り値は kettei ごとの数"""
    cnt = {}
    f = os.path.join(yomi.d, "c", C6_FILE)
    if not os.path.exists(f):
        return cnt
    with open(f, encoding="utf-8", newline="") as fp:
        C6 = [{k: (v or "") for k, v in r.items()} for r in csv.DictReader(fp, delimiter="\t", quoting=csv.QUOTE_NONE)]
    rows = {(r["doc"], r["page"], r["ran"], r["n"]): r for r in T["bun"]}
    for i, c in enumerate(C6):
        where = f"c/{C6_FILE} の {i + 2} 行"
        m = RE_C6_BASHO.match(c["basho"])
        k = c["kettei"]
        r = rows.get((c["doc"], c["page"], m.group(1), m.group(2))) if m else None
        if r is None or r["line"] or k not in ("f", "a", "b", "dochira-demo-nai", "miwakerarenai", "yomenai"):
            lst("c6 を当てられない", c["doc"], c["page"], c["basho"], f"{where}：表に字の無い項目でないか、形が違う")
            continue
        cnt[k] = cnt.get(k, 0) + 1
        if k == "yomenai":
            r["note"] = "。".join(y for y in (r["note"], f"表に字の無い項目を、読み手 f の読みと画像で確かめたが、決められない所がある"
                                                             f"（yomenai。{where}）") if y)
            continue
        ji = c["ji"]
        if nz(ji) not in (nz(c["a"]), nz(c["b"])):
            lst("c6 を当てられない", c["doc"], c["page"], c["basho"], f"{where}：ji の字が a・b の字と違う")
            continue
        fd = yomi.load("f", c["doc"], int(c["page"]))
        fj = f_sq("".join(f_canon(fd)["bun"].get(r["ran"], []))) if fd else ""
        if k == "f" and f_sq(ji) not in fj:
            lst("c6 を当てられない", c["doc"], c["page"], c["basho"], f"{where}：kettei は f だが、ji の字が f の欄の字に無い")
            continue
        r["line"] = ji
        note = re.sub(r"。?書いていない", "", r["note"])
        msg = f"表に字の無かった項目を、読み手 f の読みと画像で決めた（{k}。{where}）"
        if f_sq(ji) in fj and ji in (c["a"], c["b"]):
            msg += "。" + C6_ONAJI
        r["note"] = "。".join(y for y in (note, msg) if y)
    return cnt


# ---- 起票 ----

def note_diff(col, a, b):
    return f"{col} は2人の読みが違う（a「{a}」、b「{b}」）。書いていない"


def build(root):
    """読みから表を作る。返り値 dict（表の名前 → 行の並び）と、一覧（片方だけの欄、c を当てられなかった所など）"""
    Y = Yomi(root)
    K = Kettei(Y)
    T = {k: [] for k in ("sheet", "kpi", "bun", "tantou", "ichiran", "comment", "minaoshi")}
    L = []    # 一覧：dict(kind, doc, page, where, note)

    def lst(kind, doc, page, where, note):
        L.append(dict(kind=kind, doc=doc, page=str(page), where=where, note=note))
    for nendo, doc, left, pages in sheet_pages():
        left_sheet = None
        for p in pages:
            a, b = Y.load("a", doc, p), Y.load("b", doc, p)
            if a is None or b is None:
                lst("読みが無い", doc, p, "", "a か b の読みが無い")
                continue
            sa, sb = a.get("sheet") or {}, b.get("sheet") or {}
            row = dict(doc=doc, page=str(p), sheet_page=str(left), insatsu_page="", kihon_no="", kihon="", no="",
                       name="", nendo="", shihyo_su="", kekka="", note="")
            notes = []
            for c, va, vb in (("insatsu_page", a.get("insatsu_page"), b.get("insatsu_page")),
                              ("kekka", sa.get("kekka"), sb.get("kekka"))):
                va, vb = str(va or "").strip(), str(vb or "").strip()
                if va == vb:
                    row[c] = va
                else:
                    notes.append(note_diff(c, va, vb))
            if p == left:
                row["_g"] = {c: (str(sa.get(c) or "").strip(), str(sb.get(c) or "").strip(), None)
                             for c in ("kihon", "name")}
                for c in ("kihon_no", "kihon", "no", "name"):
                    va, vb = nk(sa.get(c)).strip() if c in ("kihon_no", "no") else str(sa.get(c) or "").strip(), \
                        nk(sb.get(c)).strip() if c in ("kihon_no", "no") else str(sb.get(c) or "").strip()
                    if va == vb:
                        row[c] = va
                    else:
                        notes.append(note_diff(c, va, vb))
                left_sheet = row
            else:
                for c in ("kihon_no", "kihon", "no", "name"):
                    row[c] = left_sheet[c] if left_sheet else ""
                notes.append(f"kihon_no・kihon・no・name は左のページ p.{left} の字（2ページで1枚のシートの右のページ。"
                             "ページの並びで結び付けた）")
            if len(pages) > 1:
                va = nk(sa.get("nendo") or sa.get("nendo_page")).strip()
                vb = nk(sb.get("nendo_page") or sb.get("nendo")).strip()
                if va == vb and va in YEARS:
                    row["nendo"] = va
                elif not va and not vb:
                    notes.append("nendo（その面の年度の字）は、2人の読みのどちらにも無い")
                else:
                    notes.append(note_diff("nendo", va, vb))
            # KPI
            ka, kb = canon_kpi(a), canon_kpi(b)
            krows = []
            if len(ka) != len(kb):
                notes.append(f"KPI の指標の数は2人の読みが違う（a {len(ka)}、b {len(kb)}）。KPI の行は書いていない")
            else:
                row["shihyo_su"] = str(len(ka))
                for n, (x, y) in enumerate(zip(ka, kb), 1):
                    kr, kn = merge_kpi(doc, p, row, n, x, y, K)
                    if kn:
                        notes.append(kn)
                    krows += kr
            # 欄の文
            A, Bb = canon_bun(a), canon_bun(b)
            brows, katahou, heads = merge_bun(doc, p, A, Bb, K)
            nb, bad = apply_basho(brows, doc, p, K)
            for x in bad:
                lst("c を当てられない", doc, p, "", x)
            waku = waku_rows(Y, K, doc, p, row["no"], b)
            for r_, who, cnt in katahou:
                if waku is not None and r_ in WAKU_HEAD:
                    continue    # 枠は2回めの読み（d・e）で入れる
                lst("片方だけが読んだ欄", doc, p, r_, f"{who} だけが読んだ（{cnt} 項目）。表に入れていない")
            for r_ in [x for x in heads if heads[x][0] == "（見出しだけ）"]:
                notes.append(f"欄 {r_} は見出しだけで、項目の字が無い（2人の読み）")
            for r_ in [x for x in heads if x in HEAD_KIMARI and heads[x][0] != "（見出しだけ）"]:
                ha, hb = heads[r_]
                if ha != hb:
                    notes.append(f"欄 {r_} の見出しの字は2人の読みが違う（a「{ha}」、b「{hb}」）")
                elif ha and ha != HEAD_KIMARI[r_]:
                    notes.append(f"欄の見出しが決まりと違う：{ha}")
            if MATOME_RAN in heads:
                ha, hb = heads[MATOME_RAN]
                notes.append(f"欄の見出しが決まりと違う：{ha}" if ha == hb else
                             f"欄の見出しが決まりと違う：{ha}（b の読みは「{hb}」）")
            for r_ in ("n4", "n5"):
                if r_ in heads:
                    notes.append(f"欄 {r_} は見出しの無い字（④か⑤の後で、見出しの前）")
            for x in brows:
                T["bun"].append(dict(doc=doc, page=str(p), no=row["no"], ran=x["ran"], n=str(x["n"]), line=x["line"],
                                     note=x["note"], _g=x.get("_g", {})))
            if waku is not None:
                wrows, wl = waku
                T["bun"] += wrows
                for x in wl:
                    lst("枠（2回めの読み）", doc, p, "", x)
            # 担当部署
            ta, tb = canon_tantou(a), canon_tantou(b)
            if len(ta) != len(tb):
                notes.append(f"担当部署の欄の数は2人の読みが違う（a {len(ta)}、b {len(tb)}）。担当部署の欄の行は書いていない")
            else:
                for n, (x, y) in enumerate(zip(ta, tb), 1):
                    T["tantou"].append(dict(doc=doc, page=str(p), n=str(n), ji=x if x == y else "",
                                            note="" if x == y else note_diff("ji", x, y),
                                            _g={"ji": (x, y, x if x == y else "")}))
            # KPI の見直し（平成28年度の報告書の右のページ）
            ma = canon_minaoshi(a, [x["shihyo"] for x in ka])
            mb = canon_minaoshi(b, [x["shihyo"] for x in kb])
            if ma or mb:
                mrows, mnotes = merge_minaoshi(doc, p, row["no"], ma, mb)
                T["minaoshi"] += mrows
                for x in mnotes:
                    lst("KPI の見直しの欄", doc, p, "", x)
            for c in ("kihon", "name"):
                if row.get("_g", {}).get(c):
                    row["_g"][c] = row["_g"][c][:2] + (row[c],)
            row["note"] = "。".join(notes)
            T["sheet"].append(row)
            T["kpi"] += krows
    # 一覧表
    for nendo, (doc, (p1, p2), years) in ICHIRAN_SPANS.items():
        ra, rb = {}, {}
        for p in range(p1, p2 + 1):
            for r_, M in (("a", ra), ("b", rb)):
                d = Y.load(r_, doc, p)
                if d is None:
                    lst("読みが無い", doc, p, "", f"{r_} の読みが無い")
                    continue
                for x in canon_ichiran(d, years):
                    if not x["kihon_no"] and x["name"]:
                        # 基本目標の欄に字が無い行：読み手が読んだ施策の名前を、シートの表の施策の名前に当てる
                        hit = {(s_["kihon_no"], s_["no"]) for s_ in T["sheet"] if s_["name"] == x["name"]}
                        if len(hit) == 1 and list(hit)[0][1] == x["no"]:
                            x["kihon_no"] = list(hit)[0][0]
                            x["hokan"] = x["name"]
                    k = (x["kihon_no"], x["no"], x["nendo"])
                    if k in M:
                        lst("一覧表の行が2回", doc, p, "-".join(k), f"{r_} の読みに同じ行が2回ある")
                    x["page"] = str(p)
                    M[k] = x
        for k in sorted(set(ra) | set(rb), key=lambda k: (int(k[0] or 0), int(k[1] or 0),
                                                          years.index(k[2]) if k[2] in years else 99)):
            x, y = ra.get(k), rb.get(k)
            if not x or not y or k[2] not in years or not k[0]:
                lst("一覧表の行が片方だけ", doc, (x or y)["page"], "-".join(k), "a か b の読みにだけある行。表に入れていない")
                continue
            notes = []
            if x["page"] != y["page"]:
                notes.append(note_diff("page", x["page"], y["page"]))
            r = dict(doc=doc, page=x["page"] if x["page"] == y["page"] else "", kihon_no=k[0], no=k[1], nendo=k[2])
            for c in ICHI_VAL:
                if x[c] == y[c]:
                    r[c] = x[c]
                else:
                    c_ = ichi_kettei(K, doc, x["page"], k, c, x[c], y[c])
                    r[c] = c_ if c_ is not None else ""
                    if c_ is None:
                        notes.append(note_diff(c, x[c], y[c]))
            if x["hokan"] or y["hokan"]:
                if x["name"] != y["name"]:
                    lst("一覧表の行が片方だけ", doc, x["page"], "-".join(k),
                        f"kihon_no を施策の名前で補ったが、施策の名前が2人の読みで違う（a「{x['name']}」、b「{y['name']}」）。表に入れていない")
                    continue
                notes.append(f"kihon_no は、一覧表の基本目標の欄に字が無いので、2人の読みが同じ施策の名前「{x['name']}」を"
                             "シートの表の施策の名前に当てて補った")
            if len(years) == 1:
                notes.append("年度の列が無い（nendo は報告書の年度を補った）")
            r["note"] = "。".join(notes)
            T["ichiran"].append(r)
        # 検証委員（懇話会）からのコメント。平成28年度は a・b の読み、ほかは2回めの読み（d・e）
        if nendo != "H28":
            crows, cl = comment_rows_de(Y, K, doc, range(p1, p2 + 1), T["sheet"], rb)
            T["comment"] += crows
            for x in cl:
                lst(*x)
            continue
        for kn, no in sorted({(k[0], k[1]) for k in set(ra) | set(rb) if k[0]}, key=lambda x: (int(x[0]), int(x[1]))):
            xs = [ra[k] for k in ra if (k[0], k[1]) == (kn, no) and ra[k]["comment"] is not None]
            ys = [rb[k] for k in rb if (k[0], k[1]) == (kn, no) and rb[k]["comment"] is not None]
            page = next((v["page"] for v in xs + ys), "")
            if xs and ys:
                ca, cb = xs[0]["comment"], ys[0]["comment"]
                if xs[0]["page"] != ys[0]["page"]:
                    lst("一覧表のコメント", doc, page, f"{kn}-{no}", "コメントのページが2人の読みで違う。表に入れていない")
                elif len(ca) == len(cb):
                    for n, (u, v) in enumerate(zip(ca, cb), 1):
                        T["comment"].append(dict(doc=doc, page=page, kihon_no=kn, no=no, n=str(n),
                                                 line=u if u == v else "", note="" if u == v else note_diff("line", u, v)))
                else:
                    lst("一覧表のコメント", doc, page, f"{kn}-{no}",
                        f"コメントの項目の数が2人の読みで違う（a {len(ca)}、b {len(cb)}）。表に入れていない")
            elif xs or ys:
                lst("片方だけが読んだ欄", doc, page, f"{kn}-{no} コメント",
                    f"一覧表の検証委員（懇話会）からのコメント。{'a' if xs else 'b'} だけが読んだ。表に入れていない")
    unused = [r for r in K.rows if (r["_file"], r["_gyo"]) not in K.used]
    C4_USED.clear()
    C4_USED.update(K.c4_used)
    for c in K.c4:
        if c["_gyo"] not in K.c4_used:
            lst("c4 を当てられない", c["doc"], c["page"], c["basho"], f"{c['_file']} の {c['_gyo']} 行")
    T["_c3"] = apply_c3(T, Y, lst)
    T["_f"] = f_hikaku(T, Y)
    T["_c5"] = apply_c5(T, Y, lst)
    T["_c6"] = apply_c6(T, Y, lst)
    T["_genten"] = apply_genten(T, root, lst)
    return T, L, unused


# ---- 2回めの読み（d・e）：一覧表のコメントの列と、平成28年度の枠（13.18 の「起票」） ----

def b_note(xs, i, line):
    """照らす相手の b の読み（項目の並び xs）の i 番めと、決めた字 line を比べた注"""
    if xs is None:
        return ""
    if len(xs) <= i:
        return "b の読みに、この項目が無い"
    return "b の読みとも同じ" if xs[i] == line else f"b の読みは「{xs[i]}」"


def waku_rows(Y, K, doc, page, no, b):
    """平成28年度の枠（d・e の読みに waku があるページだけ）。返り値 None か (bun の行, 一覧に出す注)"""
    d, e = Y.load("d", doc, page), Y.load("e", doc, page)
    if d is None and e is None:
        return None
    if d is None or e is None:
        return [], ["d か e の読みが無い。枠は表に入れていない"]
    def ws(x):
        out = {}
        for w in x.get("waku") or []:
            r = ran_of(w.get("midashi"))
            if r not in WAKU_HEAD:
                return None
            out.setdefault(r, []).append(line_of(w.get("line")))
        return out
    wd, we = ws(d), ws(e)
    if wd is None or we is None:
        return [], ["枠の見出しの字が決まりの字に当たらない。枠は表に入れていない"]
    if not wd and not we:
        return None
    wb = {}
    for r_, _, line in canon_bun(b or {}):
        if r_ in WAKU_HEAD:
            wb.setdefault(r_, []).append(line)
    rows, notes = [], []
    for r_ in [x for x in RAN if x in wd or x in we]:
        xs, ys = wd.get(r_), we.get(r_)
        if xs is None or ys is None or len(xs) != len(ys):
            notes.append(f"枠 {r_} の項目の数が2人の読みで違う（d {len(xs or [])}、e {len(ys or [])}）。表に入れていない")
            continue
        for i, (u, v) in enumerate(zip(xs, ys)):
            if u == v:
                line, note = u, ""
            else:
                line, note = "", f"line は2人の読みが違う（d「{first_diff(u, v)[0]}」、e「{first_diff(u, v)[1]}」）。書いていない"
            nt = ["枠は2回めの読み（d・e）", b_note(wb.get(r_), i, line) if line else "", note,
                  "読めない字「〓」がある" if "〓" in line else ""]
            rows.append(dict(doc=doc, page=str(page), no=no, ran=r_, n=str(i + 1), line=line,
                             note="。".join(x for x in nt if x), _g={}))
    return rows, notes


def comment_rows_de(Y, K, doc, pages, sheets, rb):
    """一覧表のコメントの列（d・e の読み）。rb は b の一覧表の読み（照らす相手）。返り値 (行, 一覧に出す (kind, doc, page, where, note))"""
    names = {}
    for s_ in sheets:
        if s_["name"]:
            names.setdefault(nz(s_["name"]), set()).add((s_["kihon_no"], s_["no"]))
    L = []

    def items(who):
        out, hokan = {}, set()
        for p in pages:
            x = Y.load(who, doc, p)
            if x is None:
                L.append(("読みが無い", doc, p, "", f"{who} の読みが無い"))
                continue
            for c in x.get("comment") or []:
                kn, no = kihon_no_of(c), nk(c.get("no")).strip()
                if not kn:
                    h = names.get(nz(c.get("name")), set())
                    if len(h) == 1 and list(h)[0][1] == no:
                        kn = list(h)[0][0]
                        hokan.add((kn, no))
                out.setdefault((kn, no), []).append((str(p), line_of(c.get("line"))))
        return out, hokan
    xd, hd = items("d")
    xe, he = items("e")
    bc = {}
    for k, x in rb.items():
        if x["comment"] is not None:
            bc.setdefault((k[0], k[1]), []).extend(x["comment"])
    rows = []
    for k in sorted(set(xd) | set(xe), key=lambda k: (int(k[0] or 0), int(k[1] or 0))):
        a, b = xd.get(k), xe.get(k)
        kn, no = k
        where = f"{kn}-{no}"
        if not kn or not a or not b:
            L.append(("一覧表のコメント", doc, (a or b)[0][0], where, "d か e の読みにだけある施策か、基本目標の番号が決まらない。表に入れていない"))
            continue
        if len(a) != len(b):
            L.append(("一覧表のコメント", doc, a[0][0], where, f"コメントの項目の数が2人の読みで違う（d {len(a)}、e {len(b)}）。表に入れていない"))
            continue
        for n, ((pd, u), (pe, v)) in enumerate(zip(a, b), 1):
            notes = []
            if pd != pe:
                L.append(("一覧表のコメント", doc, pd, f"{where} {n}", f"項目のページが2人の読みで違う（d p.{pd}、e p.{pe}）。表に入れていない"))
                continue
            if u == v:
                line = u
            else:
                line, cn = comment_kettei(K, doc, pd, kn, no, n, u, v)
                notes += cn
                if line is None:
                    d_ = first_diff(u, v)
                    notes.append(f"line は2人の読みが違う（d「{d_[0]}」、e「{d_[1]}」）。書いていない")
                    line = ""
            if k in hd and k in he:
                notes.insert(0, "kihon_no は、2人の読みの施策の名前を、シートの表の施策の名前に当てて補った")
            if line and k in bc:
                notes.append(b_note(bc[k], n - 1, line))
            if "〓" in line:
                notes.append("読めない字「〓」がある")
            rows.append(dict(doc=doc, page=pd, kihon_no=kn, no=no, n=str(n), line=line,
                             note="。".join(x for x in notes if x), _g={"line": (line, line, line)} if line else {}))
    return rows, L


def merge_kpi(doc, page, sheet, n, x, y, K):
    notes = []
    if x["bad"] or y["bad"]:
        return [], f"指標{n} の行の見出しが読めない（a {x['bad']}、b {y['bad']}）。指標{n} の KPI の行は書いていない"
    la = [(r["shu"], r["nendo"]) for r in x["rows"]]
    lb = [(r["shu"], r["nendo"]) for r in y["rows"]]
    if la != lb:
        return [], f"指標{n} の行は2人の読みが違う（a {'・'.join(v for _, v in la)}、b {'・'.join(v for _, v in lb)}）。" \
                   f"指標{n} の KPI の行は書いていない"
    rows = []
    shihyo = x["shihyo"] if x["shihyo"] == y["shihyo"] else ""
    tani = x["tani"] if x["tani"] == y["tani"] else ""
    for ra, rb in zip(x["rows"], y["rows"]):
        r = dict(doc=doc, page=str(page), no=sheet["no"], shihyo_n=str(n), shihyo=shihyo, shu=ra["shu"],
                 nendo=ra["nendo"], mokuhyo="", jisseki="", tasseiritsu="", mokuhyo_ji="", jisseki_ji="",
                 tasseiritsu_ji="", tani="", kazoe="", note="")
        rn = []
        if not shihyo:
            rn.append(note_diff("shihyo", x["shihyo"], y["shihyo"]))
        r["_g"] = {"shihyo": (x["shihyo"], y["shihyo"], shihyo)}
        units = []
        uab = []
        for c in CELLS:
            va, vb = ra[c], rb[c]
            if va == vb:
                v = va
            else:
                k = kpi_kettei(K, doc, page, n, ra["nendo"], c)
                if k and k["kettei"] in ("a", "b", "dochira-demo-nai") and k["ji"] and \
                        k["a"] == va and k["b"] == vb:
                    v = k["ji"]
                    rn.append(f"{c} は2人の読みが違う（a「{va}」、b「{vb}」）。3人めの読みで決めた（{k['kettei']}。"
                              f"{k['_file']} の {k['_gyo']} 行）")
                else:
                    v = None
                    rn.append(note_diff(c, va, vb))
            if v:
                if RE_NUMONLY.match(v):
                    r[c] = v
                else:
                    r[c + "_ji"] = v
            if r[c + "_ji"] or (va and vb and not RE_NUMONLY.match(va) and not RE_NUMONLY.match(vb)):
                r["_g"][c + "_ji"] = (va, vb, r[c + "_ji"])
            ua, ub = ra[c + "_u"], rb[c + "_u"]
            if ua or ub:
                uab.append((c, ua, ub))
                if ua == ub:
                    units.append((c, ua))
                else:
                    rn.append(note_diff(c + " の単位", ua, ub))
        # 単位：値の右の単位の字（読み手が値ごとに書いたもの）があればその字、無ければ指標の単位の字
        us = {u for _, u in units}
        if len(us) == 1:
            r["tani"] = us.pop()
        elif len(us) > 1:
            first = next(u for c, u in units if c == "mokuhyo") if any(c == "mokuhyo" for c, _ in units) else units[0][1]
            r["tani"] = first
            rn.append("単位の字が値ごとに違う：" + "、".join(f"{c}「{u}」" for c, u in units))
        elif tani:
            r["tani"] = tani
        elif x["tani"] != y["tani"]:
            rn.append(note_diff("tani", x["tani"], y["tani"]))
        # 原典の文字で単位の字を引くとき（13.18）：値の右に読んだ単位の字は、その値の数のすぐ後ろで引く
        if uab:
            c0 = next((u for u in uab if u[0] == "mokuhyo"), uab[0])
            r["_g"]["tani"] = (c0[1], c0[2], r["tani"], [v for v in (ra[c0[0]], rb[c0[0]]) if v])
        elif x["tani"] or y["tani"]:
            r["_g"]["tani"] = (x["tani"], y["tani"], r["tani"],
                               [v for c in CELLS for v in (ra[c], rb[c]) if v and RE_NUMONLY.match(v)])
        r["note"] = "。".join(rn)
        rows.append(r)
    # kazoe（13.18。指標名と単位の字だけで決める）
    if rows:
        units = [r["tani"] for r in rows if r["tani"]]
        kz, why = kazoe_of(shihyo, units)
        for r in rows:
            r["kazoe"] = kz
        kj = next((r for r in rows if r["shu"] == "kijun"), rows[0])
        kj["note"] = "。".join(v for v in (kj["note"], f"kazoe：{why}") if v)
    return rows, "。".join(notes)


def kazoe_of(shihyo, units):
    text = shihyo + "".join(units)
    r = "累計" in text
    y = "年間" in text
    if r and y:
        return "kimaranai", "字に「累計」と「年間」の両方がある"
    if r:
        return "ruikei", "字「累計」"
    if y:
        return "nenkan", "字「年間」"
    if any(nk(u) == "%" for u in units) or re.search(r"(率|割合)$", shihyo):
        return "wariai", "単位「%」か、名前が「率」「割合」で終わる"
    return "kimaranai", "字で決まらない"


def ichi_kettei(K, doc, page, k, col, va, vb):
    colj = {"kekka": "検証結果"}.get(col)
    if not colj:
        return None
    for r in K.rows:
        if r["doc"] == doc and r["page"] == str(page) and "一覧表" in r["basho"] and colj in r["basho"] and \
                r["a"] == va and r["b"] == vb and r["kettei"] in ("a", "b", "dochira-demo-nai") and r["ji"]:
            K.used.add((r["_file"], r["_gyo"]))
            return r["ji"]
    return None


def merge_minaoshi(doc, page, no, ma, mb):
    rows, notes = [], []
    na = [x["shihyo"] for x in ma]
    nb = [x["shihyo"] for x in mb]
    if na != nb:
        notes.append(f"KPI の見直しの欄の指標名は2人の読みが違う（a {'・'.join(na)}、b {'・'.join(nb)}）。表に入れていない")
        return rows, notes
    for n, (x, y) in enumerate(zip(ma, mb), 1):
        if x.get("bad") or y.get("bad"):
            notes.append(f"指標「{x['shihyo']}」の見直しの行の形が読めない。表に入れていない")
            continue
        r = dict(doc=doc, page=str(page), no=no, shihyo_n=str(n), shihyo=x["shihyo"], shu="riyu", nendo="",
                 riyu="", mae="", ato="", note="")
        if x["riyu"] is None or y["riyu"] is None:
            notes.append(f"指標「{x['shihyo']}」の見直した理由を、{'a' if x['riyu'] is None else 'b'} が読んでいない。表に入れていない")
        elif x["riyu"] == y["riyu"]:
            r["riyu"] = x["riyu"]
            rows.append(r)
        else:
            r["note"] = note_diff("riyu", x["riyu"], y["riyu"])
            rows.append(r)
        ya = [g[0] for g in x["rows"]]
        yb = [g[0] for g in y["rows"]]
        if ya != yb:
            notes.append(f"指標「{x['shihyo']}」の見直しの年度の行は2人の読みが違う（a {'・'.join(ya)}、b {'・'.join(yb)}）。"
                         "年度の行は表に入れていない")
            continue
        for ga, gb in zip(x["rows"], y["rows"]):
            g = dict(doc=doc, page=str(page), no=no, shihyo_n=str(n), shihyo=x["shihyo"], shu="nendo", nendo=ga[0],
                     riyu="", mae="", ato="", note="")
            gn = []
            for i, c in ((1, "mae"), (2, "ato")):
                if ga[i] == gb[i]:
                    g[c] = ga[i]
                else:
                    gn.append(note_diff(c, ga[i], gb[i]))
            g["note"] = "。".join(gn)
            rows.append(g)
    return rows, notes
