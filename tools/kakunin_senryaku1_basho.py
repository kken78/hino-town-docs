"""総合戦略（第1期）施策検証結果報告書の表の、人の確認の「所」（DOCS_SCHEMA.md 13.18 の「人の確認」）。
tools/kakunin_senryaku1.py から呼ぶ。標準ライブラリだけで動く（画像の切り出しだけ Pillow を使う）。

所：読みが分かれた所（c/c1〜c6.tsv の行）を、表のいまの字の中の位置（行・列・字の範囲）に当てたもの。
  - 当て方：表の行の note にある「c/cN.tsv の M 行」で行を決め、basho の前の字（mae）と後ろの字（ato）で字の範囲を決める
  - 同じ行・同じ列で字の範囲が重なる所は1つにまとめる（あとの読み〔c1 < c2 < … < c6、同じファイルは行の順〕の決め方を採る）
  - 表のどの字にも当たらない c の行（あとの読みで置き換わった所、表に入らない区切りの字など）は所にしない（数を出す）
  - 確認が要る行のうち、c の行に当たらない理由（2人の読みが違って書いていない、原典の文字の字を採った、読めない字「〓」、
    照合の違い）は、表の note と台帳の note から所を作る
"""
import collections
import csv
import json
import os
import re
import unicodedata

import kozo_senryaku1 as K

CELL_JI = ("mokuhyo", "jisseki", "tasseiritsu")
C_FILES = ["c1", "c2", "c3", "c4", "c5", "c6"]
MIKETTEI = ("yomenai", "miwakerarenai", "dochira-demo-nai")
KPI_VAL = ["shihyo", "mokuhyo", "jisseki", "tasseiritsu", "mokuhyo_ji", "jisseki_ji", "tasseiritsu_ji", "tani"]
COL_NAMES = set(KPI_VAL) | {"name", "kihon", "line", "ji", "riyu", "mae", "ato", "kekka"}
RE_REF = re.compile(r"c/(c\d)\.tsv の (\d+) 行")
RE_MAEATO = [re.compile(r"mae=(.*)／ato=(.*)$", re.S), re.compile(r"mae「(.*)」ato「(.*)」$", re.S)]
RE_PREFIX = re.compile(r"^([a-z_0-9]+)(?: (\d+))?：")
CAP = 12


def yomi_dir(root):
    return os.path.join(root, "data", "struct", "yomi", "senryaku1")


def load_c(root):
    """c/c1〜c6.tsv の行。gyo はファイルの行の番号（見出しの行を1とする。表の note の「の M 行」と同じ数え方）"""
    out = []
    for f in C_FILES:
        p = os.path.join(yomi_dir(root), "c", f + ".tsv")
        with open(p, encoding="utf-8", newline="") as fh:
            rd = list(csv.reader(fh, delimiter="\t", quoting=csv.QUOTE_NONE))
        h = rd[0]
        for i, x in enumerate(rd[1:]):
            d = dict(zip(h, x))
            for k in ("a", "b", "basho", "ji"):
                v = d.get(k, "")
                if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
                    d[k] = v[1:-1].replace('""', '"')
            d["file"], d["gyo"] = f, i + 2
            out.append(d)
    return out


def load_c_basho(root):
    p = os.path.join(yomi_dir(root), "c-basho.tsv")
    out = {}
    with open(p, encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE):
            out[(r["file"].replace("c/", "").replace(".tsv", ""), int(r["gyo"]))] = r
    return out


def sents(note):
    out, cur, depth = [], "", 0
    for ch in note or "":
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


def default_col(table):
    return {"senryaku1-bun": "line", "senryaku1-ichiran-comment": "line", "senryaku1-tantou": "ji"}.get(table)


def note_refs(table, r):
    """表の行の note の c の参照。[(file, gyo, col_from_note)]。col_from_note は「X は2人の読みが違う」の X（無ければ None）"""
    out, col = [], None
    for s in sents(r.get("note", "")):
        m = re.match(r"^([a-z_]+(?:・[a-z_]+)*) は", s)
        if m and m.group(1) in COL_NAMES:
            col = m.group(1)
        for m in RE_REF.finditer(s):
            out.append((m.group(1), int(m.group(2)), col))
    return out


def parse_maeato(c, cb):
    """basho の前の字と後ろの字。(ran, n, mae, ato)。無ければ mae・ato は None"""
    b = c["basho"]
    ran = n = None
    m = RE_PREFIX.match(b)
    if m:
        ran, n = m.group(1), m.group(2)
        b = b[m.end():]
    for rx in RE_MAEATO:
        m = rx.search(b)
        if m:
            return ran, n, m.group(1), m.group(2)
    x = cb.get((c["file"], c["gyo"]))
    if x:
        return ran, n, x["mae"], x["ato"]
    return ran, n, None, None


def norm_map(s):
    """字ごとに NFKC にし、空白を除いた字と、もとの字の位置"""
    out, idx = [], []
    for i, ch in enumerate(s or ""):
        if ch.isspace():
            continue
        n = unicodedata.normalize("NFKC", ch)
        n = n if len(n) == 1 and not n.isspace() else ch
        out.append(n)
        idx.append(i)
    return "".join(out), idx


