"""Ceiling for the same 243 numbers on a generic pool: logistic regression (LBFGS) on the frozen features. Reference only."""
import sys, os, glob, json, random, argparse, time
sys.path.insert(0, os.path.dirname(__file__)); import wsp, torch
from ultralytics import YOLO
ap = argparse.ArgumentParser(); ap.add_argument('--pool', required=True); ap.add_argument('--holdout', required=True); ap.add_argument('--name', required=True)
ap.add_argument('--n', type=int, default=10); ap.add_argument('--seed', type=int, default=0); ap.add_argument('--imgsz', type=int, default=640); ap.add_argument('--bg_coco', type=int, default=50); ap.add_argument('--tag', default='')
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
random.shuffle(cands); items = cands[:a.n]
cv = sorted(glob.glob(f'{R}/data/coco/coco/images/val2017/*.jpg')); random.Random(a.seed + 7).shuffle(cv); items_bg = [(p, []) for p in cv[:a.bg_coco]]
m = YOLO(f'{R}/yolov8n.pt'); t0 = time.time()
feat = wsp.collect(m, items, imgsz=a.imgsz, device='cpu', shrink=0.3, bg_cap=2000)
fb = wsp.collect(m, items_bg, imgsz=a.imgsz, device='cpu', bg_only=True, bg_cap=2000); feat['bg'] = [torch.cat([x, y]) for x, y in zip(feat['bg'], fb['bg'])]
rows = []
for i in range(3):
    P, B = feat['pos'][i], feat['bg'][i]
    if len(P) < 8: rows.append((torch.zeros(80), -20.0, {'n_pos': len(P)})); continue
    X = torch.cat([P, B]); y = torch.cat([torch.ones(len(P)), torch.zeros(len(B))]); w = torch.zeros(80, requires_grad=True); b = torch.zeros(1, requires_grad=True)
    pw = torch.tensor(len(B) / len(P)); opt = torch.optim.LBFGS([w, b], lr=1, max_iter=400, line_search_fn='strong_wolfe')
    def closure():
        opt.zero_grad(); loss = torch.nn.functional.binary_cross_entropy_with_logits(X @ w + b, y, pos_weight=pw) + 1e-3 * (w ** 2).sum(); loss.backward(); return loss
    opt.step(closure)
    with torch.no_grad():
        d = w.detach() / w.detach().norm(); pp, pb = P @ d, B @ d
        mp, qb = pp.median().item(), torch.quantile(pb, 0.9995).item(); bgl = -2.0
        if mp - qb < 0.25 * (mp - pb.median().item()): qb, bgl = pb.median().item(), -6.0
        a_ = (2.0 - bgl) / max(mp - qb, 1e-3); b_ = 2.0 - a_ * mp
        rows.append((a_ * d, b_, {'n_pos': len(P), 'n_bg': len(B), 'auroc': round(wsp.auroc(pp, pb), 4), 'a': round(a_, 3)}))
    print('scale', i, rows[-1][2])
m2, _ = wsp.add_class(m, rows, a.name); tag = a.tag or f'{a.name}_ceiling_n{a.n}_s{a.seed}'; out = wsp.save(m2, f'{R}/runs/{tag}.pt')
res = YOLO(out).val(data=a.holdout, imgsz=a.imgsz, batch=8, device='mps', conf=0.001, plots=False, verbose=False, project=f'{R}/runs/val', name=tag, exist_ok=True)
ci = list(res.box.ap_class_index); j = ci.index(80)
s = {'tag': tag, 'n': a.n, 'AP50': round(float(res.box.ap50[j]), 4), 'AP': round(float(res.box.ap[j]), 4), 'P': round(float(res.box.p[j]), 4), 'R': round(float(res.box.r[j]), 4), 'rows': [r[2] for r in rows]}
print(json.dumps({k: s[k] for k in ('tag', 'n', 'AP50', 'AP', 'P', 'R')})); json.dump(s, open(f'{R}/runs/{tag}.json', 'w'), indent=1)
