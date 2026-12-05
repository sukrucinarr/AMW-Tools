"""Weight-space programming, level 2: carve a dedicated path for the new class one layer before the readout.

At each scale the class branch is  Conv3x3(x->80) -> Conv3x3(80->80) -> Conv1x1(80->nc).
We hijack one little-used channel c* of the middle conv and hand-write its 3x3 kernel as a
centre-minus-surround filter along the "new object" direction d0 (measured in the middle conv's input space):
    z = a0 * ( p(centre) - mean p(8 neighbours) ) + b0,   p = <feature, d0>
    channel output = SiLU(z)
The final 1x1 row for the new class then reads that channel (plus, optionally, the plain 1x1 direction).
The 80 original classes have their weight on c* zeroed so the hijacked channel cannot leak into them.
Everything is closed-form from a handful of forward passes: no gradients, no training loop.
"""
from __future__ import annotations
import copy, os, math
import numpy as np, torch, torch.nn as nn, torch.nn.functional as F
from ultralytics import YOLO
from wsp import letterbox_params, cells_in_box, scale_for, auroc, save, edited_numbers

SILU = lambda x: x * torch.sigmoid(x)


class Tap:
    def __init__(self, det):
        self.a, self.b, self.hs = [None] * 3, [None] * 3, []
        for i, seq in enumerate(det.cv3):
            self.hs.append(seq[1].register_forward_pre_hook(self._mk(self.a, i)))   # input of middle conv
            self.hs.append(seq[2].register_forward_pre_hook(self._mk(self.b, i)))   # input of final 1x1
    @staticmethod
    def _mk(store, i):
        def hook(mod, inp): store[i] = inp[0].detach().cpu()
        return hook
    def remove(self):
        for h in self.hs: h.remove()


@torch.no_grad()
def collect(model: YOLO, items, imgsz=1280, shrink=0.3):
    """Per scale: list of (feat_a [80,H,W], feat_b [80,H,W], pos_mask [H,W], bg_mask [H,W]) per image."""
    import cv2
    from ultralytics.data.augment import LetterBox
    net = model.model.cpu().eval(); det = net.model[-1]; tap = Tap(det)
    strides = [int(s) for s in det.stride.tolist()]; lb = LetterBox((imgsz, imgsz), auto=False)
    per_scale = [[] for _ in strides]
    for path, boxes in items:
        im0 = cv2.imread(path); h, w = im0.shape[:2]; im = lb(image=im0)
        net(torch.from_numpy(im[..., ::-1].copy()).permute(2, 0, 1).float().div(255).unsqueeze(0))
        r, dw, dh = letterbox_params(w, h, imgsz)
        for i, s in enumerate(strides):
            fa, fb = tap.a[i][0], tap.b[i][0]; H, W = fa.shape[1:]
            pos = torch.zeros(H, W, dtype=torch.bool); halo = torch.zeros(H, W, dtype=torch.bool)
            for (x1, y1, x2, y2) in boxes:
                b = (x1 * r + dw, y1 * r + dh, x2 * r + dw, y2 * r + dh)
                if i not in scale_for(b, strides, imgsz): continue
                pos |= cells_in_box(b, s, H, W, shrink)
                halo |= cells_in_box((b[0] - 2 * s, b[1] - 2 * s, b[2] + 2 * s, b[3] + 2 * s), s, H, W)
            per_scale[i].append((fa, fb, pos, ~halo))
    tap.remove()
    return per_scale, strides


def _cs(pmap):
    """centre minus mean of 8 neighbours, same shape (edge-replicated)."""
    x = pmap[None, None]; k = torch.full((1, 1, 3, 3), -1 / 8); k[0, 0, 1, 1] = 1.0
    return F.conv2d(F.pad(x, (1, 1, 1, 1), mode='replicate'), k)[0, 0]


def _two_point(pos_vals, bg_vals, pos_target, bg_target, bg_q):
    mp, qb = pos_vals.median().item(), torch.quantile(bg_vals, bg_q).item()
    if mp - qb < 0.25 * (mp - bg_vals.median().item()): qb, bg_target = bg_vals.median().item(), min(bg_target, -6.0)
    a = (pos_target - bg_target) / max(mp - qb, 1e-3); return a, pos_target - a * mp