def find_between(val, mae, ato, lens):
    """val の中で、mae の後ろと ato の前のあいだの範囲 (s, e)。前の字と後ろの字が多く合う所を採る。
    字の幅と空白の違いは見ない（NFKC にし空白を除いて比べ、もとの位置に戻す）。決まらなければ None"""
    ns, idx = norm_map(val)
    mae, ato = norm_map(mae)[0][-CAP:], norm_map(ato)[0][:CAP]
    lens = [len(norm_map(x)[0]) for x in lens]
    sp = find_norm(ns, mae, ato, lens)
    if sp is None and len(ato) > 1:
        sp = find_norm(ns, mae, ato[1:], [L + 1 for L in lens])     # 後ろの字の頭が、あとの読みで変わった所
    if sp is None and len(mae) > 1:
        sp = find_norm(ns, mae[:-1], ato, [L + 1 for L in lens])
    if sp is None:
        # 前の字か後ろの字が、となりの項目にある（項目の終わりか頭の所）。合う字の多いほうを採る
        x1 = find_norm(ns, mae, "", lens, minsc=7, score=True) if len(mae) >= 4 else None
        x2 = find_norm(ns, "", ato, lens, minsc=7, score=True) if len(ato) >= 4 else None
        xs = sorted([x for x in (x1, x2) if x], reverse=True)
        if xs and (len(xs) == 1 or xs[0][0] > xs[1][0]):
            sp = xs[0][1:]
    if sp is None:
        return None
    s1, e1 = sp
    if e1 > s1:
        s, e = idx[s1], idx[e1 - 1] + 1
    else:
        s = idx[s1 - 1] + 1 if s1 > 0 else 0
        e = idx[e1] if e1 < len(idx) else len(val)
    return s, e


def find_norm(val, mae, ato, lens, minsc=0, score=False):
    maxgap = max(lens + [0]) + 3
    cands = []
    ks = range(len(mae), 0, -1) if mae else [0]
    for k in ks:
        suf = mae[len(mae) - k:] if k else ""
        poss = [m.start() + k for m in re.finditer("(?=" + re.escape(suf) + ")", val)] if k else [0]
        for s in poss:
            js = range(len(ato), 0, -1) if ato else [0]
            for j in js:
                pre = ato[:j] if j else ""
                if j:
                    es = [t for t in (m.start() for m in re.finditer("(?=" + re.escape(pre) + ")", val)) if s <= t <= s + maxgap]
                else:
                    es = [len(val)] if len(val) - s <= maxgap else []
                for e in es:
                    sc = (k if mae else 3) + (j if ato else 3)
                    near = min(abs((e - s) - L) for L in lens) if lens else 0
                    rank = next((i for i, L in enumerate(lens) if abs((e - s) - L) == near), 0) if lens else 0
                    cands.append((sc, -near, -rank, s, e))
                if es:
                    break
    if not cands:
        return None
    cands.sort(reverse=True)
    top = cands[0]
    if top[0] < max(minsc, min(4, (len(mae) or 3) + (len(ato) or 3))):
        return None
    same = {(c[3], c[4]) for c in cands if c[:3] == top[:3]}
    if len(same) > 1:
        return None
    if score:
        return (top[0], top[1]), top[3], top[4]
    return top[3], top[4]


def map_span(val, other, s, e):
    """val の範囲 [s, e) に当たる other の範囲"""
    import difflib
    sm = difflib.SequenceMatcher(None, val, other, autojunk=False)
    def mp(i, right):
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if i1 <= i < i2 or (i == i2 == len(val) and i2 == i1 + (i2 - i1)):
                if tag == "equal":
                    return j1 + (i - i1)
                return j2 if right else j1
        return len(other)
    a = mp(s, False) if s < len(val) else len(other)
    b = mp(e - 1, True) + (1 if e > s and sm and False else 0) if e > s else a
    if e > s:
        # 終わりは、e-1 の字の後ろ
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if i1 <= e - 1 < i2:
                b = j1 + (e - i1) if tag == "equal" else j2
                break
    return a, max(a, b)


