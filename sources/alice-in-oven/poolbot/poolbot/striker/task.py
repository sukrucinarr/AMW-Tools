"""Striker task: the launch monitor, launch and exit terms, the shot curriculum and probe metrics. No Isaac import."""
import torch

from ..frames import wrap
from ..stroke import kinematics as K

FLAGS = ('height', 'tilt', 'danger', 'fixture', 'support')


class LaunchMonitor:
    """Cue-ball contact per physics substep and the launch it produces.

    The launch is the ball velocity at the first whole control step without contact after the first contact. A second
    contact onset within count_onsets_steps is a double hit, more than push_substeps contact substeps a push, and a
    ball moved more than disturbed_m before the first contact is disturbed. Each event is reported once.
    """

    def __init__(self, n, device, contact_n=.1, push_substeps=8, disturbed_m=.002, count_onsets_steps=10):
        self.n, self.device = n, device
        self.contact_n, self.push_substeps, self.disturbed_m = float(contact_n), int(push_substeps), float(disturbed_m)
        self.count_onsets_steps = int(count_onsets_steps)
        z = lambda *s, **k: torch.zeros(n, *s, device=device, **k)
        self.first = torch.full((n,), -1, dtype=torch.long, device=device)
        self.onsets, self.substeps = z(dtype=torch.long), z(dtype=torch.long)
        self.touch_sub, self.touching_step = z(dtype=torch.bool), z(dtype=torch.bool)
        self.launched, self.disturbed, self.double, self.pushed = (z(dtype=torch.bool) for _ in range(4))
        self.step_peak, self.peak = z(), z()
        self.tip_rel, self.tip_v, self.axis, self.launch = (z(3) for _ in range(4))
        self.start = z(3)

    def clear(self, ids, ball_start):
        self.first[ids] = -1
        for t in (self.onsets, self.substeps):
            t[ids] = 0
        for t in (self.touch_sub, self.touching_step, self.launched, self.disturbed, self.double, self.pushed):
            t[ids] = False
        self.step_peak[ids] = 0.
        self.peak[ids] = 0.
        for t in (self.tip_rel, self.tip_v, self.axis, self.launch):
            t[ids] = float('nan')
        self.start[ids] = ball_start

    def substep(self, ball_force):
        """ball_force (n,): magnitude of the cue-on-cue-ball contact force this physics substep."""
        touching = ball_force > self.contact_n
        self.onsets.add_((touching & ~self.touch_sub).long())
        self.substeps.add_(touching.long())
        self.touch_sub.copy_(touching)
        self.step_peak.copy_(torch.maximum(self.step_peak, ball_force))

    def observe(self, age, contact_point, tip, tip_v, axis, ball, ball_v):
        """Once per control step after the physics. Returns this step's events (n,): contact, launch, double, push,
        disturbed."""
        touching = self.step_peak > self.contact_n
        self.touching_step.copy_(touching)
        new = touching & (self.first < 0)
        self.first.copy_(torch.where(new, age, self.first))
        self.tip_rel.copy_(torch.where(new[:, None], tip - contact_point, self.tip_rel))
        self.tip_v.copy_(torch.where(new[:, None], tip_v, self.tip_v))
        self.axis.copy_(torch.where(new[:, None], axis, self.axis))
        self.peak.copy_(torch.maximum(self.peak, self.step_peak))
        moved = (ball - self.start).norm(dim=-1) > self.disturbed_m
        disturbed = (self.first < 0) & moved & ~self.disturbed
        self.disturbed |= disturbed
        launch = (self.first >= 0) & ~touching & ~self.launched
        self.launch.copy_(torch.where(launch[:, None], ball_v, self.launch))
        self.launched |= launch
        early = (self.first >= 0) & (age - self.first <= self.count_onsets_steps)
        double = early & (self.onsets >= 2) & ~self.double
        self.double |= double
        push = (self.substeps > self.push_substeps) & ~self.pushed
        self.pushed |= push
        self.step_peak.zero_()
        return dict(contact=new, launch=launch, double=double, push=push, disturbed=disturbed)


def contact_geometry(tip_rel, axis, u):
    """Distance (mm) from the ball centre to the cue's centre line at first contact, and the cue axis error (deg)."""
    x = axis / axis.norm(dim=-1, keepdim=True).clamp_min(1e-9)
    to_center = K.RADIUS * u - tip_rel
    rho = torch.cross(to_center, x, dim=-1).norm(dim=-1) * 1000.
    return rho, K.angle_deg(x, u)


def launch_errors(launch_v, psi, v_cmd):
    """Azimuth error (deg) and speed error (m/s) of launch velocities (n, 3) against the shot (psi, v)."""
    az = torch.rad2deg(wrap(torch.atan2(launch_v[:, 1], launch_v[:, 0]) - psi))
    return az, launch_v[:, :2].norm(dim=-1) - v_cmd


def launch_terms(az_deg, speed_err, rho_mm, clean, w):
    """One-shot launch reward: azimuth and speed kernels for a clean launch (edge_factor of it for an edge hit),
    w['invalid'] otherwise."""
    k = lambda x, s: torch.exp(-(x / s) ** 2)
    az, sp = torch.nan_to_num(az_deg, nan=1e3), torch.nan_to_num(speed_err, nan=1e3)
    pay = sum(wt * k(az, s) for wt, s in zip(w['az_weights'], w['az_sigma_deg'])) \
        + sum(wt * k(sp, s) for wt, s in zip(w['speed_weights'], w['speed_sigma_mps']))
    face = torch.where(torch.nan_to_num(rho_mm, nan=1e3) < w['face_mm'], torch.ones_like(pay), torch.full_like(pay, w['edge_factor']))
    return torch.where(clean, face * pay, torch.full_like(pay, w['invalid']))


