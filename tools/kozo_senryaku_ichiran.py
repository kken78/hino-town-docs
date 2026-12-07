"""施策検証結果一覧表の構造化（DOCS_SCHEMA.md §13.17 の「施策検証結果一覧表の表」・13.10）。標準ライブラリだけで動く。
tools/kozo.py から呼ぶ。

  python3 -B tools/kozo.py senryaku-ichiran-kian
        AI 2人の読み（data/struct/yomi/senryaku/<資料の id>/ichiran-a.tsv・ichiran-b.tsv）から、
        data/struct/senryaku-ichiran.tsv を起票する
  python3 -B tools/kozo.py senryaku-ichiran-check [<照合の一覧の TSV>]
        表を原典の文字と読みで照合・検算し（段1・段2）、照合（シートの検証結果、報告書どうし、量的検証と KPIの達成度）
        の違いを出し、検収の台帳 data/struct/audit/senryaku.tsv の senryaku-ichiran の行を書き直す。
        照合の一覧の TSV を指定すると、違いの一覧をそのファイルにも書く
  python3 -B tools/kozo.py senryaku-ichiran-selftest
        段1 の道具に、誤りを入れた表を読ませて、誤りを見つけることを確かめる

起票は、2人の読みが同じ値だけを書く。違う値は空にし、行の note に2人の読みを書いて、一覧を出す（段1 で要人確認になる）。
読みのファイルが無い報告書は飛ばして知らせ、表にその報告書の行があれば保つ。
台帳は、senryaku-ichiran 以外の行（施策検証シート）を変えずに、senryaku-ichiran の行だけを書き直す。
"""
import copy
import os
import re
import shutil
import sys
import tempfile
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import htd  # noqa: E402
import kozo  # noqa: E402
import kozo_senryaku as ks  # noqa: E402
from kozo import Stop, join_note, row_key, write_table, struct_dir, AUDIT_COLS, ISSUE_COLS  # noqa: E402

ROOT = htd.ROOT
TODAY = kozo.TODAY

TABLE = "senryaku-ichiran"
TEN = ["ten1", "ten2", "ten3", "ten4", "ten5"]
VAL = TEN + ["gokei", "ryo", "shitsu", "kekka"]
ICHIRAN_COLS = ["doc", "page", "kihon_no", "no", "nendo"] + VAL + ["note"]
YOMI_COLS = ["page", "kihon_no", "no", "nendo"] + VAL + ["note"]
AUDIT = ["nendo"] + VAL
NENDO = ["R3", "R4", "R5", "R6", "R7"]
N_SHISAKU = 40
TITLE = "施策検証結果一覧表"
SHASEN = "斜線"
SHASEN_COL = "shasen"   # 斜線かどうかの2人の読みが違うときの注の列の名前
SHOGO_COLS = ["doc", "shogo", "row", "cols", "ichiran", "aite", "note"]
kozo.TABLES.setdefault(TABLE, ("senryaku-ichiran.tsv", ICHIRAN_COLS))

RE_NUM = re.compile(r"[0-9]+")
RE_RYO = re.compile(r"量[A-Z]")
RE_SHITSU = re.compile(r"質[A-Z]")
RE_KEKKA = re.compile(r"[A-Z]")
RE_TASSEIDO = re.compile(r"([0-9]+(?:\.[0-9]+)?)%")
RE_H4_DONE = re.compile(r"(?:^|。)H4 (?:[0-9]+点|追加) ([^（。]+)")
OK_STATUS = ("未判断", "原典のまま持つ")


class YomiError(Exception):
    """1冊の読みが決まりの形でない（その報告書を飛ばす）。"""


def rid(r):
    return f"{r['doc']}/{r['kihon_no']}-{r['no']}/{r['nendo']}"


def sort_key(r):
    return (r["doc"], int(r["page"] or 0), int(r["kihon_no"]), int(r["no"]), NENDO.index(r["nendo"]))


def is_shasen(r):
    return SHASEN in (r.get("note") or "").split("。")