def c6_kugiri(val, a, b):
    """c6（行の全部の字）の、val と a・b の違う所を、3字より離れたものは分けて返す [(s, e)]"""
    import difflib
    marks = set()
    for other in (a, b):
        if not other:
            continue
        sm = difflib.SequenceMatcher(None, val, other, autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                continue
            if i2 > i1:
                marks.update(range(i1, i2))
            else:
                marks.add(("ins", i1))
    pos = sorted({m if isinstance(m, int) else m[1] for m in marks})
    ins = {m[1] for m in marks if not isinstance(m, int)}
    out = []
    for p in pos:
        e = p + (1 if p in {m for m in marks if isinstance(m, int)} else 0)
        if out and p - out[-1][1] <= 3:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((p, e))
    if not out:
        out = [(0, len(val))]
    return out


def common_fix(*xs):
    """いくつかの字の、共通の頭と終わりの字の数"""
    i = 0
    while all(i < len(x) for x in xs) and len({x[i] for x in xs}) == 1:
        i += 1
    j = 0
    while all(j < len(x) - i for x in xs) and len({x[len(x) - 1 - j] for x in xs}) == 1:
        j += 1
    return i, j


def unique_find(val, subs):
    for s in subs:
        if s and val.count(s) == 1:
            i = val.index(s)
            return i, i + len(s)
    return None


def span_of(c, val, table, col, cb):
    """c の行の、val の中の範囲。返り値 (s, e) か None"""
    ran, n, mae, ato = parse_maeato(c, cb)
    a, b, ji = c.get("a", ""), c.get("b", ""), c.get("ji", "")
    if table in ("senryaku1-kpi", "senryaku1-minaoshi") and col not in ("riyu",) and mae is None:
        return (0, len(val))
    if c["file"] == "c6":
        i, j = common_fix(a, b, val)
        return (i, len(val) - j)
    if mae is not None:
        lens = [x for x in (ji, a, b) if x is not None and not (x.startswith("（") and x.endswith("）") and re.search("位置|読んでいない|字のとおり", x))]
        if ji == "" and c["kettei"] in MIKETTEI:
            lens = lens[1:]
        return find_between(val, mae, ato, lens)
    return unique_find(val, [ji, a, b])


def row_index(T):
    rows = {}
    for t in K.TABLES:
        f = K.IDS[t]
        for r in T[t]:
            rows[(t, f(r))] = r
    return rows


# ---- 所 ----

def label_of(c, who):
    f = c["file"]
    if who == "ji":
        return "画像で決めた字"
    if f in ("c1", "c2"):
        return {"a": "1つめの読み", "b": "2つめの読み"}[who]
    if f == "c3":
        return {"a": "2人の読み", "b": "OCR の下書き"}[who]
    if f == "c4":
        return {"a": "1つめの読み", "b": "2つめの読み"}[who]
    if f == "c5":
        return {"a": "前の2人の読み", "b": "字を直さずに写した読み直し"}[who]
    if f == "c6":
        return {"a": "1つめの読み", "b": "2つめの読み"}[who]
    return who


def piece(c, who, i, j):
    """c6 は行の全部の字なので、共通の頭 i と終わり j を除いた部分"""
    x = c.get(who, "")
    if c["file"] == "c6":
        return x[i:len(x) - j] if len(x) - j >= i else ""
    if x.startswith("（") and x.endswith("）") and ("位置" in x or "読んでいない" in x or "字のとおり" in x):
        return None
    return x


def build_points(root, T=None, ledger=None):
    """所の一覧と、数の記録。所は dict：
      id, src（[file:gyo]）, kettei（あとの読みの決め方。作った所は nashi・genten・shogo・kakenai）,
      doc, page, targets（[(table, row, col, s, e)]）, cur（いまの字）, cands（[(label, text)]）, riyu, kind
    """
    T = T or K.load_all(root)
    ledger = ledger or K.load_ledger(root)
    rows = row_index(T)
    cb = load_c_basho(root)
    cs = load_c(root)
    refs = collections.defaultdict(list)
    for (t, rid), r in rows.items():
        for f, g, col in note_refs(t, r):
            refs[(f, g)].append((t, rid, col))
    stat = collections.Counter()
    raw, nashi, fail = [], [], []
    for c in cs:
        tg = refs.get((c["file"], c["gyo"]), [])
        if not tg:
            nashi.append(c)
            continue
        targets = []
        for t, rid, col in tg:
            ran, n, _m, _a = parse_maeato(c, cb)
            if ran in COL_NAMES and t in ("senryaku1-kpi", "senryaku1-sheet", "senryaku1-minaoshi"):
                col = ran
            col = col or default_col(t)
            r = rows[(t, rid)]
            if col in CELL_JI and r.get(col) == "" and r.get(col + "_ji"):
                col = col + "_ji"
            if col is None or col not in r:
                fail.append((c, t, rid, "列が決まらない"))
                continue
            sp = span_of(c, r[col], t, col, cb)
            if sp is None:
                fail.append((c, t, rid, "字の範囲が決まらない"))
                continue
            targets.append((t, rid, col, sp[0], sp[1]))
        if not targets and tg:
            # 表の字の中で位置が決まらない：note の当て先の行の、列の字の全部を所にする
            for t, rid, col in tg:
                col = col or default_col(t)
                r = rows[(t, rid)]
                if col in r:
                    targets.append((t, rid, col, 0, len(r[col])))
            if targets:
                stat["表の字の中の位置が決まらず、欄の全部にした c の行"] += 1
                raw.append(dict(src=[f"{c['file']}:{c['gyo']}"], c=[c], targets=targets, doc=c["doc"], page=c["page"], zentai=True))
            continue
        if not targets:
            continue
        if c["file"] == "c6" and len(targets) == 1:
            t, rid, col, s0, e0 = targets[0]
            val = rows[(t, rid)][col]
            for s1, e1 in c6_kugiri(val, c.get("a", ""), c.get("b", "")):
                raw.append(dict(src=[f"{c['file']}:{c['gyo']}"], c=[c], targets=[(t, rid, col, s1, e1)], doc=c["doc"], page=c["page"]))
            continue
        raw.append(dict(src=[f"{c['file']}:{c['gyo']}"], c=[c], targets=targets, doc=c["doc"], page=c["page"],
                        sp={f"{c['file']}:{c['gyo']}": targets[0][3:5]}))
    # まとめる
    pts = []
    for p in raw:
        hit = None
        for q in pts:
            if p.get("zentai") or q.get("zentai"):
                continue
            if overlap(p["targets"], q["targets"]):
                hit = q
                break
        if hit is None:
            pts.append(p)
        else:
            hit["src"] += p["src"]
            hit["c"] += p["c"]
            hit["targets"] = merge_targets(hit["targets"], p["targets"])
            hit.setdefault("sp", {}).update(p.get("sp", {}))
    for p in pts:
        last = sorted(p["c"], key=lambda c: (C_FILES.index(c["file"]), c["gyo"]))[-1]
        p["kettei"] = last["kettei"]
    # 同じ欄の、2字より近い所で、決め方が同じものは1つにまとめる（単位の「（」と「）」など。押す回数を減らすため）
    pts = chikai_matome(pts)
    for p in pts:
        last = sorted(p["c"], key=lambda c: (C_FILES.index(c["file"]), c["gyo"]))[-1]
        p["kettei"] = last["kettei"]
        p["riyu"] = last.get("riyu", "")
        p["kind"] = "c"
        finish(p, rows)
    stat["c の行"] = len(cs)
    stat["表の字に当たらない c の行"] = len(nashi)
    stat["範囲が決まらない c の行の当て先"] = len(fail)
    # 確認が要る行の、c に当たらない理由
    led = {(a["table"], a["row"]): a for a in ledger}
    covered = collections.defaultdict(list)
    for p in pts:
        for t, rid, col, s, e in p["targets"]:
            covered[(t, rid, col)].append((s, e))
    extra = []
    for a in ledger:
        if a["checked"] == "✓":
            continue
        t, rid = a["table"], a["row"]
        r = rows[(t, rid)]
        for s in sents(r.get("note", "")):
            m = re.match(r"^(?:([a-z_]+) は2人の読みが違う|2人の読みが、全角と半角か、空白か、「・」で違う)（([a-e])「(.*)」、([a-e])「(.*)」）$", s, re.S)
            if m and "書いていない" in r.get("note", ""):
                col = m.group(1) or default_col(t)
                if r.get(col, "") != "" or covered.get((t, rid, col)):
                    continue
                xa, xb = m.group(3), m.group(5)
                fa, fb = full_line(root, r, xa, m.group(2)), full_line(root, r, xb, m.group(4))
                extra.append(dict(kind="kakenai", kettei="kakenai", key=(r["doc"], r["page"], col, xa, xb), doc=r["doc"], page=r["page"],
                                  targets=[(t, rid, col, 0, 0)], cands=[("1つめの読み", fa), ("2つめの読み", fb)], riyu="",
                                  src=[]))
        for m in re.finditer(r"([a-z_]+) は原典の文字の字を採った（2人の読み「(.*?)」、原典の文字「(.*?)」。2人の読みと原典の文字が違う）", r.get("note", ""), re.S):
            col, xy, xg = m.group(1), m.group(2), m.group(3)
            v = r[col]
            if v.count(xg) != 1:
                stat["原典の文字の字の所が決まらない"] += 1
                continue
            i0 = v.index(xg)
            i, j = common_fix(xy, xg)
            extra.append(dict(kind="genten", kettei="genten", doc=r["doc"], page=r["page"], src=[],
                              targets=[(t, rid, col, i0 + i, i0 + len(xg) - j)],
                              cands=[("2人の読み", xy[i:len(xy) - j]), ("PDF の中の文字", xg[i:len(xg) - j])], riyu=""))
        for part in sents(a["note"]):
            m = re.match(r"^要人確認:照合 \((\w+)\) (.*)$", part, re.S)
            if not m:
                continue
            kind = m.group(1)
            for mm in re.finditer(r"([a-z_]+)（([^）]*)）", m.group(2)):
                col = mm.group(1)
                if col not in r:
                    continue
                extra.append(dict(kind="shogo", kettei="shogo", shogo=kind, shogo_ji=mm.group(2), doc=r["doc"], page=r["page"], src=[],
                                  targets=[(t, rid, col, 0, len(r[col]))], cands=[], riyu=""))
        for col in ("line", "ji", "mokuhyo", "jisseki", "tasseiritsu", "shihyo", "tani", "mokuhyo_ji", "jisseki_ji", "tasseiritsu_ji"):
            v = r.get(col)
            if not v or "〓" not in v:
                continue
            for m in re.finditer("〓+", v):
                if any(s <= m.start() and m.end() <= max(e, s + 1) for s, e in covered.get((t, rid, col), [])):
                    continue
                extra.append(dict(kind="geta", kettei="yomenai", doc=r["doc"], page=r["page"], src=[],
                                  targets=[(t, rid, col, m.start(), m.end())], cands=[], riyu=""))
    # c の行が、その行の note にあるが、その行の字に当たらない行（項目の区切りが2人の読みで違い、note が欄の項目のすべてに付いたもの）
    hit_rows = {(t, rid) for p in pts for t, rid, *_ in p["targets"]} | {(t, rid) for x in extra for t, rid, *_ in x["targets"]}
    for a in ledger:
        if a["checked"] == "✓" or (a["table"], a["row"]) in hit_rows:
            continue
        t, rid = a["table"], a["row"]
        r = rows[(t, rid)]
        col = default_col(t)
        if col is None:
            continue
        extra.append(dict(kind="zentai", kettei="zentai", doc=r["doc"], page=r["page"], src=[], targets=[(t, rid, col, 0, len(r[col]))],
                          cands=[], riyu=""))
        stat["c の行に当たらない確認が要る行（項目の全部を所にした）"] += 1
    # 書いていない所は、同じページ・同じ列・同じ2つの読みの行をまとめる（単位の欄は指標の年度の行ごとにある）
    merged = {}
    for x in extra:
        if x["kind"] == "kakenai":
            k = x.pop("key")
            if k in merged:
                merged[k]["targets"] += x["targets"]
                continue
            merged[k] = x
        pts.append(x)
    for p in pts:
        if p["kind"] != "c":
            finish(p, rows)
    # 決まり zenkaku-hankaku：候補の字どうしといまの字の違いが、全角か半角かだけの所（DOCS_SCHEMA.md 13.18）
    if "zenkaku-hankaku" in K.load_kime(root):
        for p in pts:
            xs = [x for _, x in p.get("cands", []) if x is not None] + [p["cur"]]
            if p["kind"] == "c" and len(xs) >= 2 and not any("〓" in x for x in xs) and len(set(xs)) >= 2 \
                    and len({K.nfkc_ji(x) for x in xs}) == 1:
                p["zenhan"] = True
    pts.sort(key=lambda p: (K.REPORTS.index(K.REPORT_OF[p["doc"]]), p["doc"], int(p["page"]), p["targets"][0][1], p["targets"][0][3]))
    for i, p in enumerate(pts):
        p["id"] = f"s{i + 1:04d}"
    return pts, dict(stat=stat, nashi=nashi, fail=fail)


def chikai_matome(pts, gap=2):
    out = []
    for p in pts:
        if p.get("zentai"):
            out.append(p)
            continue
        hit = None
        for q in out:
            if q.get("zentai") or q["kettei"] != p["kettei"]:
                continue
            ka = sorted((t, r, c) for t, r, c, *_ in p["targets"])
            kb = sorted((t, r, c) for t, r, c, *_ in q["targets"])
            if ka != kb:
                continue
            if all(max(s, s2) - min(e, e2) <= gap for (t, r, c, s, e) in p["targets"] for (t2, r2, c2, s2, e2) in q["targets"]
                   if (t, r, c) == (t2, r2, c2)):
                hit = q
                break
        if hit is None:
            out.append(p)
        else:
            hit["src"] += p["src"]
            hit["c"] += p["c"]
            hit["targets"] = merge_targets(hit["targets"], p["targets"])
            hit.setdefault("sp", {}).update(p.get("sp", {}))
            hit["kumi"] = True
    return out


def overlap(ta, tb):
    for t, r, c, s, e in ta:
        for t2, r2, c2, s2, e2 in tb:
            if (t, r, c) == (t2, r2, c2) and (max(s, s2) < min(e, e2) or s == s2 or (s == e and s2 <= s <= e2) or (s2 == e2 and s <= s2 <= e)):
                return True
    return False


def merge_targets(ta, tb):
    out = {}
    for t, r, c, s, e in ta + tb:
        k = (t, r, c)
        if k in out:
            s0, e0 = out[k]
            out[k] = (min(s, s0), max(e, e0))
        else:
            out[k] = (s, e)
    return [(t, r, c, s, e) for (t, r, c), (s, e) in out.items()]


def finish(p, rows):
    t, rid, col, s, e = p["targets"][0]
    val = rows[(t, rid)][col]
    p["cur"] = val[s:e]
    if p["kind"] == "c" and p.get("kumi"):
        # 近い所をまとめた所：読みごとに、それぞれの所の字を、いまの字の中のその所に入れた字を候補にする
        cs = sorted(p["c"], key=lambda c: (C_FILES.index(c["file"]), c["gyo"]))
        labels = []
        for c in cs:
            for who in ("a", "b"):
                if label_of(c, who) not in labels:
                    labels.append(label_of(c, who))
        cands = []
        for lab in labels:
            x = val[s:e]
            ok = False
            for c in sorted(cs, key=lambda c: -p["sp"][f"{c['file']}:{c['gyo']}"][0]):
                cs0, ce0 = p["sp"][f"{c['file']}:{c['gyo']}"]
                for who in ("a", "b"):
                    if label_of(c, who) == lab:
                        y = piece(c, who, 0, 0)
                        if y is not None:
                            x = x[:cs0 - s] + y + x[ce0 - s:]
                            ok = True
            if ok:
                cands.append((lab, x))
        p["cands"] = cands
        del p["c"]
        return
    if p["kind"] == "c":
        cands = []
        for c in sorted(p["c"], key=lambda c: (C_FILES.index(c["file"]), c["gyo"])):
            for who in ("a", "b"):
                if c["file"] == "c6":
                    o = c.get(who, "")
                    if not val:
                        x = o
                    else:
                        x0, x1 = map_span(val, o, s, e)
                        x = o[x0:x1]
                else:
                    x = piece(c, who, 0, 0)
                if x is None:
                    continue
                cands.append((label_of(c, who), x))
            if c["kettei"] == "dochira-demo-nai" and c.get("ji"):
                cands.append(("画像で決めた字", c["ji"] if c["file"] != "c6" else p["cur"]))
        p["cands"] = cands
        del p["c"]


def full_line(root, r, x, who):
    """2人の読みの字が項目の一部だけのとき、読み手の出力から項目の全部の字を引く（頭の「・」は除く）"""
    if r.get("line") is None or len(x) > 30:
        return x
    d = {"a": "a", "b": "b", "d": "d", "e": "e"}[who]
    p = os.path.join(yomi_dir(root), d, f"{r['doc']}-p{r['page']}.json")
    if not os.path.exists(p):
        return x
    found = []

    def walk(o):
        if isinstance(o, str):
            if x in o:
                found.append(o)
        elif isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    with open(p, encoding="utf-8") as fh:
        walk(json.load(fh))
    if x.endswith("。"):
        return x
    items = set()
    for y in found:
        for it in re.split(r"(?=・)", y):
            if x in it:
                items.add(it.strip().lstrip("・").strip())
    items = sorted(items)
    if len(items) != 1:
        return x
    return items[0]


# ---- OCR の行（NDLOCR-Lite の JSON）での位置と字 ----

def load_ocr(path):
    """NDLOCR-Lite の JSON の行。[(text, x0, y0, x1, y1)]（字の並びの順）"""
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    out = []
    for blk in d["contents"]:
        for x in blk:
            if x.get("isTextline") != "true" or not x.get("text"):
                continue
            xs = [p[0] for p in x["boundingBox"]]
            ys = [p[1] for p in x["boundingBox"]]
            out.append((x["text"], min(xs), min(ys), max(xs), max(ys)))
    return out


def nk(s):
    return re.sub(r"\s", "", unicodedata.normalize("NFKC", s or ""))


def align(q, t):
    """q（短い）を t の中に当てる局所の並べ方（一致 2、違い -1、抜け -1）。返り値 (点, t の中の始まり, 終わり, q の各字の t の位置)"""
    n, m = len(q), len(t)
    if not n or not m:
        return 0, 0, 0, []
    H = [[0] * (m + 1) for _ in range(n + 1)]
    P = [[0] * (m + 1) for _ in range(n + 1)]
    best = (0, 0, 0)
    for i in range(1, n + 1):
        qi = q[i - 1]
        Hi, Hp, Pi = H[i], H[i - 1], P[i]
        for j in range(1, m + 1):
            d = Hp[j - 1] + (2 if qi == t[j - 1] else -1)
            u = Hp[j] - 1
            le = Hi[j - 1] - 1
            v, pp = 0, 0
            if d > v:
                v, pp = d, 1
            if u > v:
                v, pp = u, 2
            if le > v:
                v, pp = le, 3
            Hi[j], Pi[j] = v, pp
            if v > best[0]:
                best = (v, i, j)
    sc, i, j = best
    pos = [None] * n
    je = j
    while i > 0 and j > 0 and H[i][j] > 0:
        pp = P[i][j]
        if pp == 1:
            pos[i - 1] = j - 1
            i, j = i - 1, j - 1
        elif pp == 2:
            i -= 1
        else:
            j -= 1
    return sc, j, je, pos


def locate_text(lines, before, cur, after, pairs=None, th=0.55):
    """前の字・いまの字・後ろの字を、OCR の行（1行か、続く2行）に当てる。
    返り値 dict(box=(x0,y0,x1,y1) 当たった行の範囲, mark=(x0,x1,y) いまの字の位置, score=一致の割合) か None"""
    q = nk(before) + nk(cur) + nk(after)
    qb, qc = len(nk(before)), len(nk(cur))
    if len(q) < 4:
        return None
    best = None
    if pairs is None:
        pairs = [(i, i + 1) for i in range(len(lines) - 1)]
    seqs = [[i] for i in range(len(lines))] + [list(x) for x in pairs]
    for idx in seqs:
        parts = [nk(lines[i][0]) for i in idx]
        t = "".join(parts)
        if not t:
            continue
        sc, j0, j1, pos = align(q, t)
        if best is None or sc > best[0]:
            best = (sc, idx, parts, pos)
    if best is None:
        return None
    sc, idx, parts, pos = best
    ratio = sc / (2 * len(q))
    hit = [p for p in pos if p is not None]
    if not ((ratio >= th and len(hit) >= 4) or (len(hit) >= 8 and sc >= 14)):
        return None
    used = sorted({line_of(parts, p) for p in hit})
    boxes = [lines[idx[u]] for u in used]
    x0 = min(b[1] for b in boxes)
    y0 = min(b[2] for b in boxes)
    x1 = max(b[3] for b in boxes)
    y1 = max(b[4] for b in boxes)

    def xpos(p, right):
        u = line_of(parts, p)
        L = lines[idx[u]]
        off = sum(len(x) for x in parts[:u])
        n = max(1, len(parts[u]))
        f = (p - off + (1 if right else 0)) / n
        return L[1] + (L[3] - L[1]) * min(1, max(0, f)), (L[2], L[4])
    # いまの字の位置。字が無い所（抜けた字）は、前の字の右の端に短い印
    mark = None
    cpos = [pos[k] for k in range(qb, qb + qc) if pos[k] is not None]
    if cpos and line_of(parts, min(cpos)) == line_of(parts, max(cpos)):
        a, y = xpos(min(cpos), False)
        b, _ = xpos(max(cpos), True)
        mark = (a, b, y[0], y[1], "waku")
    elif cpos:
        a, y = xpos(min(cpos), False)
        mark = (a, lines[idx[line_of(parts, min(cpos))]][3], y[0], y[1], "waku")
    else:
        prev = [pos[k] for k in range(0, qb) if pos[k] is not None]
        nxt = [pos[k] for k in range(qb + qc, len(q)) if pos[k] is not None]
        if prev:
            a, y = xpos(prev[-1], True)
            mark = (a, a, y[0], y[1], "tate")
        elif nxt:
            a, y = xpos(nxt[0], False)
            mark = (a, a, y[0], y[1], "tate")
    return dict(box=(x0, y0, x1, y1), mark=mark, score=round(ratio, 2), lines=[lines[idx[u]][0] for u in used])


def line_of(parts, p):
    acc = 0
    for u, x in enumerate(parts):
        if p < acc + len(x):
            return u
        acc += len(x)
    return len(parts) - 1


def ocr_same(lines, before, cur, after):
    """OCR の下書きの行に、前の字の終わり＋いまの字＋後ろの字の頭が、そのままあるか（字の幅も見る。空白は除く）"""
    def sq(s):
        return re.sub(r"\s", "", s or "")
    b, c, a = sq(before)[-4:], sq(cur), sq(after)[:4]
    if not (b or a):
        return False
    txt = [sq(x[0]) for x in lines]
    pool = txt + [txt[i] + txt[i + 1] for i in range(len(txt) - 1)]
    pat = b + c + a
    return any(pat in t for t in pool)


def bigrams(s):
    return {s[i:i + 2] for i in range(len(s) - 1)}


def below(a, b):
    """b が a のすぐ下の行か（字の高さの 1.6 倍より近く、左右が半分より重なる）"""
    h = max(1, a[4] - a[2])
    ov = min(a[3], b[3]) - max(a[1], b[1])
    return 0 <= b[2] - a[2] <= 1.6 * h and ov > 0.5 * min(a[3] - a[1], b[3] - b[1])


def locate_text_fast(lines, before, cur, after, th=0.5):
    """locate_text の前に、字の2字の組が2つ以上合う行と、その上と下の行だけに絞る。続く2行は、並びの順でなく、
    画像の上で、すぐ下にある行とする（OCR の行の並びは、欄をまたいで前後することがあるため）"""
    q = nk(before) + nk(cur) + nk(after)
    bq = bigrams(q)
    keep = set()
    for i, x in enumerate(lines):
        if len(bq & bigrams(nk(x[0]))) >= 2:
            keep.add(i)
    near = set(keep)
    for i in keep:
        for j, y in enumerate(lines):
            if below(lines[i], y) or below(y, lines[i]):
                near.add(j)
    keep = sorted(near)
    if not keep:
        return None
    sub = [lines[k] for k in keep]
    pairs = [(a, b) for a in range(len(sub)) for b in range(len(sub)) if a != b and below(sub[a], sub[b])]
    return locate_text(sub, before, cur, after, pairs=pairs, th=th)


def ocr_lines_in(lines, box):
    x0, y0, x1, y1 = box
    return [x for x in lines if x[1] < x1 and x[3] > x0 and x[2] < y1 and x[4] > y0]


def nendo_label(r):
    n = r.get("nendo", "")
    if r.get("shu") == "kijun":
        return ["(H26)", "H26", "基準値"]
    if r.get("shu") == "mokuhyochi":
        m = re.search(r"（(.+?)）", n)
        return ["(" + m.group(1) + ")" if m else n, "目標値"]
    return [n, n.replace("R1", "R元")]


def locate_kpi(lines, r, col):
    """KPI の表の行（年度の見出しと、目標・実績・達成率の字）を、OCR の行の箱で探す。返り値は locate_text と同じ形"""
    labels = [nk(x) for x in nendo_label(r)]
    vals = [nk(r.get(c, "")) for c in ("mokuhyo", "jisseki", "tasseiritsu", "mokuhyo_ji", "jisseki_ji", "tasseiritsu_ji") if r.get(c)]
    best = None
    for L in lines:
        t = nk(L[0])
        if not any(lb and lb in t for lb in labels):
            continue
        h = max(10, L[4] - L[2])
        cy = (L[2] + L[4]) / 2
        band = [x for x in lines if abs((x[2] + x[4]) / 2 - cy) < 0.7 * h and -h <= x[1] - L[1] <= 40 * h]
        got = [x for x in band if any(v and v in nk(x[0]) for v in vals)]
        sc = len({v for v in vals for x in band if v and v in nk(x[0])})
        if best is None or sc > best[0]:
            best = (sc, L, got)
    if best is None or (best[0] == 0 and vals):
        # 年度の見出しが OCR で読めていないとき：目標・実績・達成率の字の箱が並ぶ帯を探す（帯が1つに決まるときだけ）
        bands = []
        for L in lines:
            if not any(v and v == nk(L[0]) or (v and len(v) >= 3 and v in nk(L[0])) for v in vals):
                continue
            h = max(10, L[4] - L[2])
            cy = (L[2] + L[4]) / 2
            band = [x for x in lines if abs((x[2] + x[4]) / 2 - cy) < 0.7 * h and abs(x[1] - L[1]) < 30 * h]
            got = [x for x in band if any(v and (v == nk(x[0]) or (len(v) >= 3 and v in nk(x[0]))) for v in vals)]
            sc = sum(len(v) for v in {v for v in vals for x in got if v == nk(x[0]) or (len(v) >= 3 and v in nk(x[0]))})
            bands.append((sc, round(cy / max(1, h)), got))
        if not bands:
            return None
        top = max(b[0] for b in bands)
        tops = {b[1] for b in bands if b[0] == top}
        if len(tops) != 1 or top < 3:
            return None
        got = next(b[2] for b in bands if b[0] == top)
        x0 = min(b[1] for b in got)
        L = ("", max(0, x0 - 600), min(b[2] for b in got), x0, max(b[4] for b in got))
        best = (top, L, got)
    sc, L, got = best
    boxes = [L] + got
    box = (min(b[1] for b in boxes), min(b[2] for b in boxes), max(b[3] for b in boxes), max(b[4] for b in boxes))
    v = nk(r.get(col, ""))
    mk = next((x for x in got if v and v in nk(x[0])), None)
    mark = (mk[1], mk[3], mk[2], mk[4], "waku") if mk else None
    return dict(box=box, mark=mark, score=round(sc / max(1, len(vals)), 2), lines=[b[0] for b in boxes if b[0]])


MAXW = 1500     # 切り出しの幅の上限（300dpi の画像の画素）
OUTW = 1200     # 書き出す画像の幅の上限


def crop_box(size, loc, wide=False):
    """切り出す範囲。当たった行の範囲に、上下と左右の余白を足す。幅が広い行は、印のまわりだけにする"""
    W, H = size
    x0, y0, x1, y1 = loc["box"]
    n = max(1, len(loc.get("lines") or [1]))
    lh = max(20, (y1 - y0) / n)
    pady, padx = lh * (1.8 if wide else 0.5), lh * 1.5
    bx = [x0 - padx, y0 - pady, x1 + padx, y1 + pady]
    if bx[2] - bx[0] > MAXW and not loc.get("hiro"):
        c = (loc["mark"][0] + loc["mark"][1]) / 2 if loc.get("mark") else (x0 + x1) / 2
        bx[0] = max(bx[0], c - MAXW / 2)
        bx[2] = bx[0] + MAXW
    bx = [max(0, int(bx[0])), max(0, int(bx[1])), min(W, int(bx[2])), min(H, int(bx[3]))]
    return bx


def save_crop(img, loc, path, wide=False, quality=60):
    from PIL import ImageDraw
    bx = crop_box(img.size, loc, wide)
    c = img.crop(bx).convert("L")
    if loc.get("mark"):
        a, b, y0, y1, kind = loc["mark"]
        d = ImageDraw.Draw(c)
        if kind == "tate":   # 字の無い所（抜けた字）：字のあいだに縦の線
            d.rectangle([a - bx[0] - 2, y0 - bx[1] + 2, a - bx[0] + 1, y1 - bx[1] - 2], fill=0)
        else:                # 字のある所：字のまわりに枠
            d.rectangle([a - bx[0] - 5, y0 - bx[1] + 1, b - bx[0] + 5, y1 - bx[1] - 1], outline=0, width=3)
    if c.width > OUTW:
        c = c.resize((OUTW, max(1, round(c.height * OUTW / c.width))))
    c.save(path, "JPEG", quality=quality, optimize=True)
    return c.size


def load_tess(path):
    """tesseract の tsv（--psm 11）の、字の行。[(text, x0, y0, x1, y1)]"""
    rows = collections.OrderedDict()
    with open(path, encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE):
            if r.get("level") != "5" or not (r.get("text") or "").strip():
                continue
            k = (r["block_num"], r["par_num"], r["line_num"])
            x0, y0 = int(r["left"]), int(r["top"])
            rows.setdefault(k, []).append((r["text"], x0, y0, x0 + int(r["width"]), y0 + int(r["height"])))
    out = []
    for ws in rows.values():
        out.append(("".join(w[0] for w in ws), min(w[1] for w in ws), min(w[2] for w in ws), max(w[3] for w in ws), max(w[4] for w in ws)))
    return out
