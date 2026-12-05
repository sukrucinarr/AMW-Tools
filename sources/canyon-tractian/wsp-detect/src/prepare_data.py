"""Rebuild the three datasets used in the write-up from public sources, using the id lists in data/lists/.
  forklift   : keremberke/forklift-object-detection (HF mirror of a Roboflow export). pool = train split, holdout = valid + test.
  tank       : Open Images V7 boxes. pool = validation split tanks, holdout = test split tanks + 300 truck/bus/van images.
  helicopter : Open Images V7 boxes. pool = validation split, holdout = test split helicopters + 300 airplane/bird/kite images.
  coco       : COCO val2017 images + ultralytics labels (used as unlabeled background for the write, and for the non-regression check).
Labels (YOLO format, class 80 = the new object, empty file = negative image) ship with the repo under data/<obj>_yolo/labels/.
Usage: python src/prepare_data.py [forklift] [tank] [helicopter] [coco]      (default: all)"""
import os, sys, io, zipfile, urllib.request, shutil, concurrent.futures as cf
R = os.path.expanduser(os.environ.get('WSP_ROOT', os.path.dirname(os.path.dirname(os.path.abspath(__file__))))); D = f'{R}/data'
def fetch(url, dst):
    if os.path.exists(dst): return dst
    os.makedirs(os.path.dirname(dst), exist_ok=True); print('fetch', url, flush=True); urllib.request.urlretrieve(url, dst + '.part'); os.rename(dst + '.part', dst); return dst
def forklift():
    for s in ['train', 'valid', 'test']:
        z = fetch(f'https://huggingface.co/datasets/keremberke/forklift-object-detection/resolve/main/data/{s}.zip', f'{D}/forklift/{s}.zip')
        with zipfile.ZipFile(z) as zf: zf.extractall(f'{D}/forklift/{s}')
    for split in ['pool', 'holdout']:
        os.makedirs(f'{D}/forklift_yolo/images/{split}', exist_ok=True)
        for f in open(f'{D}/lists/forklift_{split}.txt').read().split():
            for s in ['train', 'valid', 'test']:
                src = f'{D}/forklift/{s}/{f}'
                if os.path.exists(src): shutil.copy(src, f'{D}/forklift_yolo/images/{split}/{f}'); break
def oi(obj):
    def one(line):
        sp, i = line.split('/'); dst = f'{D}/{obj}_yolo/images/{split}/{i}.jpg'
        if not os.path.exists(dst):
            try: fetch(f'https://s3.amazonaws.com/open-images-dataset/{sp}/{i}.jpg', dst)
            except Exception as e: print('FAILED', line, e)
    for split in ['pool', 'holdout']:
        os.makedirs(f'{D}/{obj}_yolo/images/{split}', exist_ok=True); lines = open(f'{D}/lists/{obj}_{split}.txt').read().split()
        with cf.ThreadPoolExecutor(16) as ex: list(ex.map(one, lines))
def coco():
    z = fetch('http://images.cocodataset.org/zips/val2017.zip', f'{D}/coco/val2017.zip')
    with zipfile.ZipFile(z) as zf: zf.extractall(f'{D}/coco/coco/images')
    z = fetch('https://github.com/ultralytics/assets/releases/download/v0.0.0/coco2017labels.zip', f'{D}/coco/coco2017labels.zip')
    with zipfile.ZipFile(z) as zf: zf.extractall(f'{D}/coco')
    imgs = sorted(os.listdir(f'{D}/coco/coco/images/val2017'))
    open(f'{D}/coco/coco/val_list.txt', 'w').write('\n'.join(f'./images/val2017/{f}' for f in imgs) + '\n')   # named val_list to keep ultralytics from treating it as the official COCO split
def yamls():
    import glob
    for y in glob.glob(f'{D}/*.yaml') + glob.glob(f'{D}/*_yolo/holdout.yaml'):
        t = open(y).read()
        if '__WSP_ROOT__' in t or 'path: /' in t:
            import re; open(y, 'w').write(re.sub(r'^path: .*$', lambda m: m.group(0).replace('__WSP_ROOT__', R) if '__WSP_ROOT__' in m.group(0) else m.group(0), t, flags=re.M).replace('__WSP_ROOT__', R))
if __name__ == '__main__':
    yamls()
    what = sys.argv[1:] or ['forklift', 'tank', 'helicopter', 'coco']
    for w in what: {'forklift': forklift, 'tank': lambda: oi('tank'), 'helicopter': lambda: oi('helicopter'), 'coco': coco}[w]()
    print('done')