def kernel(err_sq, sigma):
    return torch.exp(-err_sq / sigma ** 2)


def sweep_deg(tip_v, u):
    """Sideways sweep (deg) of the tip velocity across the horizontal line direction."""
    h = torch.stack((-u[:, 1], u[:, 0], torch.zeros_like(u[:, 0])), -1)
    h = h / h.norm(dim=-1, keepdim=True).clamp_min(1e-9)
    return torch.rad2deg(torch.atan2((tip_v * h).sum(-1), (tip_v * u).sum(-1)))


class Curriculum:
    """Shot-box levels. An env plays the current level with current_fraction, else a uniform easier one; the level is
    promoted when the rolling success over `window` episodes at it reaches promote_success."""

    def __init__(self, levels, c, device, gen):
        self.levels, self.c, self.device, self.gen = levels, c, device, gen
        self.level = int(c.get('start_level', 0))
        self.window = int(c['window'])
        self.results = []
        self.history = []

    def sample(self, k):
        lv = torch.full((k,), self.level, dtype=torch.long, device=self.device)
        if self.level == 0:
            return lv
        u = torch.rand(k, generator=self.gen, device=self.device)
        easier = torch.randint(0, self.level, (k,), generator=self.gen, device=self.device)
        return torch.where(u < float(self.c['current_fraction']), lv, easier)

    def record(self, level, success, iteration):
        keep = level == self.level
        self.results.extend(success[keep].tolist())
        self.results = self.results[-self.window:]
        rate = sum(self.results) / len(self.results) if self.results else 0.
        if len(self.results) >= self.window and rate >= float(self.c['promote_success']) and self.level < len(self.levels) - 1:
            self.history.append(dict(iteration=iteration, promoted_from=self.level, success=rate))
            self.level += 1
            self.results = []
        return rate


EXIT_PARTS = ('joint', 'joint_speed', 'tip_above_rail', 'feet_slip', 'pelvis_drift', 'pelvis_speed')


def exit_parts(q_chain, q_home, qd_chain, tip_z, rail_top, slip, drift, speed, e):
    """Exit conditions at the end of the shot (EXIT_PARTS): chain back home and still, tip above the rail, feet and
    pelvis in place."""
    return ((q_chain - q_home).abs().amax(-1) <= e['joint_rad'], qd_chain.abs().amax(-1) <= e['joint_speed_rad_s'],
            tip_z >= rail_top + e['tip_above_rail_m'], slip <= e['feet_slip_m'], drift <= e['pelvis_drift_m'],
            speed <= e['pelvis_speed_mps'])


def quant(x, ps=(.1, .5, .9)):
    x = x[torch.isfinite(x)].float()
    if not len(x):
        return None
    return [float(v) for v in torch.quantile(x, torch.tensor(ps, device=x.device))]


def probe_summary(rec, mask, speeds):
    """Launch metrics over the probe episodes in `mask`, overall and per speed bin."""
    n = int(mask.sum())
    if not n:
        return dict(count=0)
    m = lambda key: rec[key][mask]
    valid, face = m('valid'), m('face')
    good = valid & face
    az, sp = m('az'), m('sp')
    strict = good & (az.abs() <= .5) & (sp.abs() <= .03) & ~m('fell')
    out = dict(count=n, valid=float(valid.float().mean()), face_given_valid=float(face[valid].float().mean()) if valid.any() else None,
               fell=float(m('fell').float().mean()), cue_contact=float(m('cue_contact').float().mean()),
               missed=float(m('missed').float().mean()), double=float(m('double').float().mean()),
               exit_ok=float(m('exit').float().mean()), strict_05deg_03=float(strict.float().mean()),
               within_1deg_05=float((good & (az.abs() <= 1.) & (sp.abs() <= .05) & ~m('fell')).float().mean()),
               az_sd_deg=float(az[good].std()) if int(good.sum()) > 1 else None,
               az_mean_deg=float(az[good].mean()) if good.any() else None,
               az_abs_q=quant(az[good].abs(), (.5, .9, .95)) if good.any() else None,
               sp_err_q=quant(sp[good], (.1, .5, .9)) if good.any() else None,
               sp_abs_q=quant(sp[good].abs(), (.5, .9)) if good.any() else None,
               rho_mm_q=quant(m('rho')[valid], (.1, .5, .9)) if valid.any() else None)
    out['by_speed'] = {}
    v = m('v')
    for lo, hi in zip(speeds[:-1], speeds[1:]):
        sel = (v >= lo) & (v < hi)
        g = good & sel
        out['by_speed']['%.1f-%.1f' % (lo, hi)] = dict(
            count=int(sel.sum()), valid=float(valid[sel].float().mean()) if sel.any() else None,
            fell=float(m('fell')[sel].float().mean()) if sel.any() else None,
            strict=float(strict[sel].float().mean()) if sel.any() else None,
            az_sd_deg=float(az[g].std()) if int(g.sum()) > 1 else None,
            sp_err_median=float(sp[g].median()) if g.any() else None)
    return out
