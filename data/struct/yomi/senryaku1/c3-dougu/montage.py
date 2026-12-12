"""候補の OCR の行の部分を、ページの画像（300dpi、回したもの）から切り出し、番号と読みの字を付けて縦に並べる。"""
import csv, json, sys
from PIL import Image, ImageDraw, ImageFont
F = ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 26)
def crop(doc, page, box, pad=12):
    import os
    f = f'/tmp/s1ocr/in/{doc}/p-{page:02d}.png'
    if not os.path.exists(f): f = f'/tmp/s1ocr/in/{doc}/p-{page:03d}.png'
    im = Image.open(f)
    xs = [p[0] for p in box]; ys = [p[1] for p in box]
    return im.crop((max(0, min(xs)-pad), max(0, min(ys)-pad), max(xs)+pad, max(ys)+pad)).convert('RGB')
def main(tsv, ids, out, maxw=1400):
    rows = list(csv.DictReader(open(tsv, encoding='utf-8'), delimiter='\t'))
    by = {r['id']: r for r in rows}
    parts = []
    for i in ids:
        r = by[i]
        c = crop(r['doc'], int(r['page']), json.loads(r['box']))
        if c.width > maxw:
            c = c.resize((maxw, int(c.height * maxw / c.width)))
        lab = Image.new('RGB', (maxw, 40), 'white')
        ImageDraw.Draw(lab).text((4, 4), f"[{i}] 読み「{r['mae'][-6:]}【{r['yomi']}】{r['ato'][:6]}」 OCR【{r['ocr']}】", fill='red', font=F)
        parts.append(lab); parts.append(c)
    W = max(p.width for p in parts); H = sum(p.height for p in parts)
    M = Image.new('RGB', (W, H), 'white'); y = 0
    for p in parts:
        M.paste(p, (0, y)); y += p.height
    M.save(out)
if __name__ == '__main__':
    main(sys.argv[1], sys.argv[3].split(','), sys.argv[2])
