"""Generic writer: teach yolov8n a new class (id 80) from k reference photos taken from a YOLO-format pool, evaluate on a holdout yaml.

  python src/run_write.py --pool data/forklift_yolo/images/pool --holdout data/forklift_yolo/holdout.yaml --name forklift --k 10 --seed 0
"""
import sys, os, glob, json, random, argparse, time
sys.path.insert(0, os.path.dirname(__file__)); import wsp, torch, yaml
from ultralytics import YOLO
ap = argparse.ArgumentParser()
ap.add_argument('--pool', required=True); ap.add_argument('--holdout', required=True); ap.add_argument('--name', required=True)
ap.add_argument('--k', type=int, default=10); ap.add_argument('--seed', type=int, default=0); ap.add_argument('--method', default='diff')
ap.add_argument('--imgsz', type=int, default=640); ap.add_argument('--shrink', type=float, default=0.3); ap.add_argument('--n_bg', type=int, default=0)
ap.add_argument('--min_w', type=float, default=0.0, help='min box width fraction for a pool image to be a reference'); ap.add_argument('--single', action='store_true', help='references must contain exactly one object')
ap.add_argument('--device', default='mps'); ap.add_argument('--tag', default=''); ap.add_argument('--bg_q', type=float, default=0.9995); ap.add_argument('--bg_logit', type=float, default=-2.0); ap.add_argument('--pos_logit', type=float, default=2.0)
ap.add_argument('--ridge', type=float, default=0.1); ap.add_argument('--base', default='yolov8n.pt'); ap.add_argument('--no_eval', action='store_true'); ap.add_argument('--bg_neg_class', type=int, default=-1, help='COCO class id; adds --bg_neg COCO val images containing it as extra background (negative references, no photos of the new object needed)'); ap.add_argument('--bg_neg', type=int, default=50); ap.add_argument('--bg_coco', type=int, default=0, help='random COCO val images used as generic background (no labels needed)')
a = ap.parse_args(); random.seed(a.seed); R = os.environ.get('WSP_ROOT', os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cv2
def boxes_of(img):
    lab = img.replace('/images/', '/labels/').rsplit('.', 1)[0] + '.txt'
    if not os.path.exists(lab): return []
    im = cv2.imread(img); H, W = im.shape[:2]; out = []
    for l in open(lab):
        if not l.strip(): continue
        c, cx, cy, w, h = map(float, l.split())
        if int(c) == 80: out.append((cx * W - w * W / 2, cy * H - h * H / 2, cx * W + w * W / 2, cy * H + h * H / 2, w))
    return out
pool = sorted(glob.glob(f'{a.pool}/*.jpg')) + sorted(glob.glob(f'{a.pool}/*.png'))
cands, bgpool = [], []
for p in pool:
    bb = boxes_of(p)
    if not bb: bgpool.append((p, [])); continue
    if a.single and len(bb) != 1: continue
    if max(b[4] for b in bb) < a.min_w: continue
    cands.append((p, [b[:4] for b in bb]))
random.shuffle(cands); items = cands[:a.k]
items_bg = []
if a.n_bg:
    rest = [(p, [b[:4] for b in boxes_of(p)]) for p in pool if p not in {q for q, _ in items}]
    random.Random(a.seed + 100).shuffle(rest); items_bg = rest[:a.n_bg]
if a.bg_coco:
    cv = sorted(glob.glob(f'{R}/data/coco/coco/images/val2017/*.jpg')); random.Random(a.seed + 7).shuffle(cv); items_bg += [(p, []) for p in cv[:a.bg_coco]]
if a.bg_neg_class >= 0:   # negative references: COCO images that contain a confusable class; every cell in them is background
    def has(p):
        l = p.replace('/images/', '/labels/')[:-4] + '.txt'
        return os.path.exists(l) and any(x.split() and int(x.split()[0]) == a.bg_neg_class and float(x.split()[3]) > 0.2 for x in open(l))
    cv = [p for p in sorted(glob.glob(f'{R}/data/coco/coco/images/val2017/*.jpg')) if has(p)]; random.Random(a.seed + 11).shuffle(cv); items_bg += [(p, []) for p in cv[:a.bg_neg]]
print(f'{a.name}: write set {len(items)} of {len(cands)} candidates; background photos {len(items_bg)}')
m = YOLO(f'{R}/{a.base}'); t0 = time.time()
feat = wsp.collect(m, items, imgsz=a.imgsz, device='cpu', shrink=a.shrink)
if items_bg:
    fb = wsp.collect(m, items_bg, imgsz=a.imgsz, device='cpu', shrink=a.shrink, bg_only=True)
    feat['bg'] = [torch.cat([x, y]) for x, y in zip(feat['bg'], fb['bg'])]
rows = wsp.design_row(feat, method=a.method, target_bg_q=a.bg_q, bg_logit=a.bg_logit, target_pos_logit=a.pos_logit, ridge=a.ridge)
for i, r in enumerate(rows): print('scale', i, {k: r[2].get(k) for k in ('n_pos', 'n_bg', 'auroc', 'bg_q999_logit', 'a', 'b')})
m2, slot = wsp.add_class(m, rows, a.name)
tag = a.tag or f'{a.name}_{a.method}_k{a.k}_s{a.seed}'; out = wsp.save(m2, f'{R}/runs/{tag}.pt'); t_write = time.time() - t0
print(f'saved {out} numbers edited {wsp.edited_numbers(rows)} forward passes {len(items) + len(items_bg)} write time {t_write:.1f}s')
summary = {'tag': tag, 'name': a.name, 'k': a.k, 'seed': a.seed, 'method': a.method, 'imgsz': a.imgsz, 'n_bg': a.n_bg, 'bg_coco': a.bg_coco, 'ridge': a.ridge, 'refs': [os.path.basename(p) for p, _ in items], 'bg_neg_images': [os.path.basename(p) for p, _ in items_bg if a.bg_neg_class >= 0 and 'val2017' in p][-a.bg_neg:] if a.bg_neg_class >= 0 else [], 'write_s': round(t_write, 1), 'rows': [r[2] for r in rows]}
if not a.no_eval:
    res = YOLO(out).val(data=a.holdout, imgsz=a.imgsz, batch=8, device=a.device, conf=0.001, plots=False, verbose=False, project=f'{R}/runs/val', name=tag, exist_ok=True)
    ci = list(res.box.ap_class_index); j = ci.index(80) if 80 in ci else None
    summary.update({'AP50': round(float(res.box.ap50[j]), 4) if j is not None else None, 'AP': round(float(res.box.ap[j]), 4) if j is not None else None,
                    'P': round(float(res.box.p[j]), 4) if j is not None else None, 'R': round(float(res.box.r[j]), 4) if j is not None else None})
    print(json.dumps({k: summary[k] for k in ('tag', 'k', 'seed', 'AP50', 'AP', 'P', 'R')}))
json.dump(summary, open(f'{R}/runs/{tag}.json', 'w'), indent=1)