def ryo_kubun(t):
    """KPIの達成度の字（「41.3%」）に、報告書の「２．検証方法」の量的検証の区分を当てる。当たらなければ None。"""
    m = RE_TASSEIDO.fullmatch(t or "")
    if not m:
        return None
    v = float(m.group(1))
    if v > 100:
        return None
    for lo, k in ((90, "S"), (70, "A"), (50, "B"), (30, "C"), (0, "D")):
        if v >= lo:
            return k
    return None


def nfkc(s):
    return unicodedata.normalize("NFKC", s or "")


# ---- 読み ----

def yomi_paths(root, doc):
    d = ks.yomi_dir(root, doc)
    return os.path.join(d, "ichiran-a.tsv"), os.path.join(d, "ichiran-b.tsv")


def load_reader(path):
    """読み1つ。{(kihon_no, no, nendo): 行}。形が決まりと違えば YomiError。"""
    try:
        rows = htd.read_tsv(path, YOMI_COLS)
    except htd.Stop as e:
        raise YomiError(str(e))
    out = {}
    name = os.path.basename(path)
    for i, r in enumerate(rows, 2):
        for c in ("page", "kihon_no", "no"):
            if not RE_NUM.fullmatch(r[c] or ""):
                raise YomiError(f"{name} の {i} 行め：{c}「{r[c]}」が数字でない")
        if r["nendo"] not in NENDO:
            raise YomiError(f"{name} の {i} 行め：nendo「{r['nendo']}」が R3〜R7 でない")
        k = (r["kihon_no"], r["no"], r["nendo"])
        if k in out:
            raise YomiError(f"{name} の {i} 行め：{k[0]}-{k[1]}/{k[2]} が2回ある")
        out[k] = r
    return out


def merge(doc, ra, rb):
    """2人の読みから、同じ値だけを取る（13.17 の「起票」）。(行, 違いの一覧, 読み手の注の一覧)。"""
    rows, diffs, memos = [], [], []
    for k in sorted(set(ra) | set(rb), key=lambda k: (int(k[0]), int(k[1]), NENDO.index(k[2]))):
        xa, xb = ra.get(k), rb.get(k)
        where = f"{doc} {k[0]}-{k[1]}/{k[2]}"
        notes = []
        if xa is None or xb is None:
            who = "a" if xb is None else "b"
            notes.append(f"行は {who} の読みにだけある")
            diffs.append(f"{where}：行は {who} の読みにだけある")
        xa = xa or {}
        xb = xb or {}
        pa, pb = xa.get("page"), xb.get("page")
        if pa and pb and pa != pb:
            raise YomiError(f"{where}：page が2人の読みで違う（a {pa}、b {pb}）")
        row = dict(doc=doc, page=pa or pb, kihon_no=k[0], no=k[1], nendo=k[2])
        sa, sb = SHASEN in (xa.get("note") or ""), SHASEN in (xb.get("note") or "")
        for c in VAL:
            va, vb = xa.get(c, ""), xb.get(c, "")
            if va == vb:
                row[c] = va
            else:
                row[c] = ""
                notes.append(ks.dnote(c, va, vb))
                diffs.append(f"{where} {c}：a「{va}」 b「{vb}」")
        if sa != sb:
            notes.append(ks.dnote(SHASEN_COL, SHASEN if sa else "", SHASEN if sb else ""))
            diffs.append(f"{where} 斜線：a「{SHASEN if sa else ''}」 b「{SHASEN if sb else ''}」")
        row["note"] = join_note(SHASEN if sa and sb else "", *notes)
        rows.append(row)
        for who, x in (("a", xa), ("b", xb)):
            m = (x.get("note") or "").replace(SHASEN, "", 1).strip(" 。、") if SHASEN in (x.get("note") or "") \
                else (x.get("note") or "").strip()
            if m:
                memos.append(f"{where} {who}：{x.get('note')}")
    return rows, diffs, memos


def yomi_docs(root):
    d = ks.yomi_dir(root)
    if not os.path.isdir(d):
        return []
    return sorted(x for x in os.listdir(d) if os.path.isdir(os.path.join(d, x)))


