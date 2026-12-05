"""Evaluate a checkpoint on DUT split(s), overall and by object-size bucket (box width at 640 scale)."""
import sys, os, glob, json, argparse, yaml, time
from ultralytics import YOLO
ap = argparse.ArgumentParser(); ap.add_argument('--model', required=True); ap.add_argument('--split', default='val'); ap.add_argument('--imgsz', type=int, default=1280)
ap.add_argument('--device', default='mps'); ap.add_argument('--buckets', default='0,16,32,64,1e9'); ap.add_argument('--n', type=int, default=0)
a = ap.parse_args(); R = os.environ.get('WSP_ROOT', os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))); tag = os.path.splitext(os.path.basename(a.model))[0]
edges = [float(x) for x in a.buckets.split(',')]
imgs = sorted(glob.glob(f'{R}/data/dut_yolo/images/{a.split}/*.jpg'))
if a.n: import random; random.Random(1).shuffle(imgs); imgs = imgs[:a.n]
def w640(img):
    lab = img.replace('/images/', '/labels/').replace('.jpg', '.txt'); ws = [float(l.split()[3]) for l in open(lab) if l.strip()]
    return max(ws) * 640 if ws else -1     # width normalised by image width; DUT images are landscape so max dim = width
base = yaml.safe_load(open(f'{R}/data/dut_yolo/dut81.yaml')); base.pop('test', None)
def run(name, subset):
    lst = f'{R}/runs/eval_{tag}_{a.split}_{name}.txt'; open(lst, 'w').write('\n'.join(subset) + '\n')
    d = dict(base); d['val'] = lst; d['train'] = lst; yml = lst.replace('.txt', '.yaml'); yaml.safe_dump(d, open(yml, 'w'), sort_keys=False)
    res = YOLO(a.model).val(data=yml, imgsz=a.imgsz, batch=8, device=a.device, conf=0.001, plots=False, verbose=False, project=f'{R}/runs/val', name=f'{tag}_{name}', exist_ok=True)
    ci = list(res.box.ap_class_index); j = ci.index(80) if 80 in ci else None
    if j is None: return {'n_img': len(subset), 'AP50': None}
    return {'n_img': len(subset), 'AP50': round(float(res.box.ap50[j]), 3), 'AP': round(float(res.box.ap[j]), 3), 'P': round(float(res.box.p[j]), 3), 'R': round(float(res.box.r[j]), 3)}
out = {'model': tag, 'split': a.split, 'imgsz': a.imgsz, 'all': run('all', imgs)}
for lo, hi in zip(edges[:-1], edges[1:]):
    sub = [i for i in imgs if lo <= w640(i) < hi]
    if sub: out[f'w[{lo:g},{hi:g})'] = run(f'w{lo:g}-{hi:g}', sub)
print(json.dumps(out)); open(f'{R}/runs/eval_{tag}_{a.split}.json', 'w').write(json.dumps(out, indent=1))
