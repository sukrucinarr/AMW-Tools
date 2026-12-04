"""Walker task: episode sampling, the velocity planner, reward terms and probe metrics. No Isaac import.

Goal mode walks to a fixed station at the env origin. Route mode samples a station round the table and a route to
it; the goal the policy sees is the route's carrot.
"""
import math

import numpy as np
import torch

from .. import navigation as nav

HOLD, NEAR, FAR = 0, 1, 2
GOAL_GROUPS = ('hold', 'near', 'far')
ROUTE_GROUPS = nav.GROUPS
ROUTES = ('direct', 'straight', 'around')
# Indices into the 15 walker joints.
WAIST, HIP_ROLL, HIP_YAW = (2, 5, 8), (3, 4), (6, 7)


def sample_starts(n, generator, p, device):
    """Goal mode: start xy (n, 2), yaw (n,) and group (n,) around the station at the origin. near and far starts
    reject root x > max_root_x_m (the table side) and |y| > max_abs_y_m."""
    u = torch.rand(n, generator=generator, device=device)
    group = torch.where(u < p['p_hold'], HOLD, torch.where(u < p['p_hold'] + p['p_near'], NEAR, FAR))
    xy = torch.zeros(n, 2, device=device)
    yaw = torch.zeros(n, device=device)
    todo = torch.ones(n, dtype=torch.bool, device=device)
    for _ in range(64):
        k = int(todo.sum())
        if not k:
            break
        g = group[todo]
        lo = torch.where(g == FAR, p['far_r_m'][0], p['near_r_m'][0])
        hi = torch.where(g == FAR, p['far_r_m'][1], p['near_r_m'][1])
        r = lo + (hi - lo) * torch.rand(k, generator=generator, device=device)
        r = torch.where(g == HOLD, p['hold_radius_m'] * torch.rand(k, generator=generator, device=device).sqrt(), r)
        theta = 2 * math.pi * torch.rand(k, generator=generator, device=device)
        cand = torch.stack((r * theta.cos(), r * theta.sin()), -1)
        ok = (g == HOLD) | ((cand[:, 0] <= p['max_root_x_m']) & (cand[:, 1].abs() <= p['max_abs_y_m']))
        ids = todo.nonzero().flatten()
        xy[ids[ok]] = cand[ok]
        todo[ids[ok]] = False
    if todo.any():
        raise RuntimeError('start sampling did not converge')
    half = torch.deg2rad(torch.where(group == HOLD, torch.tensor(p['hold_yaw_deg'], device=device),
                                     torch.where(group == NEAR, torch.tensor(p['near_yaw_deg'], device=device),
                                                 torch.tensor(p['far_yaw_deg'], device=device))))
    yaw = half * (2 * torch.rand(n, generator=generator, device=device) - 1)
    return xy, yaw, group


def sample_routes(n, rng, table, p):
    """Route mode: n episodes (navigation.sample_episode) as arrays."""
    ds, k_max = float(p['ds_m']), int(p['k_max'])
    out = dict(start=np.empty((n, 3)), station=np.empty((n, 3)), group=np.empty(n, np.int64), route=np.empty(n, np.int64),
               station_kind=np.empty(n, np.int64), samples=np.empty((n, k_max, 3)), rem=np.empty((n, k_max)),
               last=np.empty(n, np.int64))
    for i in range(n):
        e = nav.sample_episode(rng, table, p)
        out['start'][i], out['station'][i] = e['start'], e['station']
        out['group'][i], out['route'][i] = ROUTE_GROUPS.index(e['group']), ROUTES.index(e['route']['kind'])
        out['station_kind'][i] = nav.CATEGORIES.index(e['station_kind'])
        out['samples'][i], out['rem'][i], out['last'][i] = nav.resample(e['route']['points'], e['station'][2], ds, k_max)
    return out


def planner(goal_b, heading_error, p):
    """Velocity command (vx, vy, wz) in the yaw frame. Far from the goal: turn toward it and walk forward. Near it:
    omnidirectional steps and turn to the final heading. A smoothstep in distance blends the two."""
    d = goal_b.norm(dim=-1)
    bearing = torch.atan2(goal_b[:, 1], goal_b[:, 0])
    facing = bearing.cos().clamp_min(0).square()
    far = torch.stack(((p['far_gain'] * d).clamp_max(p['far_vmax']) * facing, torch.zeros_like(d),
                       (p['turn_gain'] * bearing).clamp(-p['far_wmax'], p['far_wmax'])), -1)
    v = p['near_gain'] * goal_b
    v = torch.stack((v[:, 0].clamp(-p['near_vx_max'], p['near_vx_max']), v[:, 1].clamp(-p['near_vy_max'], p['near_vy_max'])), -1)
    v = v * (p['near_vmax'] / v.norm(dim=-1, keepdim=True).clamp_min(p['near_vmax']))
    near = torch.cat((v, (p['turn_gain'] * heading_error).clamp(-p['near_wmax'], p['near_wmax'])[:, None]), -1)
    lo, hi = p['blend_m']
    s = ((d - lo) / (hi - lo)).clamp(0, 1)
    s = (s * s * (3 - 2 * s))[:, None]
    return s * far + (1 - s) * near