def keep_shasen(rows, old_rows):
    """斜線かどうかを人が画像で決めた行（note の「人が画像で決めた：」に shasen）は、既存の行の斜線の注を保つ。"""
    old = {(r["doc"], r["kihon_no"], r["no"], r["nendo"]): r for r in old_rows}
    kept = []
    for r in rows:
        o = old.get((r["doc"], r["kihon_no"], r["no"], r["nendo"]))
        if not o or SHASEN_COL not in ks.human_cols(o["note"]) or SHASEN_COL not in ks.diff_cols(r["note"]):
            continue
        if is_shasen(o) and not is_shasen(r):
            r["note"] = join_note(SHASEN, r["note"])
        kept.append(rid(r) + " " + SHASEN_COL)
    return kept


def kian(root=ROOT, out=print):
    docs = yomi_docs(root)
    old = kozo.load_table(root, TABLE)
    rows, reps, skipped, code = [], {}, [], 0
    done = set()
    for doc in docs:
        pa, pb = yomi_paths(root, doc)
        if not os.path.exists(pa) and not os.path.exists(pb):
            continue
        if not (os.path.exists(pa) and os.path.exists(pb)):
            skipped.append((doc, f"{os.path.basename(pb if os.path.exists(pa) else pa)} が無い"))
            continue
        try:
            got, diffs, memos = merge(doc, load_reader(pa), load_reader(pb))
        except YomiError as e:
            skipped.append((doc, str(e)))
            code = 1
            continue
        rows += got
        reps[doc] = (diffs, memos)
        done.add(doc)
    kept = ks.keep_human(rows, old, ("doc", "kihon_no", "no", "nendo"), [], VAL)
    kept += keep_shasen(rows, old)
    keep_old = [r for r in old if r["doc"] not in done]
    rows = sorted(rows + keep_old, key=sort_key)
    write_table(os.path.join(struct_dir(root), "senryaku-ichiran.tsv"), ICHIRAN_COLS, rows)
    out(f"senryaku-ichiran {len(rows)} 行（読みから書いた報告書 {len(done)}、表にあった行を保った報告書 "
        f"{len({r['doc'] for r in keep_old})}）")
    for doc in sorted(done):
        drows = [r for r in rows if r["doc"] == doc]
        diffs, memos = reps[doc]
        out(f"{doc}：行 {len(drows)}、施策 {len({(r['kihon_no'], r['no']) for r in drows})}、"
            f"斜線の行 {sum(1 for r in drows if is_shasen(r))}")
        out(f"  2人の読みが違う値（書いていない）{len(diffs)}" + "".join(f"\n    {x}" for x in diffs))
        if memos:
            out(f"  読み手の注（表に入れない）{len(memos)}" + "".join(f"\n    {x}" for x in memos))
    for doc, why in skipped:
        out(f"{doc}：飛ばした（{why}）")
    for doc in sorted({r["doc"] for r in keep_old}):
        out(f"{doc}：読みが無いので、表にあった行を保った")
    if kept:
        out(f"人が書いた値を保った {len(kept)}：" + " ".join(kept))
    return code, rows


# ---- 段1・段2 ----

def diff_open(r):
    """2人の読みが違う注のうち、人が値を決めていないものがあるか。斜線の行は、人が決めた列が空でよい。"""
    note = r.get("note", "")
    if ks.DIFF not in note:
        return False
    hc = ks.human_cols(note)
    for part in note.split("。"):
        if ks.DIFF not in part:
            continue
        m = re.match(r"^([^\s。]+) は" + ks.DIFF, part)
        if not m or m.group(1) not in hc:
            return True
        c = m.group(1)
        if c != SHASEN_COL and not r.get(c) and not is_shasen(r):
            return True
    return False


def load_issues(root, doc):
    path = os.path.join(struct_dir(root), "issues", f"{doc}.tsv")
    if not os.path.exists(path):
        return []
    return htd.read_tsv(path, ISSUE_COLS)


