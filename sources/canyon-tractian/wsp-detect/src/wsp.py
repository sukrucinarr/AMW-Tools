"""Weight-space programming for YOLOv8 detection heads.

Teach the detector a new class by *writing* the final classification-conv row by hand:
no gradient descent, no training loop. The box branch is class-agnostic and untouched.

Pipeline
  1. run the frozen model on a handful of reference images (forward passes = budget)
  2. hook the input of the last 1x1 cls conv at each of the 3 scales (80-d post-SiLU features)
  3. build a direction from the features at anchor cells inside the reference boxes
  4. choose a scale and bias for that direction by looking at pos/bg logit statistics
  5. append the row as class nc (or overwrite a chosen slot) and save a normal .pt
"""
from __future__ import annotations
import copy, json, os, sys, math
import numpy as np, torch, torch.nn as nn
from ultralytics import YOLO
from ultralytics.utils.ops import xywh2xyxy

ROOT = os.environ.get('WSP_ROOT', os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# --------------------------------------------------------------------------------------- features
class FeatureTap:
    """Captures the input of det.cv3[i][-1] (the last cls conv) for each scale i."""
    def __init__(self, det):
        self.det, self.feats, self.hs = det, [None] * len(det.cv3), []
        for i, seq in enumerate(det.cv3):
            self.hs.append(seq[-1].register_forward_pre_hook(self._mk(i)))
    def _mk(self, i):
        def hook(mod, inp): self.feats[i] = inp[0].detach()
        return hook
    def remove(self):
        for h in self.hs: h.remove()


def letterbox_params(w, h, imgsz=640):
    r = min(imgsz / h, imgsz / w)
    nw, nh = round(w * r), round(h * r)
    dw, dh = (imgsz - nw) / 2, (imgsz - nh) / 2
    return r, dw, dh


def cells_in_box(box_xyxy_in, stride, H, W, shrink=0.0):
    """Grid cells (ys, xs) whose centres fall inside the box (in input-pixel coords); shrink>0 keeps the inner part."""
    x1, y1, x2, y2 = box_xyxy_in
    if shrink:
        cx, cy, bw, bh = (x1 + x2) / 2, (y1 + y2) / 2, (x2 - x1) * (1 - shrink), (y2 - y1) * (1 - shrink)
        x1, y1, x2, y2 = cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2
    ys, xs = torch.meshgrid(torch.arange(H), torch.arange(W), indexing='ij')
    cx, cy = (xs + 0.5) * stride, (ys + 0.5) * stride
    m = (cx >= x1) & (cx <= x2) & (cy >= y1) & (cy <= y2)
    return m


@torch.no_grad()
def scale_for(box, strides, imgsz):
    """Which pyramid level owns a box of this size (input-pixel units). Roughly follows the stride ranges a
    YOLO assigner ends up using: long side < 8*stride -> that level. Returns a set (a box near a boundary gets both)."""
    x1, y1, x2, y2 = box; L = max(x2 - x1, y2 - y1)
    own = set()
    for i, s in enumerate(strides):   # generous, overlapping ranges: YOLOv8's assigner is not strictly size-partitioned
        lo, hi = (0 if i == 0 else 2 * s), (1e9 if i == len(strides) - 1 else 16 * s)
        if lo <= L < hi: own.add(i)
    return own or {len(strides) - 1}


def collect(model: YOLO, items, imgsz=640, device='cpu', shrink=0.0, per_image_cap=64, bg_cap=20000, scale_aware=True, bg_only=False):
    """items: list of (image_path, [xyxy boxes in original pixels]).
    Returns per-scale dict with pos features [N,80], bg features [M,80] (bg sampled), counts."""
    net = model.model.to(device).eval()
    det = net.model[-1]; tap = FeatureTap(det)
    strides = [int(s) for s in det.stride.tolist()]
    pos = [[] for _ in strides]; bg = [[] for _ in strides]; npos = [0] * len(strides)
    from ultralytics.data.augment import LetterBox
    import cv2
    lb = LetterBox((imgsz, imgsz), auto=False)
    for path, boxes in items:
        im0 = cv2.imread(path); h, w = im0.shape[:2]
        im = lb(image=im0)
        x = torch.from_numpy(im[..., ::-1].copy()).permute(2, 0, 1).float().div(255).unsqueeze(0).to(device)
        net(x)
        r, dw, dh = letterbox_params(w, h, imgsz)
        for i, s in enumerate(strides):
            f = tap.feats[i][0]                       # [80, H, W]
            C, H, W = f.shape
            inside = torch.zeros(H, W, dtype=torch.bool)
            for (x1, y1, x2, y2) in boxes:
                b = (x1 * r + dw, y1 * r + dh, x2 * r + dw, y2 * r + dh)
                if scale_aware and i not in scale_for(b, strides, imgsz): continue   # wrong level: these cells stay background
                inside |= cells_in_box(b, s, H, W, shrink)
            fl = f.permute(1, 2, 0).reshape(-1, C).cpu()
            m = inside.reshape(-1)
            if m.any() and not bg_only:
                sel = fl[m]
                if len(sel) > per_image_cap: sel = sel[torch.randperm(len(sel))[:per_image_cap]]
                pos[i].append(sel); npos[i] += int(m.sum())
            # background: cells outside any (unshrunk) box, subsample to keep memory sane
            outside = ~inside
            for (x1, y1, x2, y2) in boxes:   # exclude a 1-cell halo around boxes owned by this level (all boxes when bg_only)
                b = (x1 * r + dw, y1 * r + dh, x2 * r + dw, y2 * r + dh)
                if scale_aware and not bg_only and i not in scale_for(b, strides, imgsz): continue
                outside &= ~cells_in_box((b[0] - s, b[1] - s, b[2] + s, b[3] + s), s, H, W)
            o = outside.reshape(-1).nonzero().squeeze(1)
            if len(o) > bg_cap: o = o[torch.randperm(len(o))[:bg_cap]]
            bg[i].append(fl[o])
    tap.remove()
    return {'pos': [torch.cat(p) if p else torch.zeros(0, 80) for p in pos],
            'bg': [torch.cat(b) if b else torch.zeros(0, 80) for b in bg], 'npos': npos, 'strides': strides}


# --------------------------------------------------------------------------------------- the edit
def auroc(pos, neg):
    import numpy as np
    x = torch.cat([pos, neg]).numpy(); y = np.r_[np.ones(len(pos)), np.zeros(len(neg))]
    o = x.argsort(); r = np.empty(len(x)); r[o] = np.arange(1, len(x) + 1)
    return float((r[y == 1].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def design_row(feat, method='diff', target_pos_logit=2.0, target_bg_q=0.9995, bg_logit=-2.0, ridge=1.0, hard_frac=0.01):
    """Return per-scale (w[80], b) for the new class.
    method='proto': direction = mean positive feature (imprinting). 'diff': mean(pos) - mean(bg).
    Scale and bias are set by hand from the 1-D projections: median positive projection -> target_pos_logit,
    and the target_bg_q quantile of background projections -> bg_logit. No gradients anywhere."""
    rows = []
    for i in range(len(feat['pos'])):
        P, B = feat['pos'][i], feat['bg'][i]
        if len(P) == 0:   # no reference cells at this scale: write a row that is always off
            rows.append((torch.zeros(80), -20.0, {'n_pos': 0})); continue
        mu = P.mean(0) - (B.mean(0) if method in ('diff', 'diff2', 'lda', 'lda2', 'mix') else 0)
        if method == 'mix':   # average of the plain and the whitened direction (unit vectors)
            C = torch.cov(B.T); C = C + ridge * C.diagonal().mean() * torch.eye(B.shape[1]); dl = torch.linalg.solve(C, mu)
            d = mu / mu.norm() + dl / dl.norm()
        elif method.startswith('lda'):   # whiten by the background covariance (closed form, no gradients)
            C = torch.cov(B.T); C = C + ridge * C.diagonal().mean() * torch.eye(B.shape[1])
            d = torch.linalg.solve(C, mu)
        else:
            d = mu
        d = d / d.norm()
        if method.endswith('2'):   # second look: which background cells does this direction confuse with the object? move away from them
            pb0 = B @ d; k = max(int(hard_frac * len(B)), 32)
            hard = B[pb0.topk(k).indices]
            mu2 = P.mean(0) - 0.5 * (B.mean(0) + hard.mean(0))
            if method.startswith('lda'):
                C = torch.cov(torch.cat([B, hard]).T); C = C + ridge * C.diagonal().mean() * torch.eye(B.shape[1]); d = torch.linalg.solve(C, mu2)
            else:
                d = mu2
            d = d / d.norm()
        pp, pb = P @ d, B @ d
        mp, qb = pp.median().item(), torch.quantile(pb, target_bg_q).item()
        # two-point rule on the 1-D projection: positive median -> target_pos_logit, background quantile -> bg_logit
        # (quantile defaults to the bg median; the extreme tail is not estimable from a few images)
        if mp - qb < 0.25 * (mp - pb.median().item()):   # the chosen bg quantile is not separable from the positives: fall back to the bg median anchor
            qb, bg_logit_used = pb.median().item(), -6.0
        else:
            bg_logit_used = bg_logit
        a = (target_pos_logit - bg_logit_used) / max(mp - qb, 1e-3); b = target_pos_logit - a * mp
        rows.append((a * d, b, {'n_pos': len(P), 'n_bg': len(B), 'auroc': round(auroc(pp, pb), 4), 'sep': round((pp.mean() - pb.mean()).item() / (pb.std().item() + 1e-6), 2),
                                'pos_median_proj': round(mp, 3), 'bg_q_proj': round(qb, 3), 'bg_q999_logit': round(float(a * torch.quantile(pb, 0.999) + b), 2), 'bg_q999_logit': round(float(a * torch.quantile(pb, 0.999) + b), 2), 'a': round(a, 3), 'b': round(b, 3),
                                'row_norm': round(float(a), 3)}))
    return rows


def add_class(model: YOLO, rows, name, slot=None):
    """Append (slot=None) or overwrite (slot=int) a class in the Detect head. Returns the edited YOLO wrapper."""
    m = copy.deepcopy(model)
    net = m.model; det = net.model[-1]
    nc_old = det.nc
    if slot is None:
        for i, seq in enumerate(det.cv3):
            old: nn.Conv2d = seq[-1]
            new = nn.Conv2d(old.in_channels, old.out_channels + 1, 1, bias=True)
            with torch.no_grad():
                new.weight[:nc_old] = old.weight; new.bias[:nc_old] = old.bias
                new.weight[nc_old, :, 0, 0] = rows[i][0]; new.bias[nc_old] = rows[i][1]
            seq[-1] = new
        det.nc = nc_old + 1; det.no = det.nc + det.reg_max * 4
        names = dict(net.names); names[nc_old] = name
        slot = nc_old
    else:
        for i, seq in enumerate(det.cv3):
            with torch.no_grad():
                seq[-1].weight[slot, :, 0, 0] = rows[i][0]; seq[-1].bias[slot] = rows[i][1]
        names = dict(net.names); names[slot] = name
    net.names = names; net.yaml['nc'] = det.nc
    m.model = net
    m.overrides['nc'] = det.nc
    return m, slot


def save(m: YOLO, path):
    """Save in the standard ultralytics checkpoint form so YOLO(path) just works."""
    net = copy.deepcopy(m.model).float().cpu()
    ck = {'model': net, 'epoch': -1, 'train_args': {}, 'names': net.names}
    torch.save(ck, path)
    return path


def edited_numbers(rows):
    return sum(r[0].numel() + 1 for r in rows)
