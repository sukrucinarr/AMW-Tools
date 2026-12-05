"""Re-score every recalibrated hand-written model (*_cal.pt) on its holdout at NMS iou 0.5 -> runs/reeval_cal_iou05.json."""
import glob, json, os, re; from ultralytics import YOLO
R = os.environ.get('WSP_ROOT', os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); OUT = f'{R}/runs/reeval_cal_iou05.json'
done = json.load(open(OUT)) if os.path.exists(OUT) else {}
for f in sorted(glob.glob(f'{R}/runs/*_cal.pt')):
    tag = os.path.basename(f)[:-3]; m = re.match(r'(forklift|tank|helicopter)_(lda|diff)_k\d+_s\d+_bgc50_cal$', tag)
    if not m or tag in done: continue
    r = YOLO(f).val(data=f'{R}/data/{m.group(1)}_yolo/holdout.yaml', imgsz=640, batch=8, device='mps', conf=0.001, iou=0.5, plots=False, verbose=False, project=f'{R}/runs/val', name='reeval_cal', exist_ok=True)
    ci = list(r.box.ap_class_index); j = ci.index(80) if 80 in ci else None
    done[tag] = {'AP50': round(float(r.box.ap50[j]), 4), 'AP': round(float(r.box.ap[j]), 4), 'P': round(float(r.box.p[j]), 4), 'R': round(float(r.box.r[j]), 4)} if j is not None else {'AP50': 0.0}
    print(tag, done[tag]['AP50'], flush=True); json.dump(done, open(OUT, 'w'), indent=1)
print('REEVAL_DONE', flush=True)