def gait_reward(age, dt, contact, period, threshold):
    """Number of feet whose contact matches a two-phase clock."""
    phase = (age.float() * dt % period) / period
    legs = torch.stack((phase, (phase + .5) % 1.), -1)
    return ((legs < threshold) == contact).float().sum(-1)


def reward_terms(c, s, dt):
    """Weighted per-step reward terms. c: reward config; s: state tensors from the env. keepout, overspeed,
    head_ultra and cue_table_margin are added when the config has them."""
    d, eps = s['d'], s['heading_error'].abs()
    near = (d < c['heading_gate_m']).float()
    arrive = ((d < c['arrive_zone'][0]) & (eps < c['arrive_zone'][1])).float()
    t = {}
    t['pos_soft'] = c['pos_soft'][0] / (1 + (d / c['pos_soft'][1]).square())
    t['pos_tight'] = c['pos_tight'][0] * (1 - torch.tanh(d / c['pos_tight'][1]))
    t['pos_fine'] = c['pos_fine'][0] * (1 - torch.tanh(d / c['pos_fine'][1]))
    t['head_soft'] = c['head_soft'][0] / (1 + (eps / c['head_soft'][1]).square()) * near
    t['head_tight'] = c['head_tight'][0] * (1 - torch.tanh(eps / c['head_tight'][1])) * near
    t['head_fine'] = c['head_fine'][0] * (1 - torch.tanh(eps / c['head_fine'][1])) * near
    t['feet_place'] = c['feet_place'][0] * (1 - torch.tanh(s['feet_error'] / c['feet_place'][1])) * (d < c['feet_gate_m']).float()
    contact = s['feet_contact']
    t['stand_feet'] = c['stand_feet'] * contact.float().mean(-1) * arrive
    w, vs, ws = c['stand_still']
    t['stand_still'] = w * torch.exp(-(s['base_v_b'][:, :2].norm(dim=-1) / vs).square()
                                     - (s['base_w_b'][:, 2] / ws).square()) * arrive
    w, scale = c['stand_pose']
    t['stand_pose'] = w * torch.exp(-(s['q'] - s['q_nom']).abs().sum(-1) / scale) * arrive
    cmd = s['command']
    t['track_lin'] = c['track_lin'][0] * torch.exp(-(s['base_v_b'][:, :2] - cmd[:, :2]).square().sum(-1) / c['track_lin'][1])
    t['track_ang'] = c['track_ang'][0] * torch.exp(-(s['base_w_b'][:, 2] - cmd[:, 2]).square() / c['track_ang'][1])
    moving = cmd.norm(dim=-1) > c['gait_command_threshold']
    gw, period, threshold = c['gait']
    t['gait'] = gw * gait_reward(s['age'], dt, contact, period, threshold) * moving.float()
    t['alive'] = c['alive'] * (~s['terminated']).float()
    t['lin_vel_z'] = c['lin_vel_z'] * s['base_v_b'][:, 2].square()
    t['ang_vel_xy'] = c['ang_vel_xy'] * s['base_w_b'][:, :2].square().sum(-1)
    t['joint_vel'] = c['joint_vel'] * s['qd'].square().sum(-1)
    t['joint_acc'] = c['joint_acc'] * s['qdd'].square().sum(-1)
    t['action_rate'] = c['action_rate'] * (s['action'] - s['previous_action']).square().sum(-1)
    lo, hi = s['soft_limits'][:, 0], s['soft_limits'][:, 1]
    t['dof_pos_limits'] = c['dof_pos_limits'] * ((lo - s['q']).clamp_min(0) + (s['q'] - hi).clamp_min(0)).sum(-1)
    t['energy'] = c['energy'] * (s['qd'] * s['torque']).abs().sum(-1)
    dev = (s['q'] - s['q_nom']).abs()
    t['dev_waist'] = c['dev_waist'] * dev[:, list(WAIST)].sum(-1)
    t['dev_hip_roll'] = c['dev_hip_roll'] * dev[:, list(HIP_ROLL)].sum(-1)
    t['dev_hip_yaw'] = c['dev_hip_yaw'] * dev[:, list(HIP_YAW)].sum(-1)
    t['flat_orientation'] = c['flat_orientation'] * s['gravity_b'][:, :2].square().sum(-1)
    t['base_height'] = c['base_height'][0] * (s['root_z'] - c['base_height'][1]).square()
    t['feet_slide'] = c['feet_slide'] * (s['feet_v_xy'].norm(dim=-1) * contact.float()).sum(-1)
    w, std, mult, height = c['feet_clearance']
    err = (s['feet_z'] - height).square() * torch.tanh(mult * s['feet_v_xy'].norm(dim=-1))
    t['feet_clearance'] = w * torch.exp(-err.sum(-1) / std)
    t['undesired_contacts'] = c['undesired_contacts'][0] * s['undesired_count'].float()
    t = {k: v * dt for k, v in t.items()}
    t['termination'] = c['termination'] * s['terminated'].float()
    if 'keepout' in c:
        w, margin = c['keepout']
        t['keepout'] = w * ((margin - s['clearance']).clamp_min(0) / margin).square() * dt
    if 'overspeed' in c:
        w, vmax = c['overspeed']
        t['overspeed'] = w * (s['speed'] - vmax).clamp_min(0).square() * dt
    if 'head_ultra' in c:
        w, sigma = c['head_ultra']
        t['head_ultra'] = w * (1 - torch.tanh(eps / sigma)) * near * dt
    if 'cue_table_margin' in c:
        w, margin = c['cue_table_margin']
        t['cue_table_margin'] = w * ((margin - s['cue_table_d']) / margin).clamp(0, 1) * dt
    return t


