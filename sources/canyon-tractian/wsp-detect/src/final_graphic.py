"""Headline graphic: photo-count chart on top, one held-out image per object with the hand-written model's own boxes."""
import os, cv2
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
from ultralytics import YOLO
R = os.environ.get('WSP_ROOT', os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
picks = [('forklift', 'runs/forklift_diff_k10_s0_bgc50_cal.pt', 10, '10 reference photos'), ('tank', 'runs/tank_lda_k1_s0_bgc50_cal.pt', 7, '1 reference photo'), ('helicopter', 'runs/helicopter_diff_k1_s0_bgc50_cal.pt', 11, '1 reference photo')]
def fit(im, W=900, H=600):
    h, w = im.shape[:2]; s = max(W / w, H / h); im = cv2.resize(im, (int(w * s + 0.5), int(h * s + 0.5))); h, w = im.shape[:2]
    y0, x0 = (h - H) // 2, (w - W) // 2; return im[y0:y0 + H, x0:x0 + W]
panels = []
for obj, mp, idx, cap in picks:
    p = open(f'{R}/notes/final_cands/{obj}.txt').read().split('\n')[idx]
    r = YOLO(f'{R}/{mp}').predict(p, imgsz=640, conf=0.25, iou=0.5, verbose=False, device='cpu')[0]
    panels.append((obj, cap, fit(r.plot(line_width=3, font_size=14)[..., ::-1])))
chart = plt.imread(f'{R}/notes/photo_count_chart.png')
fig = plt.figure(figsize=(15.6, 9.3), dpi=160)
gs = fig.add_gridspec(2, 3, height_ratios=[1.0, 0.95], hspace=0.04, wspace=0.03, left=0.01, right=0.99, top=0.925, bottom=0.045)
ax = fig.add_subplot(gs[0, :]); ax.imshow(chart); ax.axis('off')
for j, (obj, cap, im) in enumerate(panels):
    ax = fig.add_subplot(gs[1, j]); ax.imshow(im); ax.axis('off'); ax.set_title(f'{obj}, written from {cap}', fontsize=12, pad=4)
fig.suptitle('Teaching YOLOv8n a new object by writing 243 weights by hand, no training\nTop: AP50 on held-out images vs reference photos.  Bottom: the edited detector\'s own output on held-out images (confidence threshold 0.25).', fontsize=13, y=0.99)
fig.text(0.5, 0.01, 'Write time 0.6 s on a laptop CPU. The box branch and the original 80 COCO classes are untouched (COCO mAP 0.368 before and after).', ha='center', fontsize=10.5, color='#444')
fig.savefig(f'{R}/notes/final_graphic.png'); print('saved')
