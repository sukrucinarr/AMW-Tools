"""DUT Anti-UAV (VOC xml) -> YOLO layout with the drone as class id NEW_ID (appended to COCO's 80)."""
import os, sys, glob, xml.etree.ElementTree as ET, statistics, json
NEW_ID = 80
root = os.path.join(os.environ.get('WSP_ROOT', os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), 'data/dut'); out = os.path.join(os.environ.get('WSP_ROOT', os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), 'data/dut_yolo')
stats = {}
for split in ('train', 'val', 'test'):
    os.makedirs(f'{out}/images/{split}', exist_ok=True); os.makedirs(f'{out}/labels/{split}', exist_ok=True)
    ws, hs, n_obj, n_img = [], [], 0, 0
    for xf in sorted(glob.glob(f'{root}/{split}/xml/*.xml')):
        t = ET.parse(xf).getroot(); W = int(t.find('size/width').text); H = int(t.find('size/height').text)
        stem = os.path.splitext(os.path.basename(xf))[0]
        img = f'{root}/{split}/img/{stem}.jpg'
        if not os.path.exists(img): continue
        lines = []
        for o in t.findall('object'):
            b = o.find('bndbox'); x1, y1, x2, y2 = (float(b.find(k).text) for k in ('xmin', 'ymin', 'xmax', 'ymax'))
            lines.append(f'{NEW_ID} {(x1+x2)/2/W:.6f} {(y1+y2)/2/H:.6f} {(x2-x1)/W:.6f} {(y2-y1)/H:.6f}')
            ws.append((x2-x1) * 640 / max(W, H)); hs.append((y2-y1) * 640 / max(W, H)); n_obj += 1
        dst = f'{out}/images/{split}/{stem}.jpg'
        if not os.path.lexists(dst): os.symlink(img, dst)
        open(f'{out}/labels/{split}/{stem}.txt', 'w').write('\n'.join(lines) + ('\n' if lines else ''))
        n_img += 1
    q = lambda v, p: sorted(v)[int(p * (len(v) - 1))]
    stats[split] = dict(images=n_img, objects=n_obj, w640_median=round(statistics.median(ws), 1), w640_p10=round(q(ws, .1), 1), w640_p90=round(q(ws, .9), 1), h640_median=round(statistics.median(hs), 1))
print(json.dumps(stats, indent=1))
# 81-class yaml: COCO names + drone
import yaml as _y; yaml_load = lambda p: _y.safe_load(open(p))
coco = yaml_load(os.path.join(os.path.dirname(__import__('ultralytics').__file__), 'cfg/datasets/coco.yaml'))['names']
names = {int(k): v for k, v in coco.items()}; names[NEW_ID] = 'drone'
import yaml
yaml.safe_dump({'path': out, 'train': 'images/train', 'val': 'images/val', 'test': 'images/test', 'nc': 81, 'names': names}, open(f'{out}/dut81.yaml', 'w'), sort_keys=False)
print('wrote', f'{out}/dut81.yaml')
