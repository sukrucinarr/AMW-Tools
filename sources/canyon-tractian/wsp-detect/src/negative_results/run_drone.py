"""Write the drone class into yolov8n from k reference images and evaluate on DUT val/test."""
import sys, os, glob, json, random, argparse, time, xml.etree.ElementTree as ET
sys.path.insert(0, os.path.dirname(__file__)); import wsp, torch, yaml
from ultralytics import YOLO
ap = argparse.ArgumentParser()
ap.add_argument('--k', type=int, default=10); ap.add_argument('--method', default='diff'); ap.add_argument('--imgsz', type=int, default=1280)
ap.add_argument('--wmin', type=float, default=8); ap.add_argument('--wmax', type=float, default=200)   # box width band at 640-scale, for the write set
ap.add_argument('--shrink', type=float, default=0.3); ap.add_argument('--seed', type=int, default=0)
ap.add_argument('--split', default='val'); ap.add_argument('--n_eval', type=int, default=300); ap.add_argument('--tag', default='')
ap.add_argument('--bg_q', type=float, default=0.9995); ap.add_argument('--bg_logit', type=float, default=-2.0); ap.add_argument('--pos_logit', type=float, default=2.0)
ap.add_argument('--device', default='cpu')
a = ap.parse_args(); random.seed(a.seed)
R = os.environ.get('WSP_ROOT', os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
# ---- write set: k single-drone TRAIN images whose box width (at 640 scale) sits in the band
cands = []
for xf in sorted(glob.glob(f'{R}/data/dut/train/xml/*.xml')):
    t = ET.parse(xf).getroot(); objs = t.findall('object'); W = int(t.find('size/width').text); H = int(t.find('size/height').text)
    if len(objs) != 1: continue
    b = objs[0].find('bndbox'); x1, y1, x2, y2 = (float(b.find(k).text) for k in ('xmin', 'ymin', 'xmax', 'ymax'))
    w640 = (x2 - x1) * 640 / max(W, H)
    if a.wmin <= w640 <= a.wmax: cands.append((xf.replace('/xml/', '/img/').replace('.xml', '.jpg'), [(x1, y1, x2, y2)]))
random.shuffle(cands); items = cands[:a.k]
print(f'write set: {len(items)} of {len(cands)} candidates in band [{a.wmin},{a.wmax}]px@640')
m = YOLO(f'{R}/yolov8n.pt')
t0 = time.time(); feat = wsp.collect(m, items, imgsz=a.imgsz, device=a.device, shrink=a.shrink); t_collect = time.time() - t0
rows = wsp.design_row(feat, method=a.method, target_bg_q=a.bg_q, bg_logit=a.bg_logit, target_pos_logit=a.pos_logit)
for i, r in enumerate(rows): print('scale', i, r[2])
m2, slot = wsp.add_class(m, rows, 'drone')
tag = a.tag or f'drone_{a.method}_k{a.k}_s{a.seed}'
out = wsp.save(m2, f'{R}/runs/{tag}.pt'); print('saved', out, 'numbers edited', wsp.edited_numbers(rows), 'forward passes', len(items), f'collect {t_collect:.1f}s')
# ---- eval subset yaml
imgs = sorted(glob.glob(f'{R}/data/dut_yolo/images/{a.split}/*.jpg')); random.Random(1).shuffle(imgs); imgs = imgs[:a.n_eval]
lst = f'{R}/runs/{tag}_{a.split}{a.n_eval}.txt'; open(lst, 'w').write('\n'.join(imgs) + '\n')
d = yaml.safe_load(open(f'{R}/data/dut_yolo/dut81.yaml')); d['val'] = lst; d['train'] = lst; d.pop('test', None)
yml = f'{R}/runs/{tag}_{a.split}{a.n_eval}.yaml'; yaml.safe_dump(d, open(yml, 'w'), sort_keys=False)
t0 = time.time()
res = YOLO(out).val(data=yml, imgsz=a.imgsz, batch=8, device=a.device, conf=0.001, plots=False, verbose=False, project=f'{R}/runs/val', name=tag, exist_ok=True)
t_eval = time.time() - t0
# per-class: index of drone in results
ci = list(res.box.ap_class_index); j = ci.index(80) if 80 in ci else None
summary = {'tag': tag, 'k': a.k, 'method': a.method, 'imgsz': a.imgsz, 'split': a.split, 'n_eval': len(imgs),
           'drone_AP50': round(float(res.box.ap50[j]), 4) if j is not None else None, 'drone_AP': round(float(res.box.ap[j]), 4) if j is not None else None,
           'drone_P': round(float(res.box.p[j]), 4) if j is not None else None, 'drone_R': round(float(res.box.r[j]), 4) if j is not None else None,
           'classes_with_preds': len(ci), 'eval_s': round(t_eval, 1), 'rows': [r[2] for r in rows]}
print(json.dumps(summary)); open(f'{R}/runs/{tag}.json', 'w').write(json.dumps(summary, indent=1))
