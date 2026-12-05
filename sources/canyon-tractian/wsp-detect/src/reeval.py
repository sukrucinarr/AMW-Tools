"""Re-score every sweep model (hand-written .pt and few-shot fine-tune last.pt) on its holdout with NMS iou=0.5. Writes runs/reeval_iou05.json."""
import glob, os, re, json, sys
from ultralytics import YOLO
R = os.environ.get('WSP_ROOT', os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); out_f = f'{R}/runs/reeval_iou05.json'
done = json.load(open(out_f)) if os.path.exists(out_f) else {}
jobs = []
for f in sorted(glob.glob(f'{R}/runs/*.pt')):
    tag = os.path.basename(f)[:-3]; m = re.match(r'(forklift|tank|helicopter)_(lda|diff)_k(\d+)_s(\d+)_bgc50$', tag)
    if m: jobs.append((tag, f, m.group(1)))
for f in sorted(glob.glob(f'{R}/runs/ft/*/weights/last.pt')):
    tag = f.split('/')[-3]; m = re.match(r'(forklift|tank|helicopter)_ft_k(\d+)_s(\d+)_e60_f0$', tag)
    if m: jobs.append((tag, f, m.group(1)))
for tag, f, ds in jobs:
    if tag in done: continue
    r = YOLO(f).val(data=f'{R}/data/{ds}_yolo/holdout.yaml', imgsz=640, batch=8, device='mps', conf=0.001, iou=0.5, plots=False, verbose=False, project=f'{R}/runs/val', name='reeval', exist_ok=True)
    ci = list(r.box.ap_class_index); j = ci.index(80) if 80 in ci else None
    done[tag] = {'AP50': round(float(r.box.ap50[j]), 4), 'AP': round(float(r.box.ap[j]), 4), 'P': round(float(r.box.p[j]), 4), 'R': round(float(r.box.r[j]), 4)} if j is not None else {'AP50': 0.0}
    json.dump(done, open(out_f, 'w'), indent=1); print(tag, done[tag], flush=True)
print('REEVAL_DONE', len(done))
