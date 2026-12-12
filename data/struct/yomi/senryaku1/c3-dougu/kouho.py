"""4冊（文字の層の無い冊）の欄の文（2人の読みが同じ字）を、OCR の下書き（回して読んだもの）と字の並びで比べ、違いの候補を出す。
OCR は値に使わない。候補は画像で確かめる所を挙げるためだけに使う。"""
import csv, json, os, re, sys, unicodedata, difflib, collections
ROOT = '/tmp/s1c/hino-town-docs'
OCR = '/tmp/s1ocr/out'
def nk(s): return unicodedata.normalize('NFKC', s)
def nmap(s):
    out, idx = [], []
    for i, ch in enumerate(s):
        if ch.isspace(): continue
        for x in nk(ch):
            if not x.isspace(): out.append(x); idx.append(i)
    return ''.join(out), idx
def ocr_lines(doc, page):
    f = f'{OCR}/{doc}/p-{page:02d}.json'
    if not os.path.exists(f): f = f'{OCR}/{doc}/p-{page:03d}.json'
    if not os.path.exists(f):
        g = f'{ROOT}/data/ocr/{doc}.txt'
        if os.environ.get('DATA_OCR') and os.path.exists(g):
            P = open(g, encoding='utf-8').read().split('\f')
            return [(l, None) for l in P[page-1].split('\n')] if page <= len(P) else None
        return None
    d = json.load(open(f, encoding='utf-8'))
    out = []
    for blk in d['contents']:
        for x in blk:
            out.append((x['text'], x['boundingBox']))
    return out
HIRA = re.compile(r'^[ぁ-ゟ]+$')
KANJI = re.compile(r'^[一-鿿々]+$')
def kind_of(t, i1, i2, j1, j2, item, ol):
    u, v = item[i1:i2], ol[j1:j2]   # u は読み、v は OCR
    if t == 'delete' and 1 <= len(u) <= 3:
        return '読みにあって OCR に無い字（脱字・送り仮名・助詞の候補）'
    if t == 'insert' and 1 <= len(v) <= 3:
        nb = (item[i1-1:i1] if i1 > 0 else '') + item[i1:i1+1]
        if all(c in nb for c in v) or (len(v) >= 2 and len(set(v)) == 1):
            return 'OCR で字が重なる（同じ字の重なりの候補）'
        return 'OCR にあって読みに無い字'
    if t == 'replace' and 1 <= len(u) <= 3 and 1 <= len(v) <= 3:
        if KANJI.match(u) and KANJI.match(v) and len(u) == len(v):
            return '漢字の違い（誤変換の候補）'
        if HIRA.match(u) and HIRA.match(v):
            return 'かなの違い'
        return '字の違い'
    return None
def main(docs, out_path):
    rows = list(csv.DictReader(open(os.environ.get('BUN', f'{ROOT}/data/struct/senryaku1-bun.tsv'), encoding='utf-8'), delimiter='\t', quoting=csv.QUOTE_NONE))
    by = collections.defaultdict(list)
    for r in rows:
        if r['doc'] in docs and r['line']:
            by[(r['doc'], int(r['page']))].append(r)
    cands = []
    stat = collections.Counter()
    for (doc, page), items in sorted(by.items()):
        ol = ocr_lines(doc, page)
        if ol is None: stat['OCR が無いページ'] += 1; continue
        norm = [(nmap(r['line'])[0], r) for r in items]
        for text, box in ol:
            on = nmap(text)[0]
            if len(on) < 6: continue
            best = None
            for itn, r in norm:
                if not itn: continue
                m = difflib.SequenceMatcher(None, itn, on, autojunk=False).find_longest_match(0, len(itn), 0, len(on))
                if m.size < 4: continue
                lo = max(0, m.a - m.b - 3); hi = min(len(itn), m.a + (len(on) - m.b) + 3)
                sm = difflib.SequenceMatcher(None, itn[lo:hi], on, autojunk=False)
                matched = sum(b.size for b in sm.get_matching_blocks())
                bl = [b for b in sm.get_matching_blocks() if b.size]
                span = bl[-1].a + bl[-1].size - bl[0].a
                score = (matched, -(span - matched))   # 同じ字が多く、読みの側の飛びが少ない項目
                if best is None or score > best[0]: best = (score, itn, r, lo, hi, sm)
            if not best: continue
            (score, _), itn, r, lo, hi, sm = best
            stat['OCR の行'] += 1
            if score < 0.8 * len(on): stat['当たらない OCR の行'] += 1; continue
            stat['当たった OCR の行'] += 1
            blocks = [b for b in sm.get_matching_blocks() if b.size]
            a0 = blocks[0].a; a1 = blocks[-1].a + blocks[-1].size
            for t, i1, i2, j1, j2 in sm.get_opcodes():
                if t == 'equal' or i1 < a0 or i2 > a1 or i1 == a0 and t != 'equal' and i1 == 0: continue
                if i1 <= a0 or i2 >= a1: continue   # 行の端の違いは、行の切れ目による
                k = kind_of(t, lo + i1, lo + i2, j1, j2, itn, on)
                if not k: stat['大きい違い'] += 1; continue
                u = itn[lo+i1:lo+i2]; v = on[j1:j2]
                cands.append(dict(id=str(len(cands) + 1), doc=doc, page=page, ran=r['ran'], n=r['n'], kind=k, yomi=u, ocr=v,
                                  mae=itn[max(0, lo+i1-8):lo+i1], ato=itn[lo+i2:lo+i2+8], ocr_gyo=on, box=json.dumps(box)))
    with open(out_path, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(cands[0].keys()) if cands else ['doc'], delimiter='\t', lineterminator='\n')
        w.writeheader(); w.writerows(cands)
    print(stat); print(collections.Counter(c['kind'] for c in cands)); print(len(cands))
if __name__ == '__main__':
    main(set(sys.argv[2:]), sys.argv[1])