class Src:
    def __init__(self, root):
        self.root = root
        self.c = {}

    def pages(self, doc):
        if ("p", doc) not in self.c:
            self.c[("p", doc)] = ks.Pages(self.root, doc)
        return self.c[("p", doc)]

    def lines(self, doc, page):
        """そのページの data/text_raw の行（前後の空白を除き、空白の続きを1つにしたもの）の集まり。"""
        k = ("l", doc, page)
        if k not in self.c:
            self.c[k] = {" ".join(x.split()) for x in self.pages(doc).raw_lines(page)}
        return self.c[k]

    def ichiran_pages(self, doc):
        k = ("i", doc)
        if k not in self.c:
            pg = self.pages(doc)
            self.c[k] = {p for p in range(1, len(pg.raw) + 1) if TITLE in ks.flat(pg.raw[p - 1])}
        return self.c[k]

    def readers(self, doc):
        k = ("y", doc)
        if k not in self.c:
            pa, pb = yomi_paths(self.root, doc)
            if os.path.exists(pa) and os.path.exists(pb):
                try:
                    self.c[k] = {(r["kihon_no"], r["no"], r["nendo"]): r
                                 for r in merge(doc, load_reader(pa), load_reader(pb))[0]}
                except YomiError:
                    self.c[k] = None
            else:
                self.c[k] = None
        return self.c[k]

    def issues(self, doc):
        k = ("s", doc)
        if k not in self.c:
            self.c[k] = load_issues(self.root, doc)
        return self.c[k]


def check(I, S, src):
    """段1（と段2 の判定）。{row: {fails:[(列, 理由)], agree, genten:[注]}}。S は senryaku-sheet の行。"""
    res = {rid(r): dict(fails=[], agree=ks.DIFF not in r["note"], genten=[]) for r in I}
    for doc in sorted({r["doc"] for r in I}):
        rows = [r for r in I if r["doc"] == doc]
        fy = ks.fiscal_year(doc)
        ipages = src.ichiran_pages(doc)
        yomi = src.readers(doc)
        # (2) 形：施策の数と組、施策ごとの年度の行
        pol = {}
        for r in rows:
            pol.setdefault((r["kihon_no"], r["no"]), []).append(r)
        if len(pol) != N_SHISAKU:
            for r in rows:
                res[rid(r)]["fails"].append(("形", f"施策の数が {len(pol)}（{N_SHISAKU} でない）"))
        sheet = {(s["kihon_no"], s["no"]) for s in S if s["doc"] == doc}
        if sheet and set(pol) != sheet:
            extra = sorted(set(pol) - sheet)
            lack = sorted(sheet - set(pol))
            msg = "施策の組が senryaku-sheet と違う（" + "、".join(
                [f"一覧にだけある {k[0]}-{k[1]}" for k in extra] + [f"一覧に無い {k[0]}-{k[1]}" for k in lack])[:200] + "）"
            for r in rows:
                res[rid(r)]["fails"].append(("形", msg))
        if not sheet:
            byk = {}
            for k in pol:
                byk.setdefault(k[0], []).append(int(k[1]))
            for kn, ns in byk.items():
                if sorted(ns) != list(range(1, len(ns) + 1)):
                    for r in rows:
                        if r["kihon_no"] == kn:
                            res[rid(r)]["fails"].append(("no", f"基本目標 {kn} の施策の番号が1から順でない"))
        for k, rs in pol.items():
            if sorted(r["nendo"] for r in rs) != NENDO:
                for r in rs:
                    res[rid(r)]["fails"].append(("nendo", "年度の行が R3〜R7 の5つでない"))
            if len({r["page"] for r in rs}) != 1:
                for r in rs:
                    res[rid(r)]["fails"].append(("page", "施策の年度の行のページが同じでない"))
        for r in rows:
            f = res[rid(r)]["fails"]
            if diff_open(r):
                f.append(("note", ks.DIFF))
            page = int(r["page"] or 0)
            if page not in ipages:
                f.append(("page", f"p.{page} は一覧表のページでない"))
            sh = is_shasen(r)
            later = int(r["nendo"][1:]) > fy
            if sh != later:
                f.append(("note", "斜線の行は報告書の年度より後の年度の行でない" if sh else
                          "報告書の年度より後の年度の行が斜線でない"))
            hc = ks.human_cols(r["note"])
            if sh:
                if any(r[c] for c in VAL):
                    f.append(("値", "斜線の行に字がある"))
            else:
                for c in VAL:
                    v = r[c]
                    if not v:
                        if not (c in hc or ks.DIFF in r["note"] and c in ks.diff_cols(r["note"])):
                            f.append((c, "空"))
                        continue
                    rx = RE_NUM if c in TEN + ["gokei"] else dict(ryo=RE_RYO, shitsu=RE_SHITSU, kekka=RE_KEKKA)[c]
                    if not rx.fullmatch(v):
                        f.append((c, f"字の形が決まりと違う（「{v}」）"))
                lines = src.lines(r["doc"], page)
                if all(RE_NUM.fullmatch(r[c] or "") for c in TEN + ["gokei"]):
                    seq = " ".join(r[c] for c in TEN + ["gokei"])
                    if seq not in lines:
                        f.append(("ten1〜gokei", f"「{seq}」が p.{page} の data/text_raw の行に無い"))
                    s = sum(int(r[c]) for c in TEN)
                    if s != int(r["gokei"]):
                        hit = [x for x in src.issues(doc) if f"{TABLE} {rid(r)}" in x["where"] and
                               x["status"] in OK_STATUS]
                        if hit:
                            res[rid(r)]["genten"].append(f"段1 不一致（原典）：issues/{doc}.tsv no.{hit[0]['no']}")
                        else:
                            f.append(("gokei", f"①〜⑤の和 {s} が合計 {r['gokei']} と違う"))
                if r["ryo"] and r["kekka"]:
                    seq = f"{r['ryo']} {r['kekka']}"
                    if seq not in lines:
                        f.append(("ryo・kekka", f"「{seq}」が p.{page} の data/text_raw の行に無い"))
            # 起票の読みとの照合
            if yomi is None:
                f.append(("doc", "2人の読みが無い"))
            else:
                y = yomi.get((r["kihon_no"], r["no"], r["nendo"]))
                if y is None:
                    f.append(("doc", "読みに無い行"))
                else:
                    for c in ["page"] + VAL:
                        if c in hc and not y[c]:
                            continue
                        if r[c] != y[c]:
                            f.append((c, f"読みの値「{y[c]}」と違う"))
                    if is_shasen(y) != sh and SHASEN_COL not in hc:
                        f.append(("note", "斜線かどうかが読みと違う"))
    return res