def design(per_scale, bg_q=0.9995, z_pos=3.0, z_bg=-3.0, l_pos=2.0, l_bg=-2.0, combine=True, bg_cap=200000):
    """Returns per scale: dict(d0, a0, b0, a1, b1, row1x1 (or None), diagnostics)."""
    out = []
    for i, recs in enumerate(per_scale):
        if not any(m.any() for _, _, m, _ in recs):
            out.append(None); continue
        A_pos = torch.cat([fa.permute(1, 2, 0)[m] for fa, _, m, _ in recs]); A_bg = torch.cat([fa.permute(1, 2, 0)[g] for fa, _, _, g in recs])
        if len(A_bg) > bg_cap: A_bg = A_bg[torch.randperm(len(A_bg))[:bg_cap]]
        d0 = A_pos.mean(0) - A_bg.mean(0); d0 = d0 / d0.norm()
        # centre-surround response maps on the projection
        zc_pos, zc_bg = [], []
        for fa, _, m, g in recs:
            p = torch.einsum('chw,c->hw', fa, d0); cs = _cs(p)
            zc_pos.append(cs[m]); zc_bg.append(cs[g])
        zc_pos, zc_bg = torch.cat(zc_pos), torch.cat(zc_bg)
        a0, b0 = _two_point(zc_pos, zc_bg, z_pos, z_bg, bg_q)
        s_pos, s_bg = SILU(a0 * zc_pos + b0), SILU(a0 * zc_bg + b0)
        a1, b1 = _two_point(s_pos, s_bg, l_pos, l_bg, bg_q)
        diag = {'n_pos': len(zc_pos), 'n_bg': len(zc_bg), 'auroc_1x1': round(auroc(A_pos @ d0, A_bg @ d0), 4), 'auroc_cs': round(auroc(zc_pos, zc_bg), 4),
                'a0': round(a0, 3), 'b0': round(b0, 3), 'a1': round(a1, 3), 'b1': round(b1, 3),
                'bg_q999_logit': round(float(a1 * torch.quantile(s_bg, 0.999) + b1), 2)}
        row = None
        if combine:   # also keep the plain 1x1 direction in the final-conv input space, half weight each
            B_pos = torch.cat([fb.permute(1, 2, 0)[m] for _, fb, m, _ in recs]); B_bg = torch.cat([fb.permute(1, 2, 0)[g] for _, fb, _, g in recs])
            if len(B_bg) > bg_cap: B_bg = B_bg[torch.randperm(len(B_bg))[:bg_cap]]
            d1 = B_pos.mean(0) - B_bg.mean(0); d1 = d1 / d1.norm()
            a2, b2 = _two_point(B_pos @ d1, B_bg @ d1, l_pos, l_bg, bg_q)
            row = (a2 * d1, b2); diag['auroc_1x1_final'] = round(auroc(B_pos @ d1, B_bg @ d1), 4)
        out.append({'d0': d0, 'a0': a0, 'b0': b0, 'a1': a1, 'b1': b1, 'row': row, 'diag': diag})
    return out


def apply(model: YOLO, designs, name='drone', channel=None, zero_leak=True):
    """Write the path into a copy of the model. channel: per-scale list of hijacked channel ids (default: least used)."""
    m = copy.deepcopy(model); net = m.model.cpu(); det = net.model[-1]; nc = det.nc; n_edit = 0; chosen = []
    for i, seq in enumerate(det.cv3):
        old = seq[2]; new = nn.Conv2d(old.in_channels, nc + 1, 1, bias=True)
        with torch.no_grad():
            new.weight[:nc] = old.weight; new.bias[:nc] = old.bias; new.weight[nc] = 0; new.bias[nc] = -20.0
        seq[2] = new; dz = designs[i]
        if dz is None: chosen.append(None); continue
        c = channel[i] if channel else int(old.weight[:, :, 0, 0].norm(dim=0).argmin())
        chosen.append(c); mid = seq[1]
        with torch.no_grad():
            k = torch.full((3, 3), -1 / 8); k[1, 1] = 1.0
            mid.conv.weight[c] = dz['a0'] * dz['d0'][:, None, None] * k[None]          # [80,3,3]
            mid.bn.running_mean[c] = 0.0; mid.bn.running_var[c] = 1.0 - mid.bn.eps; mid.bn.weight[c] = 1.0; mid.bn.bias[c] = dz['b0']
            n_edit += 80 * 9 + 4
            if zero_leak: new.weight[:nc, c] = 0.0
            w = torch.zeros(old.in_channels); w[c] = dz['a1']; b = dz['b1']
            if dz['row'] is not None:
                w = 0.5 * w + 0.5 * dz['row'][0]; w[c] = 0.5 * dz['a1']; b = 0.5 * (b + dz['row'][1])
            new.weight[nc, :, 0, 0] = w; new.bias[nc] = b; n_edit += 81
    det.nc = nc + 1; det.no = det.nc + det.reg_max * 4
    names = dict(net.names); names[nc] = name; net.names = names; net.yaml['nc'] = det.nc; m.model = net; m.overrides['nc'] = det.nc
    return m, chosen, n_edit
