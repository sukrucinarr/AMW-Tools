"""Forgetting graphic: forgetting chart on top; below, two COCO val scenes through stock / hand-written / fine-tuned."""
import os, cv2
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
from ultralytics import YOLO
R = os.environ.get('WSP_ROOT', os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); cands = open(f'{R}/notes/final_cands/coco_forget.txt').read().split('\n')
scenes = [cands[3], cands[6]]
cols = [('stock YOLOv8n', 'yolov8n.pt'), ('hand-written (+helicopter, 10 photos)', 'runs/helicopter_diff_k10_s0_bgc50_cal.pt'), ('fine-tuned (+helicopter, same 10 photos)', 'runs/ft/helicopter_ft_k10_s0_e60_f0/weights/last.pt')]
models = [(t, YOLO(f'{R}/{p}')) for t, p in cols]
def fit(im, W=900, H=600):
    h, w = im.shape[:2]; s = max(W / w, H / h); im = cv2.resize(im, (int(w * s + 0.5), int(h * s + 0.5))); h, w = im.shape[:2]
    y0, x0 = (h - H) // 2, (w - W) // 2; return im[y0:y0 + H, x0:x0 + W]
chart = plt.imread(f'{R}/notes/forgetting_chart.png')
fig = plt.figure(figsize=(15.6, 12.4), dpi=160)
gs = fig.add_gridspec(3, 3, height_ratios=[1.0, 0.72, 0.72], hspace=0.07, wspace=0.03, left=0.01, right=0.99, top=0.93, bottom=0.035)
ax = fig.add_subplot(gs[0, :]); ax.imshow(chart); ax.axis('off')
for i, p in enumerate(scenes):
    for j, (title, m) in enumerate(models):
        r = m.predict(p, imgsz=640, conf=0.25, iou=0.5, verbose=False, device='cpu')
        ax = fig.add_subplot(gs[1 + i, j]); ax.imshow(fit(r[0].plot(line_width=3, font_size=12)[..., ::-1])); ax.axis('off')
        ax.set_title(f'{title}  ({len(r[0].boxes)} detections)', fontsize=11.5, pad=3)
fig.suptitle('The edit adds a class without touching anything else\nTop: COCO accuracy on the original 80 classes after adding the new class.  Bottom: the same COCO scenes through each model (default confidence threshold 0.25).', fontsize=13, y=0.99)
fig.text(0.5, 0.01, 'Hand-written: 243 numbers appended, every other weight identical, so the original classes stay at 0.368 at every photo count.  Fine-tuning on 10 photos drops them to 0.22 to 0.27, on 30 photos to 0.06 to 0.15.', ha='center', fontsize=10.5, color='#444')
fig.savefig(f'{R}/notes/final_graphic_forgetting.png'); print('saved')
