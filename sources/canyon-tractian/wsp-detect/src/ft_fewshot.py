"""Fair baseline: conventional fine-tuning of yolov8n on the SAME k reference photos (nc=81), evaluated on the same holdout."""
import sys, os, glob, json, random, argparse, time, yaml, shutil
from ultralytics import YOLO
ap = argparse.ArgumentParser(); ap.add_argument('--pool', required=True); ap.add_argument('--holdout', required=True); ap.add_argument('--name', required=True)
ap.add_argument('--k', type=int, default=10); ap.add_argument('--seed', type=int, default=0); ap.add_argument('--imgsz', type=int, default=640); ap.add_argument('--epochs', type=int, default=60)
ap.add_argument('--freeze', type=int, default=0); ap.add_argument('--device', default='mps'); ap.add_argument('--tag', default='')
a = ap.parse_args(); random.seed(a.seed); R = os.environ.get('WSP_ROOT', os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
def has_obj(p):
    lab = p.replace('/images/', '/labels/').rsplit('.', 1)[0] + '.txt'
    return os.path.exists(lab) and any(l.split() and int(float(l.split()[0])) == 80 for l in open(lab))
pool = sorted(glob.glob(f'{a.pool}/*.jpg')); cands = [p for p in pool if has_obj(p)]; random.shuffle(cands); refs = cands[:a.k]
tag = a.tag or f'{a.name}_ft_k{a.k}_s{a.seed}_e{a.epochs}_f{a.freeze}'; d = f'{R}/runs/ftdata/{tag}'; shutil.rmtree(d, ignore_errors=True)
os.makedirs(f'{d}/images/train', exist_ok=True); os.makedirs(f'{d}/labels/train', exist_ok=True)
for p in refs:
    os.symlink(os.path.realpath(p), f'{d}/images/train/{os.path.basename(p)}'); shutil.copy(p.replace('/images/', '/labels/').rsplit('.', 1)[0] + '.txt', f'{d}/labels/train/')
h = yaml.safe_load(open(a.holdout)); cfg = {'path': d, 'train': 'images/train', 'val': os.path.join(h['path'], h['val']), 'nc': 81, 'names': h['names']}
yaml.safe_dump(cfg, open(f'{d}/data.yaml', 'w'), sort_keys=False)
t0 = time.time()
m = YOLO(f'{R}/yolov8n.pt')
m.train(data=f'{d}/data.yaml', imgsz=a.imgsz, epochs=a.epochs, batch=min(a.k, 16), device=a.device, project=f'{R}/runs/ft', name=tag, exist_ok=True, plots=False, verbose=False, val=False, freeze=a.freeze or None, workers=2, seed=a.seed)
t_train = time.time() - t0
best = f'{R}/runs/ft/{tag}/weights/last.pt'
res = YOLO(best).val(data=a.holdout, imgsz=a.imgsz, batch=8, device=a.device, conf=0.001, plots=False, verbose=False, project=f'{R}/runs/val', name=tag, exist_ok=True)
ci = list(res.box.ap_class_index); j = ci.index(80) if 80 in ci else None
s = {'tag': tag, 'k': a.k, 'seed': a.seed, 'epochs': a.epochs, 'freeze': a.freeze, 'train_s': round(t_train), 'AP50': round(float(res.box.ap50[j]), 4) if j is not None else 0.0, 'AP': round(float(res.box.ap[j]), 4) if j is not None else 0.0, 'P': round(float(res.box.p[j]), 4) if j is not None else 0.0, 'R': round(float(res.box.r[j]), 4) if j is not None else 0.0}
print(json.dumps(s)); json.dump(s, open(f'{R}/runs/{tag}.json', 'w'), indent=1)
