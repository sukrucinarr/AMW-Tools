"""Weight-space programming, level 3: K prototype rows written into K borrowed channels of the middle conv, summed by the readout.

Per scale, the class branch is  Conv3x3(x->80) -> Conv3x3(80->80)+BN+SiLU -> Conv1x1(80->nc).
We borrow the K least-used channels c_1..c_K of the middle conv. For prototype j (a cluster of the object's cells,
found by k-means on the middle conv's INPUT features) we write a centre-only kernel along its direction d_j:
    z_j = a_j * <feature, d_j> + b_j        (BN set to identity + bias)
    h_j = SiLU(z_j)                          (~0 on background, positive on the object)
The new class row reads  logit = a * sum_j h_j + b  (a soft OR over prototypes), plus optionally half of the plain
1x1 direction. Everything is closed form from the reference forward passes; no gradient descent anywhere.
"""
from __future__ import annotations
import copy, torch, torch.nn as nn
from ultralytics import YOLO
from wsp import auroc, edited_numbers
from wsp2 import Tap, collect, SILU, _two_point


def kmeans(X, K, iters=25, seed=0):
    g = torch.Generator().manual_seed(seed); C = X[torch.randperm(len(X), generator=g)[:K]].clone()
    for _ in range(iters):
        a = torch.cdist(X, C).argmin(1)
        for j in range(K):
            if (a == j).any(): C[j] = X[a == j].mean(0)
    return C, torch.cdist(X, C).argmin(1)


def design(per_scale, K=2, bg_q=0.9995, z_pos=3.0, z_bg=-3.0, l_pos=2.0, l_bg=-2.0, combine=False, bg_cap=200000, ridge=1.0, whiten=True, seed=0):
    out = []
    for i, recs in enumerate(per_scale):
        if not any(m.any() for _, _, m, _ in recs): out.append(None); continue
        A_pos = torch.cat([fa.permute(1, 2, 0)[m] for fa, _, m, _ in recs]); A_bg = torch.cat([fa.permute(1, 2, 0)[g] for fa, _, _, g in recs])
        if len(A_bg) > bg_cap: A_bg = A_bg[torch.randperm(len(A_bg))[:bg_cap]]
        Kc = max(1, min(K, len(A_pos) // 16))
        C, assign = kmeans(A_pos, Kc, seed=seed)
        Cov = torch.cov(A_bg.T); Cov = Cov + ridge * Cov.diagonal().mean() * torch.eye(Cov.shape[0])
        protos = []
        for j in range(Kc):
            Pj = A_pos[assign == j]
            if len(Pj) < 4: continue
            mu = Pj.mean(0) - A_bg.mean(0); d = torch.linalg.solve(Cov, mu) if whiten else mu; d = d / d.norm()
            a0, b0 = _two_point(Pj @ d, A_bg @ d, z_pos, z_bg, bg_q)
            protos.append({'d': d, 'a0': a0, 'b0': b0, 'n': len(Pj), 'auroc': round(auroc(Pj @ d, A_bg @ d), 4)})
        # readout calibration on the summed rectified prototype responses
        H_pos = sum(SILU(p['a0'] * (A_pos @ p['d']) + p['b0']) for p in protos); H_bg = sum(SILU(p['a0'] * (A_bg @ p['d']) + p['b0']) for p in protos)
        a1, b1 = _two_point(H_pos, H_bg, l_pos, l_bg, bg_q)
        diag = {'K': len(protos), 'n_pos': len(A_pos), 'n_bg': len(A_bg), 'proto_n': [p['n'] for p in protos], 'proto_auroc': [p['auroc'] for p in protos],
                'auroc_sum': round(auroc(H_pos, H_bg), 4), 'a1': round(a1, 3), 'b1': round(b1, 3)}
        row = None
        if combine:
            B_pos = torch.cat([fb.permute(1, 2, 0)[m] for _, fb, m, _ in recs]); B_bg = torch.cat([fb.permute(1, 2, 0)[g] for _, fb, _, g in recs])
            if len(B_bg) > bg_cap: B_bg = B_bg[torch.randperm(len(B_bg))[:bg_cap]]
            Cb = torch.cov(B_bg.T); Cb = Cb + ridge * Cb.diagonal().mean() * torch.eye(80)
            mu = B_pos.mean(0) - B_bg.mean(0); d1 = torch.linalg.solve(Cb, mu) if whiten else mu; d1 = d1 / d1.norm()
            a2, b2 = _two_point(B_pos @ d1, B_bg @ d1, l_pos, l_bg, bg_q); row = (a2 * d1, b2)
        out.append({'protos': protos, 'a1': a1, 'b1': b1, 'row': row, 'diag': diag})
    return out


def apply(model: YOLO, designs, name, zero_leak=False):
    m = copy.deepcopy(model); net = m.model.cpu(); det = net.model[-1]; nc = det.nc; n_edit = 0; used = []
    for i, seq in enumerate(det.cv3):
        old = seq[2]; new = nn.Conv2d(old.in_channels, nc + 1, 1, bias=True)
        with torch.no_grad():
            new.weight[:nc] = old.weight; new.bias[:nc] = old.bias; new.weight[nc] = 0; new.bias[nc] = -20.0
        seq[2] = new; dz = designs[i]
        if dz is None: used.append([]); continue
        order = old.weight[:, :, 0, 0].norm(dim=0).argsort().tolist(); chans = order[:len(dz['protos'])]; used.append(chans); mid = seq[1]
        with torch.no_grad():
            w = torch.zeros(old.in_channels); b = dz['b1']
            for c, p in zip(chans, dz['protos']):
                mid.conv.weight[c] = 0; mid.conv.weight[c, :, 1, 1] = p['a0'] * p['d']
                mid.bn.running_mean[c] = 0.0; mid.bn.running_var[c] = 1.0 - mid.bn.eps; mid.bn.weight[c] = 1.0; mid.bn.bias[c] = p['b0']
                if zero_leak: new.weight[:nc, c] = 0.0
                w[c] = dz['a1']; n_edit += 80 + 4
            if dz['row'] is not None: w = 0.5 * w + 0.5 * dz['row'][0]; b = 0.5 * (b + dz['row'][1])
            new.weight[nc, :, 0, 0] = w; new.bias[nc] = b; n_edit += 81
    det.nc = nc + 1; det.no = det.nc + det.reg_max * 4
    names = dict(net.names); names[nc] = name; net.names = names; net.yaml['nc'] = det.nc; m.model = net; m.overrides['nc'] = det.nc
    return m, used, n_edit
