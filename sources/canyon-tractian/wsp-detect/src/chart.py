"""Aggregate runs/*.json into the photo-count chart: AP50 vs k, mean +- std over seeds.
Lines: hand-written (diff), hand-written (lda), conventional fine-tune on the same k photos; dashed = full-data fine-tune."""
import json, glob, os, re, collections, sys
import numpy as np
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
R = os.environ.get('WSP_ROOT', os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); KS = [1, 2, 3, 4, 5, 8, 10, 15, 30]
CAL = '--cal' in sys.argv; objects = [a for a in sys.argv[1:] if not a.startswith('--')] or ['forklift', 'tank', 'helicopter']
full = json.load(open(f'{R}/runs/full_ft.json')) if os.path.exists(f'{R}/runs/full_ft.json') else {}
reeval = json.load(open(f'{R}/runs/reeval_iou05.json')) if os.path.exists(f'{R}/runs/reeval_iou05.json') else {}
if CAL:   # scores of the recalibrated rows (tag + '_cal'), see recalib.py
    cal = json.load(open(f'{R}/runs/reeval_cal_iou05.json')); reeval = {t[:-4]: v for t, v in cal.items()}
rows = collections.defaultdict(lambda: collections.defaultdict(list))   # (obj, series) -> k -> [AP50]
for f in glob.glob(f'{R}/runs/*.json'):
    d = json.load(open(f)); tag = d.get('tag', '')
    if tag in reeval: d = dict(d, **reeval[tag])   # uniform re-score at NMS iou 0.5 when available
    m = re.match(r'(\w+?)_(lda|diff)_k(\d+)_s(\d+)_bgc50$', tag)
    if m and CAL and tag not in reeval: continue
    if m and d.get('AP50') is not None: rows[(m.group(1), 'hand-written ' + ('whitened' if m.group(2) == 'lda' else 'plain'))][int(m.group(3))].append(d['AP50']); continue
    m = re.match(r'(\w+?)_ft_k(\d+)_s(\d+)_e60_f0$', tag)
    if m and d.get('AP50') is not None: rows[(m.group(1), 'fine-tune on the same photos')][int(m.group(2))].append(d['AP50'])
table = []
fig, axes = plt.subplots(1, len(objects), figsize=(5.2 * len(objects), 4.2), sharey=True)
axes = np.atleast_1d(axes)
colors = {'hand-written plain': '#1f77b4', 'hand-written whitened': '#17becf', 'fine-tune on the same photos': '#d62728'}
for ax, obj in zip(axes, objects):
    for series, col in colors.items():
        ks = [k for k in KS if rows[(obj, series)].get(k)]
        if not ks: continue
        mu = np.array([np.mean(rows[(obj, series)][k]) for k in ks]); sd = np.array([np.std(rows[(obj, series)][k]) for k in ks])
        ax.plot(ks, mu, '-o', color=col, label=series, ms=4); ax.fill_between(ks, mu - sd, mu + sd, color=col, alpha=0.15)
        for k, m_, s_, n in zip(ks, mu, sd, [len(rows[(obj, series)][k]) for k in ks]): table.append((obj, series, k, round(m_, 3), round(s_, 3), n))
    if obj in full: ax.axhline(full[obj], color='k', ls='--', lw=1, label='fine-tune on the whole pool (47 to 295 photos)')
    ax.set_xscale('log'); ax.set_xticks(KS); ax.set_xticklabels([str(k) for k in KS]); ax.set_xlabel('reference photos'); ax.set_title(obj); ax.grid(alpha=0.3)
axes[0].set_ylabel('AP50 on held-out images'); axes[0].legend(fontsize=8, loc='lower right'); axes[0].set_ylim(0, 1)
plt.tight_layout(); os.makedirs(f'{R}/notes', exist_ok=True); SUF = '_cal' if CAL else ''; plt.savefig(f'{R}/notes/photo_count_chart{SUF}.png', dpi=160)
with open(f'{R}/notes/photo_count_table{SUF}.md', 'w') as f:
    f.write('| object | series | k | AP50 mean | std | n |\n|---|---|---|---|---|---|\n')
    for r in sorted(table): f.write('| ' + ' | '.join(str(x) for x in r) + ' |\n')
print(open(f'{R}/notes/photo_count_table{SUF}.md').read())