# ---- 照合 ----

def shogo(I, S):
    """照合（検収ではない）。(違いの一覧, {row: [注]}, 数えたもの)。"""
    items, marks = [], {}
    cnt = dict(a_skip=0, c_skip=0, c_none=0)
    sheet = {(s["doc"], s["kihon_no"], s["no"]): s for s in S}

    def add(doc, kind, rows, cols, ichiran, aite, note):
        items.append(dict(doc=doc, shogo=kind, row=rows[0] if len(rows) == 1 else "・".join(rows), cols=cols,
                          ichiran=ichiran, aite=aite, note=note))
        for x in rows:
            marks.setdefault(x, []).append(f"({kind}) {note}")

    for r in sorted(I, key=sort_key):
        if is_shasen(r) or r["nendo"] != f"R{ks.fiscal_year(r['doc'])}":
            continue
        s = sheet.get((r["doc"], r["kihon_no"], r["no"]))
        # (a) 報告書の年度の行の検証結果と、施策検証シートの検証結果
        if s is None or not s["kekka"] or not r["kekka"]:
            cnt["a_skip"] += 1
        elif nfkc(s["kekka"]) != nfkc(r["kekka"]):
            add(r["doc"], "a", [rid(r)], "kekka", r["kekka"], f"senryaku-sheet {r['doc']}/{s['page']} 「{s['kekka']}」",
                f"kekka：一覧「{r['kekka']}」、シート「{s['kekka']}」")
        # (c) 量的検証の字と、KPIの達成度に「２．検証方法」の区分を当てたもの
        if s is None or not s["tasseido"] or not r["ryo"]:
            cnt["c_skip"] += 1
        else:
            k = ryo_kubun(s["tasseido"])
            if k is None:
                cnt["c_none"] += 1
            elif nfkc(r["ryo"]) != "量" + k:
                add(r["doc"], "c", [rid(r)], "ryo", r["ryo"], f"senryaku-sheet {r['doc']}/{s['page']} tasseido「{s['tasseido']}」",
                    f"ryo：一覧「{r['ryo']}」、KPIの達成度「{s['tasseido']}」の区分は量{k}")
    # (b) 報告書どうしの、同じ施策・同じ年度の行
    grp = {}
    for r in I:
        if not is_shasen(r):
            grp.setdefault((r["kihon_no"], r["no"], r["nendo"]), []).append(r)
    for k in sorted(grp, key=lambda k: (int(k[0]), int(k[1]), NENDO.index(k[2]))):
        rs = sorted(grp[k], key=lambda r: r["doc"])
        for c in VAL:
            vals = [(r, r[c]) for r in rs if r[c]]
            if len({nfkc(v) for _, v in vals}) > 1:
                desc = "、".join(f"{r['doc']}「{v}」" for r, v in vals)
                add("・".join(r["doc"] for r, _ in vals), "b", [rid(r) for r, _ in vals], c, desc, "",
                    f"{c}：報告書で違う（{desc}）")
    return items, marks, cnt


