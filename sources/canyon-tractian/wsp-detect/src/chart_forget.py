"""COCO non-regression chart: mAP50-95 over the original 80 classes vs number of reference photos,
hand-written row vs fine-tune on the same photos; dashed = stock yolov8n. Reads runs/coco_forget.json."""
import json, os, re, sys
import numpy as np
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
R = os.environ.get('WSP_ROOT', os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); KS = [1, 2, 3, 4, 5, 8, 10, 15, 30]
d = json.load(open(f'{R}/runs/coco_forget.json')); stock = d['yolov8n.pt']['mAP50-95_80cls']
objects = ['forklift', 'tank', 'helicopter']; series = {}
for m, v in d.items():
    a = re.match(r'runs/(\w+?)_(lda|diff)_k(\d+)_s0_bgc50_cal\.pt$', m)
    if a: series.setdefault((a.group(1), 'hand-written'), {})[int(a.group(3))] = v['mAP50-95_80cls']
    a = re.match(r'runs/ft/(\w+?)_ft_k(\d+)_s0_e60_f0/weights/last\.pt$', m)
    if a: series.setdefault((a.group(1), 'fine-tune on the same photos'), {})[int(a.group(2))] = v['mAP50-95_80cls']
colors = {'hand-written': '#1f77b4', 'fine-tune on the same photos': '#d62728'}
fig, axes = plt.subplots(1, 3, figsize=(15.6, 4.2), sharey=True); rows = []
for ax, obj in zip(axes, objects):
    ax.axhline(stock, color='k', ls='--', lw=1, label=f'stock yolov8n ({stock:.3f})')
    for s, col in colors.items():
        pts = series.get((obj, s), {}); ks = [k for k in KS if k in pts]
        if not ks: continue
        ax.plot(ks, [pts[k] for k in ks], '-o', color=col, label=s, ms=4)
        for k in ks: rows.append((obj, s, k, pts[k]))
    ax.set_xscale('log'); ax.set_xticks(KS); ax.set_xticklabels([str(k) for k in KS]); ax.set_xlabel('reference photos for the new class'); ax.set_title(f'new class: {obj}'); ax.grid(alpha=0.3)
axes[0].set_ylabel('COCO mAP50-95, original 80 classes'); axes[0].set_ylim(0, 0.42); axes[0].legend(fontsize=8, loc='lower left')
plt.tight_layout(); plt.savefig(f'{R}/notes/forgetting_chart.png', dpi=160)
with open(f'{R}/notes/forgetting_table.md', 'w') as f:
    f.write(f'stock yolov8n: {stock}\n\n| object | series | k | COCO mAP50-95 (80 cls) |\n|---|---|---|---|\n')
    for r in sorted(rows): f.write('| ' + ' | '.join(str(x) for x in r) + ' |\n')
print(open(f'{R}/notes/forgetting_table.md').read())
