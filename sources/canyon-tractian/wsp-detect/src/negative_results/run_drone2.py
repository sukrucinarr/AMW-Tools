"""Level-2 edit (hijacked channel + centre-surround kernel) for the drone, from k reference images."""
import sys, os, glob, json, random, argparse, time, xml.etree.ElementTree as ET
sys.path.insert(0, os.path.dirname(__file__)); import wsp, wsp2, torch
from ultralytics import YOLO
ap = argparse.ArgumentParser()
ap.add_argument('--k', type=int, default=10); ap.add_argument('--imgsz', type=int, default=1280); ap.add_argument('--wmin', type=float, default=8); ap.add_argument('--wmax', type=float, default=200)
ap.add_argument('--shrink', type=float, default=0.3); ap.add_argument('--seed', type=int, default=0); ap.add_argument('--tag', default=''); ap.add_argument('--no_combine', action='store_true')
ap.add_argument('--keep_leak', action='store_true'); ap.add_argument('--eval', default='val'); ap.add_argument('--n_eval', type=int, default=2600)
a = ap.parse_args(); random.seed(a.seed); R = os.environ.get('WSP_ROOT', os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
cands = []
for xf in sorted(glob.glob(f'{R}/data/dut/train/xml/*.xml')):
    t = ET.parse(xf).getroot(); objs = t.findall('object'); W = int(t.find('size/width').text); H = int(t.find('size/height').text)
    if len(objs) != 1: continue
    b = objs[0].find('bndbox'); x1, y1, x2, y2 = (float(b.find(k).text) for k in ('xmin', 'ymin', 'xmax', 'ymax'))
    if a.wmin <= (x2 - x1) * 640 / max(W, H) <= a.wmax: cands.append((xf.replace('/xml/', '/img/').replace('.xml', '.jpg'), [(x1, y1, x2, y2)]))
random.shuffle(cands); items = cands[:a.k]
m = YOLO(f'{R}/yolov8n.pt'); t0 = time.time()
per_scale, strides = wsp2.collect(m, items, imgsz=a.imgsz, shrink=a.shrink)
designs = wsp2.design(per_scale, combine=not a.no_combine)
for i, d in enumerate(designs): print('scale', i, d['diag'] if d else None)
m2, chosen, n_edit = wsp2.apply(m, designs, zero_leak=not a.keep_leak)
tag = a.tag or f'l2_k{a.k}_s{a.seed}'; out = wsp.save(m2, f'{R}/runs/{tag}.pt')
print(f'saved {out} hijacked channels {chosen} numbers edited {n_edit} forward passes {len(items)} write time {time.time()-t0:.1f}s')
os.system(f'{R}/.venv/bin/python {R}/src/eval_drone.py --model {out} --split {a.eval} --imgsz {a.imgsz} --n {a.n_eval} 2>&1 | grep "^{{"')