# ---- 台帳 ----

def points(I, res, marks):
    """施策ごとの難しさの点数（13.17）。{(doc, kihon_no, no): (点, [理由])}。"""
    out = {}
    for r in I:
        k = (r["doc"], r["kihon_no"], r["no"])
        p, why = out.get(k, (0, []))
        if res[rid(r)]["fails"] and "段1" not in why:
            p, why = p + 3, why + ["段1"]
        if rid(r) in marks and "照合" not in why:
            p, why = p + 2, why + ["照合"]
        if ks.DIFF in r["note"] and "2人の読み" not in why:
            p, why = p + 2, why + ["2人の読み"]
        out[k] = (p, why)
    return out


def pick_h4(I, pts, marks):
    """報告書1冊ごとに施策を3つ（13.17）。{(doc, kihon_no, no): 枠の種類}。"""
    chosen = {}
    for doc in sorted({r["doc"] for r in I}):
        keys = sorted({(r["kihon_no"], r["no"]) for r in I if r["doc"] == doc}, key=lambda k: (int(k[0]), int(k[1])))

        def first(kn):
            return next((k for k in keys if k[0] == kn), None)

        def best(cands):
            cands = [k for k in cands if (doc,) + k not in chosen]
            return sorted(cands, key=lambda k: (-pts[(doc,) + k][0], int(k[0]), int(k[1])))[0] if cands else None

        def put(k, kind):
            if k is not None and (doc,) + k not in chosen:
                chosen[(doc,) + k] = kind

        put(first("1"), "基本目標1の最初の施策")
        diff = [k for k in keys if any(rid(r) in marks for r in I if (r["doc"], r["kihon_no"], r["no"]) == (doc,) + k)]
        if diff:
            put(best(diff), "照合で違いが出た施策")
            put(best(keys), "点が最も大きい施策")
        else:
            put(first("2"), "基本目標2の最初の施策")
            put(first("4"), "基本目標4の最初の施策")
    return chosen


def kept_h4(old_ledger):
    out = {}
    for r in old_ledger:
        if r["table"] != TABLE or not r["reviewer"] or r["reviewer"].startswith("auto:"):
            continue
        m = RE_H4_DONE.search(r["note"])
        if not m:
            continue
        doc, kn, _ = r["row"].split("/")
        kihon_no, no = kn.split("-")
        out[(doc, kihon_no, no)] = m.group(1).strip()
    return out


