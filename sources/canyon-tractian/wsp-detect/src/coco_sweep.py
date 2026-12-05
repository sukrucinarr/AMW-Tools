"""COCO non-regression sweep: mAP50-95 over the original 80 classes for hand-written and fine-tuned models at every k.
Appends to runs/coco_forget.json (skips entries already present)."""
import json, os, sys, time; from ultralytics import YOLO
R = os.environ.get('WSP_ROOT', os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); OUT = f'{R}/runs/coco_forget.json'
out = json.load(open(OUT)) if os.path.exists(OUT) else {}
KS = [1, 2, 3, 4, 5, 8, 10, 15, 30]; method = {'forklift': 'diff', 'tank': 'lda', 'helicopter': 'diff'}
jobs = [('yolov8n.pt', 'data/coco80.yaml')]
for k in KS:   # fine-tunes first; the recalibrated hand-written models (_cal) are produced meanwhile by queue_recal.sh
    for obj in ['forklift', 'tank', 'helicopter']: jobs.append((f'runs/ft/{obj}_ft_k{k}_s0_e60_f0/weights/last.pt', 'data/coco81.yaml'))
for k in KS:
    for obj in ['forklift', 'tank', 'helicopter']: jobs.append((f'runs/{obj}_{method[obj]}_k{k}_s0_bgc50_cal.pt', 'data/coco81.yaml'))
import time as _t
for model, yml in jobs:
    if model in out: continue
    while not os.path.exists(f'{R}/{model}'): _t.sleep(20)   # wait for queue_recal.sh to produce it
    t0 = time.time(); r = YOLO(f'{R}/{model}').val(data=f'{R}/{yml}', imgsz=640, batch=16, device='mps', plots=False, verbose=False, project=f'{R}/runs/coco', name='sweep', exist_ok=True)
    ci = list(r.box.ap_class_index); keep = [i for i, c in enumerate(ci) if c < 80]
    out[model] = {'mAP50-95_80cls': round(float(r.box.ap[keep].mean()), 4), 'mAP50_80cls': round(float(r.box.ap50[keep].mean()), 4), 'per_class_ap': [round(float(a), 4) for a in r.box.ap[keep]], 'class_index': [int(ci[i]) for i in keep], 's': round(time.time() - t0)}
    print(model, out[model]['mAP50-95_80cls'], out[model]['s'], flush=True)
    json.dump(out, open(OUT, 'w'), indent=1)
print('DONE', flush=True)
