"""Level-3 writer: K prototype channels + readout, from k reference photos; evaluates on the holdout."""
import sys, os, glob, json, random, argparse, time
sys.path.insert(0, os.path.dirname(__file__)); import wsp, wsp2, wsp3, torch
from ultralytics import YOLO
ap = argparse.ArgumentParser()
ap.add_argument('--pool', required=True); ap.add_argument('--holdout', required=True); ap.add_argument('--name', required=True)
ap.add_argument('--k', type=int, default=10); ap.add_argument('--seed', type=int, default=0); ap.add_argument('--K', type=int, default=2); ap.add_argument('--imgsz', type=int, default=640)
ap.add_argument('--bg_coco', type=int, default=50); ap.add_argument('--combine', action='store_true'); ap.add_argument('--zero_leak', action='store_true'); ap.add_argument('--no_whiten', action='store_true')
ap.add_argument('--ridge', type=float, default=1.0); ap.add_argument('--tag', default=''); ap.add_argument('--device', default='mps'); ap.add_argument('--no_eval', action='store_true')
a = ap.parse_args(); random.seed(a.seed); R = os.environ.get('WSP_ROOT', os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import cv2
def boxes_of(img):
    lab = img.replace('/images/', '/labels/').rsplit('.', 1)[0] + '.txt'
    if not os.path.exists(lab): return []
    im = cv2.imread(img); H, W = im.shape[:2]; out = []
    for l in open(lab):
        if not l.strip(): continue
        c, cx, cy, w, h = map(float, l.split())
        if int(c) == 80: out.append((cx * W - w * W / 2, cy * H - h * H / 2, cx * W + w * W / 2, cy * H + h * H / 2))
    return out
pool = sorted(glob.glob(f'{a.pool}/*.jpg')); cands = [(p, boxes_of(p)) for p in pool]; cands = [c for c in cands if c[1]]
random.shuffle(cands); items = cands[:a.k]
cv = sorted(glob.glob(f'{R}/data/coco/coco/images/val2017/*.jpg')); random.Random(a.seed + 7).shuffle(cv); items_bg = [(p, []) for p in cv[:a.bg_coco]]
m = YOLO(f'{R}/yolov8n.pt'); t0 = time.time()
per_scale, strides = wsp2.collect(m, items + items_bg, imgsz=a.imgsz, shrink=0.3)
designs = wsp3.design(per_scale, K=a.K, combine=a.combine, ridge=a.ridge, whiten=not a.no_whiten, seed=a.seed)
for i, d in enumerate(designs): print('scale', i, d['diag'] if d else None)
m2, used, n_edit = wsp3.apply(m, designs, a.name, zero_leak=a.zero_leak)
tag = a.tag or f'{a.name}_l3K{a.K}_k{a.k}_s{a.seed}'; out = wsp.save(m2, f'{R}/runs/{tag}.pt'); t_write = time.time() - t0
print(f'saved {out} channels {used} numbers edited {n_edit} forward passes {len(items) + len(items_bg)} write time {t_write:.1f}s')
summary = {'tag': tag, 'name': a.name, 'k': a.k, 'seed': a.seed, 'K': a.K, 'combine': a.combine, 'zero_leak': a.zero_leak, 'n_edit': n_edit, 'write_s': round(t_write, 1), 'diag': [d['diag'] if d else None for d in designs]}
if not a.no_eval:
    res = YOLO(out).val(data=a.holdout, imgsz=a.imgsz, batch=8, device=a.device, conf=0.001, plots=False, verbose=False, project=f'{R}/runs/val', name=tag, exist_ok=True)
    ci = list(res.box.ap_class_index); j = ci.index(80) if 80 in ci else None
    summary.update({'AP50': round(float(res.box.ap50[j]), 4) if j is not None else None, 'AP': round(float(res.box.ap[j]), 4) if j is not None else None, 'P': round(float(res.box.p[j]), 4) if j is not None else None, 'R': round(float(res.box.r[j]), 4) if j is not None else None})
    print(json.dumps({k: summary[k] for k in ('tag', 'k', 'K', 'AP50', 'AP', 'P', 'R')}))
json.dump(summary, open(f'{R}/runs/{tag}.json', 'w'), indent=1)