def audit(I, res, marks, old_ledger, today=TODAY):
    pts = points(I, res, marks)
    h4 = pick_h4(I, pts, marks)
    done = kept_h4(old_ledger)
    for doc in {k[0] for k in done}:
        h4 = {k: v for k, v in h4.items() if k[0] != doc}
        h4.update({k: v for k, v in done.items() if k[0] == doc})
    old = {r["key"]: r for r in old_ledger if r["table"] == TABLE}
    out, stats = [], dict(ai=0, ng=0, shogo=0, h4=0)
    for r in sorted(I, key=sort_key):
        s = res[rid(r)]
        value = "|".join(r[c] for c in AUDIT)
        source = f"{r['doc']} p.{r['page']}"
        key = row_key(TABLE, rid(r), ",".join(AUDIT), value, "", source)
        good = not s["fails"]
        notes = []
        reviewer = "auto:ai"
        if not good:
            notes.append("要人確認:段1 " + "・".join(f"{c}：{m}" for c, m in s["fails"]))
        elif not s["agree"]:
            good = False
            notes.append("要人確認:段2 2人の読みが同じでない")
        if rid(r) in marks:
            notes.append("要人確認:照合 " + "・".join(marks[rid(r)]))
            stats["shogo"] += 1
        pk = (r["doc"], r["kihon_no"], r["no"])
        if pk in h4:
            p, why = pts[pk]
            notes.append(f"要人確認:H4 {p}点 {h4[pk]}" + ("（" + "・".join(why) + "）" if why else ""))
            stats["h4"] += 1
        notes += s["genten"]
        new = dict(key=key, table=TABLE, row=rid(r), cols=",".join(AUDIT), value=value, unit="", source=source,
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
        else:
            stats["ai"] += 1
    return out, stats, h4


def ichiran_check(root=ROOT, out=print, today=TODAY, shogo_path=None):
    I = kozo.load_table(root, TABLE)
    if not I:
        raise Stop("data/struct/senryaku-ichiran.tsv が無い（先に senryaku-ichiran-kian）")
    S = ks.load_old_sheet(root)
    src = Src(root)
    res = check(I, S, src)
    items, marks, cnt = shogo(I, S)
    path = os.path.join(struct_dir(root), "audit", "senryaku.tsv")
    old = htd.read_tsv(path, AUDIT_COLS) if os.path.exists(path) else []
    led, stats, h4 = audit(I, res, marks, old, today)
    others = [r for r in old if r["table"] != TABLE]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_table(path, AUDIT_COLS, others + led)
    out(f"台帳の senryaku-ichiran の行 {len(led)}：段1・段2 で一致 {stats['ai']}（auto:ai）、"
        f"要人確認:段1・段2 {stats['ng']}、要人確認:照合 {stats['shogo']}、要人確認:H4 {stats['h4']}"
        f"（ほかの行 {len(others)} は変えていない）")
    for r in led:
        if r["note"].startswith("要人確認:段"):
            out(f"  {r['row']}\t{r['note']}")
    ng1 = sum(1 for r in led if r["note"].startswith("要人確認:段1"))
    kensan = sum(1 for x in res.values() if any(c == "gokei" and "和" in m for c, m in x["fails"]))
    out(f"段1 で合わない行 {ng1}（うち検算 {kensan}）")
    out(f"照合の違い {len(items)}（(a) {sum(1 for x in items if x['shogo'] == 'a')}、"
        f"(b) {sum(1 for x in items if x['shogo'] == 'b')}、(c) {sum(1 for x in items if x['shogo'] == 'c')}）。"
        f"(a) で比べなかった行 {cnt['a_skip']}、(c) で比べなかった行 {cnt['c_skip']}（KPIの達成度が空か、量的検証が空）、"
        f"区分の当たらない達成度 {cnt['c_none']}")
    for x in items:
        out("  " + "\t".join(x[c] for c in SHOGO_COLS))
    out(f"要人確認:H4 の施策 {len(h4)}")
    for (doc, kn, no), kind in sorted(h4.items()):
        out(f"  {doc}/{kn}-{no}\t{kind}")
    if shogo_path:
        write_table(shogo_path, SHOGO_COLS, items)
        out(f"照合の一覧：{shogo_path}")
    out(f"台帳：{os.path.relpath(path, root)}。終了コード 0")
    return 0, res, led, stats, items


# ---- 段1 の道具の確かめ ----

MUTATIONS = ["①〜⑤の点を変える", "合計を変える", "①と合計をそのページに無い並びに変える", "量的検証の字を変える",
             "検証結果の字を変える", "質的検証の字を変える", "年度の行を抜く", "施策を抜く", "斜線の行に字を入れる",
             "斜線でない行を斜線にする", "ページを変える"]


def selftest(root=ROOT, out=print):
    tmp = tempfile.mkdtemp(prefix="kozo-senryaku-ichiran-selftest-")
    try:
        if kozo.load_table(root, TABLE):
            data_root = root
            out("data/struct/ の表で確かめる")
        else:
            import test_kozo_senryaku_ichiran as t
            t.make_sample(tmp)
            kian(tmp, out=lambda *a: None)
            data_root = tmp
            out("data/struct/ に表が無いので、tools/test_kozo_senryaku_ichiran.py の見本で確かめる")
        I = kozo.load_table(data_root, TABLE)
        S = ks.load_old_sheet(data_root)
        src = Src(data_root)
        base = check(I, S, src)
        clean = [r for r in I if not base[rid(r)]["fails"]]
        plain = [r for r in clean if not is_shasen(r)]
        shasen = [r for r in clean if is_shasen(r)]
        total = [0] * len(MUTATIONS)
        found = [0] * len(MUTATIONS)
        missed = []

        def run(n, I2, targets, label):
            total[n] += 1
            res = check(I2, S, src)
            if any(res.get(k, {}).get("fails") for k in targets):
                found[n] += 1
            else:
                missed.append(f"{MUTATIONS[n]}：{label}")

        def mut(n, cands, fn):
            for r in ks.spread(cands):
                I2 = copy.deepcopy(I)
                fn(I2[I.index(r)])
                run(n, I2, [rid(r)], rid(r))

        def setc(c, fn):
            def f(r):
                r[c] = fn(r[c])
            return f

        def lines(r):
            return src.lines(r["doc"], int(r["page"]))

        mut(0, plain, setc("ten2", lambda v: str(int(v) + 1)))
        mut(1, plain, setc("gokei", lambda v: str(int(v) + 1)))

        def shift(r):
            r["ten1"], r["gokei"] = str(int(r["ten1"]) + 1), str(int(r["gokei"]) + 1)
        mut(2, [r for r in plain if " ".join([str(int(r["ten1"]) + 1)] + [r[c] for c in TEN[1:]] +
                                              [str(int(r["gokei"]) + 1)]) not in lines(r)], shift)

        def other(prefix, v, r, kekka):
            for ch in "SABCD":
                x = prefix + ch
                seq = f"{x} {r['kekka']}" if not kekka else f"{r['ryo']} {x}"
                if x != v and seq not in lines(r):
                    return x
            return None
        mut(3, [r for r in plain if other("量", r["ryo"], r, False)], lambda r: r.update(ryo=other("量", r["ryo"], r, False)))
        mut(4, [r for r in plain if other("", r["kekka"], r, True)], lambda r: r.update(kekka=other("", r["kekka"], r, True)))
        mut(5, plain, setc("shitsu", lambda v: v[1:]))
        for r in ks.spread(clean):
            I2 = [x for x in copy.deepcopy(I) if rid(x) != rid(r)]
            same = [rid(x) for x in I2 if (x["doc"], x["kihon_no"], x["no"]) == (r["doc"], r["kihon_no"], r["no"])]
            run(6, I2, same, rid(r))
        for r in ks.spread([x for x in clean if x["nendo"] == "R3"], 4):
            I2 = [x for x in copy.deepcopy(I) if (x["doc"], x["kihon_no"], x["no"]) != (r["doc"], r["kihon_no"], r["no"])]
            run(7, I2, [rid(x) for x in I2 if x["doc"] == r["doc"]], rid(r))
        mut(8, shasen, setc("gokei", lambda v: "0"))

        def to_shasen(r):
            for c in VAL:
                r[c] = ""
            r["note"] = join_note(SHASEN, r["note"])
        mut(9, plain, to_shasen)
        mut(10, clean, setc("page", lambda v: str(int(v) + 100)))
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
        if len(argv) == 2 and argv[1] == "senryaku-ichiran-kian":
            return kian()[0]
        if len(argv) in (2, 3) and argv[1] == "senryaku-ichiran-check":
            return ichiran_check(shogo_path=argv[2] if len(argv) == 3 else None)[0]
        if len(argv) == 2 and argv[1] == "senryaku-ichiran-selftest":
            return selftest()
    except Stop as e:
        print(f"止めた：{e}", file=sys.stderr)
        return 2
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
