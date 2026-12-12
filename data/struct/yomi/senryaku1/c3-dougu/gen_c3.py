"""判定（kettei のファイル：id<TAB>kettei<TAB>ji<TAB>riyu、kettei は a・b・dochira-demo-nai・yomenai・betsu）から、c3.tsv の行と c3-kouho.tsv を作る。"""
import csv, sys, unicodedata, os
ROOT = '/tmp/s1c/hino-town-docs'
def nk(s): return unicodedata.normalize('NFKC', s)
def nmap(s):
    out, idx = [], []
    for i, ch in enumerate(s):
        if ch.isspace(): continue
        for x in nk(ch):
            if not x.isspace(): out.append(x); idx.append(i)
    return ''.join(out), idx
bun = {(r['doc'], r['page'], r['ran'], r['n']): r['line'] for r in csv.DictReader(
    open(f'{ROOT}/data/struct/senryaku1-bun.tsv', encoding='utf-8'), delimiter='\t', quoting=csv.QUOTE_NONE)}
def raw_place(line, mae, yomi, ato):
    """正規化した mae+yomi+ato の所を、もとの字の (始め, 終わり) で返す（yomi の所）"""
    ln, idx = nmap(line)
    pat = mae + yomi + ato
    i = ln.find(pat)
    assert i >= 0 and ln.find(pat, i + 1) < 0, (mae, yomi, ato, line)
    s = i + len(mae); e = s + len(yomi)
    rs = idx[s] if s < len(idx) else len(line)
    re_ = idx[e - 1] + 1 if e > s else rs
    return rs, re_
def main(kouho_tsv, kettei_tsv, out_c3, out_kouho, selected_tsv):
    K = {r['id']: r for r in csv.DictReader(open(kouho_tsv, encoding='utf-8'), delimiter='\t')}
    sel = {r['id'] for r in csv.DictReader(open(selected_tsv, encoding='utf-8'), delimiter='\t')}
    D = {}
    for l in open(kettei_tsv, encoding='utf-8'):
        if not l.strip() or l.startswith('#'): continue
        p = l.rstrip('\n').split('\t') + ['', '', '', '']
        D[p[0]] = (p[1], p[2], p[3], p[4])
    assert set(D) == sel, (sorted(sel - set(D)), sorted(set(D) - sel))
    c3, seen = [], set()
    for i in sorted(D, key=int):
        k, ji, riyu, aov = D[i]
        c = K[i]
        if k in ('betsu', 'onaji'): continue
        line = bun[(c['doc'], c['page'], c['ran'], c['n'])]
        s, e = raw_place(line, c['mae'], c['yomi'], c['ato'])
        a = line[s:e]; b = c['ocr']
        if aov:   # 同じ所の違いをまとめた（読みの字 aov を、画像の字 ji にする）
            j = line.find(aov, max(0, s - len(aov)))
            assert j >= 0 and line.count(aov) == 1, aov
            s, e = j, j + len(aov); a = aov; b = ji
        if k == 'b' and not ji:
            ji = b
        if k in ('b', 'dochira-demo-nai') and (not ji or not a):
            s, e = max(0, s - 1), min(len(line), e + 1)
            ctx0, ctx1 = line[s:s + (1 if s < len(line) else 0)], line[e - 1:e]
            a = line[s:e]; b = ctx0 + b + ctx1; ji = ctx0 + ji + ctx1
        n = 6
        while True:
            mae, ato = line[max(0, s - n):s], line[e:e + n]
            if line.count(mae + a + ato) == 1 or n > 40: break
            n += 4
        key = (c['doc'], c['page'], c['ran'], c['n'], mae, a, ato)
        if key in seen: continue
        seen.add(key)
        c3.append(dict(doc=c['doc'], page=c['page'], basho=f"{c['ran']} {c['n']}：mae「{mae}」ato「{ato}」", a=a, b=b,
                       kettei=k, ji=ji if k != 'a' else a, riyu=riyu))
    w = csv.DictWriter(open(out_c3, 'w', encoding='utf-8', newline=''), fieldnames=['doc', 'page', 'basho', 'a', 'b', 'kettei', 'ji', 'riyu'],
                       delimiter='\t', lineterminator='\n', quoting=csv.QUOTE_NONE, escapechar=None)
    w.writeheader(); w.writerows(c3)
    cols = ['doc', 'page', 'ran', 'n', 'kind', 'yomi', 'ocr', 'mae', 'ato', 'ocr_gyo', 'erabu', 'kekka']
    w = csv.DictWriter(open(out_kouho, 'w', encoding='utf-8', newline=''), fieldnames=cols, delimiter='\t', lineterminator='\n',
                       quoting=csv.QUOTE_NONE, escapechar='\\')
    w.writeheader()
    for i in sorted(K, key=int):
        c = K[i]
        kk = {'a': '画像は2人の読みのとおり', 'b': '画像は OCR の下書きの字', 'dochira-demo-nai': '画像はどちらでもない',
              'yomenai': '画像で読めない', 'betsu': '別の所', 'onaji': 'ほかの候補と同じ所（まとめて確かめた）'}.get(D.get(i, ('',))[0], '')
        w.writerow({**{x: c[x] for x in cols[:10]}, 'erabu': '1' if i in sel else '', 'kekka': kk})
    print(len(c3), 'c3 rows')
if __name__ == '__main__':
    main(*sys.argv[1:6])
