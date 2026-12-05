"""Detection-level recalibration of a hand-written row (no change of direction, so ranking and AP50 are preserved).
The writer calibrates on cells; a deployed detector is judged per box and per image. Re-anchor the row so that
  median over reference boxes of (max logit inside the box)  -> +2
  95th percentile over background images of (max logit anywhere) -> -1
Usage: python src/recalib.py <tag> [--n_bg 200] [--holdout data/x_yolo/holdout.yaml] [--fp_images 200]"""
import argparse, json, os, random, sys, time, cv2, torch, copy
sys.path.insert(0, os.path.dirname(__file__))
from ultralytics import YOLO
from ultralytics.data.augment import LetterBox
from wsp import letterbox_params, cells_in_box, save
R = os.environ.get('WSP_ROOT', os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); C = f'{R}/data/coco/coco'
ap = argparse.ArgumentParser(); ap.add_argument('tag'); ap.add_argument('--n_bg', type=int, default=200); ap.add_argument('--holdout', default=''); ap.add_argument('--fp_images', type=int, default=200)
ap.add_argument('--pos_logit', type=float, default=2.0); ap.add_argument('--bg_logit', type=float, default=-1.0); ap.add_argument('--bg_q', type=float, default=0.95); ap.add_argument('--device', default='cpu'); ap.add_argument('--no_before', action='store_true', help='skip re-scoring the uncalibrated model (already in runs/reeval_iou05.json)')
a = ap.parse_args()
meta = json.load(open(f'{R}/runs/{a.tag}.json')); obj = meta['name']
pool = f'{R}/data/{obj}_yolo/images/pool'
def boxes_of(img):
    lab = img.replace('/images/', '/labels/').rsplit('.', 1)[0] + '.txt'; im = cv2.imread(img); H, W = im.shape[:2]; out = []
    for l in open(lab):
        if l.strip():
            c, cx, cy, w, h = map(float, l.split())
            if int(c) == 80: out.append((cx * W - w * W / 2, cy * H - h * H / 2, cx * W + w * W / 2, cy * H + h * H / 2))
    return out
refs = [(f'{pool}/{r}', boxes_of(f'{pool}/{r}')) for r in meta['refs']]
coco = [l.strip() for l in open(f'{C}/val_list.txt') if l.strip()]; coco = [p if os.path.exists(p) else f'{C}/images/val2017/' + os.path.basename(p) for p in coco]
random.seed(123); bgs = random.sample(coco, a.n_bg)
m = YOLO(f'{R}/runs/{a.tag}.pt'); net = m.model.to(a.device).eval(); det = net.model[-1]; strides = [int(s) for s in det.stride.tolist()]
logits = [None] * 3
def mk(i):
    def h(mod, inp, out): logits[i] = out[0, 80].detach().cpu()
    return h
hs = [det.cv3[i][-1].register_forward_hook(mk(i)) for i in range(3)]
lb = LetterBox((640, 640), auto=False)
def fwd(path):
    im0 = cv2.imread(path); im = lb(image=im0)
    with torch.no_grad(): net(torch.from_numpy(im[..., ::-1].copy()).permute(2, 0, 1).float().div(255).unsqueeze(0).to(a.device))
    return im0.shape[:2]
t0 = time.time(); box_max = []; img_max = []
for p, boxes in refs:
    h, w = fwd(p); r, dw, dh = letterbox_params(w, h, 640)
    for (x1, y1, x2, y2) in boxes:
        b = (x1 * r + dw, y1 * r + dh, x2 * r + dw, y2 * r + dh); best = -1e9
        for i, s in enumerate(strides):
            L = logits[i]; msk = cells_in_box(b, s, L.shape[0], L.shape[1])
            if msk.any(): best = max(best, float(L[msk].max()))
        box_max.append(best)
for p in bgs:
    fwd(p); img_max.append(max(float(L.max()) for L in logits))
for h_ in hs: h_.remove()
box_max, img_max = torch.tensor(box_max), torch.tensor(img_max)
L_pos, L_bg = float(box_max.median()), float(torch.quantile(img_max, a.bg_q))
if L_pos - L_bg > 0.5: a_ = (a.pos_logit - a.bg_logit) / (L_pos - L_bg); b_ = a.pos_logit - a_ * L_pos; mode = 'two-point'
else: a_ = 1.0; b_ = a.bg_logit - L_bg; mode = 'shift-only (not separable at image level)'
cal = copy.deepcopy(m); cdet = cal.model.model[-1]
with torch.no_grad():
    for i in range(3):
        conv = cdet.cv3[i][-1]
        if float(conv.bias[80]) > -19: conv.weight[80] *= a_; conv.bias[80] = a_ * conv.bias[80] + b_
out_tag = f'{a.tag}_cal'; save(cal, f'{R}/runs/{out_tag}.pt')
diag = {'tag': out_tag, 'from': a.tag, 'name': obj, 'k': meta['k'], 'seed': meta['seed'], 'method': meta['method'], 'mode': mode, 'a': round(a_, 4), 'b': round(b_, 3), 'L_pos_median': round(L_pos, 2), 'L_bg_q': round(L_bg, 2),
        'ref_boxes': len(box_max), 'bg_images': a.n_bg, 'bg_img_max_median_before': round(float(img_max.median()), 2), 'bg_img_max_q95_after': round(a_ * L_bg + b_, 2), 'box_max_q25_after': round(a_ * float(box_max.quantile(0.25)) + b_, 2), 'recal_s': round(time.time() - t0, 1)}
if a.holdout:
    for tag_, path in ([] if a.no_before else [(a.tag, f'{R}/runs/{a.tag}.pt')]) + [(out_tag, f'{R}/runs/{out_tag}.pt')]:
        res = YOLO(path).val(data=a.holdout, imgsz=640, batch=8, device=a.device, conf=0.001, iou=0.5, plots=False, verbose=False, project=f'{R}/runs/val', name='recal', exist_ok=True)
        ci = list(res.box.ap_class_index); j = ci.index(80) if 80 in ci else None
        diag[f'AP50 {"before" if tag_ == a.tag else "after"}'] = round(float(res.box.ap50[j]), 4) if j is not None else 0.0
if a.fp_images:
    random.seed(7); fpset = random.sample([p for p in coco if p not in set(bgs)], a.fp_images)
    for tag_, path in [(a.tag, f'{R}/runs/{a.tag}.pt'), (out_tag, f'{R}/runs/{out_tag}.pt')]:
        mm = YOLO(path); n_img = n_det = 0
        for i in range(0, len(fpset), 32):
            for r in mm.predict(fpset[i:i + 32], imgsz=640, conf=0.5, iou=0.5, verbose=False, device=a.device):
                k = int((r.boxes.cls == 80).sum()); n_det += k; n_img += k > 0
        diag[f'coco_fp_images_{"before" if tag_ == a.tag else "after"}'] = round(n_img / len(fpset), 3); diag[f'coco_fp_per_image_{"before" if tag_ == a.tag else "after"}'] = round(n_det / len(fpset), 3)
json.dump(diag, open(f'{R}/runs/{out_tag}.json', 'w'), indent=1); print(json.dumps(diag))
