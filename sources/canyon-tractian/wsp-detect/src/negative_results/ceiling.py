"""Ceiling for the same 243 numbers: fit the new-class row per scale by logistic regression on the same frozen features.
This IS gradient-based (LBFGS on a linear classifier) and is reported only as the reference the hand-written row is compared to."""
import sys, os, glob, json, random, argparse, time, xml.etree.ElementTree as ET
sys.path.insert(0, os.path.dirname(__file__)); import wsp, torch
from ultralytics import YOLO
ap = argparse.ArgumentParser(); ap.add_argument('--n', type=int, default=500); ap.add_argument('--seed', type=int, default=0); ap.add_argument('--imgsz', type=int, default=1280); ap.add_argument('--tag', default='')
ap.add_argument('--wmin', type=float, default=0); ap.add_argument('--wmax', type=float, default=1e9); ap.add_argument('--n_eval', type=int, default=2600)
a = ap.parse_args(); random.seed(a.seed); R = os.environ.get('WSP_ROOT', os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
cands = []
for xf in sorted(glob.glob(f'{R}/data/dut/train/xml/*.xml')):
    t = ET.parse(xf).getroot(); objs = t.findall('object'); W = int(t.find('size/width').text); H = int(t.find('size/height').text)
    bb = [tuple(float(o.find('bndbox').find(k).text) for k in ('xmin', 'ymin', 'xmax', 'ymax')) for o in objs]
    if len(bb) == 1 and not (a.wmin <= (bb[0][2]-bb[0][0]) * 640 / max(W, H) <= a.wmax): continue
    cands.append((xf.replace('/xml/', '/img/').replace('.xml', '.jpg'), bb))
random.shuffle(cands); items = cands[:a.n]
m = YOLO(f'{R}/yolov8n.pt'); t0 = time.time()
feat = wsp.collect(m, items, imgsz=a.imgsz, device='cpu', shrink=0.3, per_image_cap=64, bg_cap=4000)
rows = []
for i in range(3):
    P, B = feat['pos'][i], feat['bg'][i]
    if len(P) == 0: rows.append((torch.zeros(80), -20.0, {'n_pos': 0})); continue
    X = torch.cat([P, B]); y = torch.cat([torch.ones(len(P)), torch.zeros(len(B))])
    w = torch.zeros(80, requires_grad=True); b = torch.zeros(1, requires_grad=True)
    pw = torch.tensor(len(B) / len(P))   # balance the classes
    opt = torch.optim.LBFGS([w, b], lr=1, max_iter=300, line_search_fn='strong_wolfe')
    def closure():
        opt.zero_grad(); z = X @ w + b
        loss = torch.nn.functional.binary_cross_entropy_with_logits(z, y, pos_weight=pw) + 1e-3 * (w ** 2).sum(); loss.backward(); return loss
    opt.step(closure)
    with torch.no_grad():
        z = X @ w + b; acc_p = (z[:len(P)] > 0).float().mean().item(); fpr = (z[len(P):] > 0).float().mean().item()
        rows.append((w.detach().clone(), float(b) - 2.0, {'n_pos': len(P), 'n_bg': len(B), 'tpr@0': round(acc_p, 3), 'fpr@0': round(fpr, 4), 'auroc': round(wsp.auroc(z[:len(P)], z[len(P):]), 4), 'wnorm': round(float(w.norm()), 3)}))
    print('scale', i, rows[-1][2])
m2, slot = wsp.add_class(m, rows, 'drone'); tag = a.tag or f'ceiling_n{a.n}_s{a.seed}'; out = wsp.save(m2, f'{R}/runs/{tag}.pt')
print(f'saved {out} images {len(items)} fit+collect {time.time()-t0:.0f}s')
os.system(f'{R}/.venv/bin/python {R}/src/eval_drone.py --model {out} --n {a.n_eval} 2>&1 | grep "^{{"')
