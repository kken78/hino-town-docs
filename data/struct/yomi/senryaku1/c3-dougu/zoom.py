"""候補の OCR の行の部分を、もとの PDF から 600dpi で作った画像で切り出す（300dpi の座標を2倍にする）。frac で行の中の範囲を絞る。"""
import csv, json, sys, subprocess, os
from PIL import Image
rows = {r['id']: r for r in csv.DictReader(open(sys.argv[1], encoding='utf-8'), delimiter='\t')}
r = rows[sys.argv[2]]; out = sys.argv[3]
f0, f1 = (float(x) for x in (sys.argv[4].split(':') if len(sys.argv) > 4 else ('0', '1')))
doc, page = r['doc'], int(r['page'])
rot = os.environ.get('NOROT') is None
png = f'/tmp/s1c3/z-{doc}-{page}.png'
if not os.path.exists(png):
    subprocess.run(['pdftoppm', '-r', '600', '-gray', '-png', '-singlefile', '-f', str(page), '-l', str(page),
                    f'/mnt/user-data/uploads/hino-town-docs/sources_raw/{doc}.pdf', png[:-4]], check=True)
Image.MAX_IMAGE_PIXELS = None
im = Image.open(png)
if rot: im = im.rotate(-90, expand=True) if not os.environ.get("NOROT") else im
box = json.loads(r['box']); xs = [p[0] * 2 for p in box]; ys = [p[1] * 2 for p in box]
x0, x1 = min(xs), max(xs); w = x1 - x0
im.crop((int(x0 + w * f0) - 20, min(ys) - 20, int(x0 + w * f1) + 20, max(ys) + 20)).save(out)