class TableBoxes:
    """Distance from env-frame points to the nearest table box (0 inside one)."""

    def __init__(self, box_list, center, yaw, device):
        self.center = torch.tensor([b.pos for b in box_list], dtype=torch.float32, device=device)
        self.half = torch.tensor([b.size for b in box_list], dtype=torch.float32, device=device) / 2
        self.origin = (float(center[0]), float(center[1]))
        self.c, self.s = math.cos(yaw), math.sin(yaw)

    def distance(self, p):
        x, y = p[..., 0] - self.origin[0], p[..., 1] - self.origin[1]
        local = torch.stack((self.c * x + self.s * y, -self.s * x + self.c * y, p[..., 2]), -1)
        return ((local[..., None, :] - self.center).abs() - self.half).clamp_min(0).norm(dim=-1).amin(-1)

    def segment_distance(self, a, b, samples):
        t = torch.linspace(0., 1., int(samples), device=a.device)
        return self.distance(a[..., None, :] + t[:, None] * (b - a)[..., None, :]).amin(-1)


class ProbeRecorder:
    """First-episode outcome of every env in a deterministic probe. An env has arrived when it ends its episode
    safely with d <= 5 cm, heading <= 5 deg, speed <= .05 m/s and yaw rate <= .1 rad/s held for the last second."""

    def __init__(self, groups, episode_steps, dwell_steps, device):
        n = len(next(iter(groups.values()))[1])
        self.groups = {k: (names, v.clone()) for k, (names, v) in groups.items()}
        self.T, self.dwell = episode_steps, dwell_steps
        self.active = torch.ones(n, dtype=torch.bool, device=device)
        self.failed = torch.zeros(n, dtype=torch.bool, device=device)
        self.streak = torch.zeros(n, dtype=torch.long, device=device)
        self.final = {k: torch.full((n,), float('nan'), device=device) for k in ('d', 'heading_deg', 'speed')}

    def step(self, age, d, heading_error, speed, yaw_rate, unsafe):
        a = self.active
        arrived = (d <= .05) & (heading_error.abs() <= math.radians(5.)) & (speed <= .05) & (yaw_rate.abs() <= .10)
        self.streak = torch.where(a, (self.streak + 1) * arrived.long(), self.streak)
        self.failed |= a & unsafe
        end = a & (unsafe | (age >= self.T))
        for k, v in (('d', d), ('heading_deg', torch.rad2deg(heading_error.abs())), ('speed', speed)):
            self.final[k] = torch.where(end, v, self.final[k])
        self.active &= ~end

    @property
    def done(self):
        return not bool(self.active.any())

    @property
    def arrived(self):
        return ~self.failed & ~self.active & (self.streak >= self.dwell)

    def summary(self):
        ok = ~self.failed & ~self.active
        arrived = self.arrived
        ready = arrived & (self.final['d'] <= .02) & (self.final['heading_deg'] <= 2.)

        def stats(mask):
            m = int(mask.sum())
            if not m:
                return dict(count=0)
            fin = mask & ok
            q = lambda key, p: float(self.final[key][fin].quantile(p)) if fin.any() else None
            return dict(count=m, survival=float(ok[mask].float().mean()), arrived=float(arrived[mask].float().mean()),
                        ready_2cm_2deg=float(ready[mask].float().mean()), final_d_median_m=q('d', .5),
                        final_heading_median_deg=q('heading_deg', .5), end_speed_median_mps=q('speed', .5))
        out = dict(all=stats(torch.ones_like(ok)))
        for key, (names, index) in self.groups.items():
            out[key] = {name: stats(index == i) for i, name in enumerate(names)}
        a = out['all']
        out['score'] = a['arrived'] + a['ready_2cm_2deg']
        out['eligible'] = a['survival'] >= .95
        return out
