"""Scripted cue stroke: shot candidates checked at startup and per-step chain targets.

A shot is a cue-ball position in the pelvis-yaw frame, an azimuth relative to the pelvis yaw and a ball speed.
Candidates are solved by IK at the key points of the timeline and rejected on IK error, shaft clearance to the rails,
cloth, ball and robot, along the joint-space approach and return paths, and on the joint speed needed at contact.
At run time StrokeScript gives every env its chain target for the current phase.

Timeline (seconds from the stroke start; tau < 0 holds): hold, approach (joint space), lower, aim, backswing, pause,
forward (contact inside), follow, then the exit: lift, retreat (back to the address point while rising to
retreat_lift_m), return (joint space to home) and still.
"""
import math

import torch

from poolbot.stroke import geometry as P
from poolbot.stroke import kinematics as K

PHASES = ('hold', 'approach', 'lower', 'aim', 'backswing', 'pause', 'forward', 'follow', 'lift', 'retreat', 'return',
          'still', 'done')
CARTESIAN = tuple(PHASES.index(p) for p in ('lower', 'aim', 'backswing', 'pause', 'forward', 'follow', 'lift', 'retreat'))
HOLD, APPROACH, LOWER, AIM, BACKSWING, PAUSE, FORWARD, FOLLOW, LIFT, RETREAT, RETURN, STILL, DONE = range(len(PHASES))


def minjerk3(tau):
    """Position, first and second derivative (d/dtau) of the unit min-jerk profile, tau clamped to [0, 1]."""
    t = tau.clamp(0., 1.)
    return (10 * t ** 3 - 15 * t ** 4 + 6 * t ** 5, 30 * t ** 2 - 60 * t ** 3 + 30 * t ** 4,
            60 * t - 180 * t ** 2 + 120 * t ** 3)


class Timeline:
    """Per-env stroke and exit timeline; tensors (n,) except the shared phase starts (floats). Built from (v_c,) and the
    config's timeline; set() overwrites the envs of ids (resets)."""

    def __init__(self, p, n, device):
        self.p = p
        self.s_a, self.lift = float(p['address_m']), float(p['hover_lift_m'])
        self.lift_ret = float(p.get('retreat_lift_m', p['hover_lift_m']))
        self.t_hold = float(p['hold_s'])
        self.t_lower = self.t_hold + float(p['approach_s'])
        self.t_aim = self.t_lower + float(p['lower_s'])
        self.t_back = self.t_aim + float(p['aim_s'])
        self.t_pause = self.t_back + float(p['backswing_s'])
        self.t_fwd = self.t_pause + float(p['pause_s'])
        z = lambda: torch.zeros(n, device=device)
        self.v_c, self.s_b, self.F, self.T1, self.T2 = z(), z(), z(), z(), z()
        self.t_contact, self.t_end, self.t_lift, self.t_retreat, self.t_return, self.t_still, self.t_done = (z() for _ in range(7))

    @staticmethod
    def stroke(v_c, p):
        """(s_b, F, T1, T2) for tip speeds v_c."""
        s_a = float(p['address_m'])
        s_b = torch.clamp(v_c * float(p['forward_accel_s']) / 1.875, min=s_a + float(p['min_backswing_m']))
        F = v_c * float(p['follow_decel_s']) / 1.875
        return s_b, F, 1.875 * s_b / v_c, 1.875 * F / v_c

    def set(self, ids, v_c):
        p = self.p
        s_b, F, T1, T2 = self.stroke(v_c, p)
        self.v_c[ids], self.s_b[ids], self.F[ids], self.T1[ids], self.T2[ids] = v_c, s_b, F, T1, T2
        self.t_contact[ids] = self.t_fwd + T1
        self.t_end[ids] = self.t_contact[ids] + T2
        self.t_lift[ids] = self.t_end[ids] + float(p['follow_hold_s'])
        self.t_retreat[ids] = self.t_lift[ids] + float(p['lift_s'])
        self.t_return[ids] = self.t_retreat[ids] + float(p['retreat_s'])
        self.t_still[ids] = self.t_return[ids] + float(p['return_s'])
        self.t_done[ids] = self.t_still[ids] + float(p['still_s'])

    def phase(self, tau):
        """(n,) phase index at times tau (n,)."""
        k = torch.zeros_like(tau, dtype=torch.long)
        for i, e in enumerate((self.t_hold, self.t_lower, self.t_aim, self.t_back, self.t_pause, self.t_fwd, self.t_end,
                               self.t_lift, self.t_retreat, self.t_return, self.t_still, self.t_done)):
            k = torch.where(tau >= e, torch.full_like(k, i + 1), k)
        return torch.where(tau < 0, torch.zeros_like(k), k)

    def joint_weight(self, tau, start, length):
        """Min-jerk blend weight, d/dt and d2/dt2 (n,) of a joint-space phase starting at start (float or (n,))."""
        T = float(length)
        m, dm, ddm = minjerk3((tau - start) / T)
        return m, dm / T, ddm / T ** 2

    def line(self, tau):
        """(s, ds/dt, lift, dlift/dt) (n,) of the Cartesian phases at times tau (n,); s is the tip's distance behind the
        contact point along the line (tip = C - s u + lift z). Outside lower..retreat the values are the nearest phase's."""
        p, z = self.p, torch.zeros_like(tau)
        s, ds, lift, dlift = torch.full_like(z, self.s_a), z.clone(), torch.full_like(z, self.lift), z.clone()
        # lower: lift hover_lift -> 0 at s_a
        T = float(p['lower_s'])
        m, dm, _ = minjerk3((tau - self.t_lower) / T)
        after_lower = tau >= self.t_lower
        lift = torch.where(after_lower, self.lift * (1 - m), lift)
        dlift = torch.where(after_lower & (tau < self.t_aim), -self.lift * dm / T, dlift)
        # backswing s_a -> s_b
        Tb = float(p['backswing_s'])
        m, dm, _ = minjerk3((tau - self.t_back) / Tb)
        back = tau >= self.t_back
        s = torch.where(back, self.s_a + (self.s_b - self.s_a) * m, s)
        ds = torch.where(back & (tau < self.t_pause), (self.s_b - self.s_a) * dm / Tb, ds)
        # forward: s_b -> 0 reaching v_c (first half of a min-jerk of length 2 s_b), then 0 -> -F (second half of 2 F)
        tf = tau - self.t_fwd
        m1, dm1, _ = minjerk3(tf / (2 * self.T1))
        m2, dm2, _ = minjerk3(.5 + (tf - self.T1) / (2 * self.T2))
        in1 = (tf >= 0) & (tf < self.T1)
        in2 = tf >= self.T1
        s = torch.where(in1, self.s_b - 2 * self.s_b * m1, s)
        ds = torch.where(in1, -2 * self.s_b * dm1 / (2 * self.T1), ds)
        s = torch.where(in2, -2 * self.F * (m2 - .5), s)
        ds = torch.where(in2 & (tf < self.T1 + self.T2), -2 * self.F * dm2 / (2 * self.T2), ds)
        ds = torch.where(in2 & (tf >= self.T1 + self.T2), z, ds)
        # lift: lift 0 -> hover_lift at s = -F
        Tl = float(p['lift_s'])
        m, dm, _ = minjerk3((tau - self.t_lift) / Tl)
        up = tau >= self.t_lift
        lift = torch.where(up, self.lift * m, lift)
        dlift = torch.where(up & (tau < self.t_retreat), self.lift * dm / Tl, dlift)
        # retreat: s -F -> s_a while the lift rises hover_lift -> retreat_lift
        Tr = float(p['retreat_s'])
        m, dm, _ = minjerk3((tau - self.t_retreat) / Tr)
        rt = tau >= self.t_retreat
        s = torch.where(rt, -self.F + (self.s_a + self.F) * m, s)
        ds = torch.where(rt & (tau < self.t_return), (self.s_a + self.F) * dm / Tr, ds)
        lift = torch.where(rt, self.lift + (self.lift_ret - self.lift) * m, lift)
        dlift = torch.where(rt & (tau < self.t_return), (self.lift_ret - self.lift) * dm / Tr, dlift)
        return s, ds, lift, dlift


def elevation(b, psi, geom, spec, line_floor_m=None):
    """Elevation (rad, B), the backward depth (m, B) and the rail-clearing minimum (rad, B):
    e = max(e_min + extra, min), with e_min clearing the rail top of the cushion the shaft crosses.

    With spec line_clear_m set, a shot whose cue line passes the rail boxes closer than line_floor_m is raised in
    line_step_deg steps, up to max_deg, until the line clears them by line_clear_m."""
    depth = geom.exit_depth(b, psi)
    e_min = K.min_elevation(depth, geom.rail_top - b[:, 2], P.SHAFT_RADIUS, float(spec['margin_m']))
    e = torch.maximum(e_min + math.radians(spec['extra_deg']), torch.full_like(e_min, math.radians(spec['min_deg'])))
    if spec.get('line_clear_m') is None or line_floor_m is None:
        return e, depth, e_min
    line = lambda i, x: P.clearance(b[i] - K.RADIUS * K.line_direction(psi[i], x), K.line_direction(psi[i], x), geom)['rail']
    idx = torch.nonzero(line(slice(None), e) < float(line_floor_m)).flatten()
    step, top = math.radians(float(spec['line_step_deg'])), math.radians(float(spec['max_deg']))
    x, e = e[idx], e.clone()
    while len(idx):
        x = x + step
        keep = x <= top + 1e-9
        idx, x = idx[keep], x[keep]
        ok = line(idx, x) >= float(spec['line_clear_m'])
        e[idx[ok]] = x[ok]
        idx, x = idx[~ok], x[~ok]
    return e, depth, e_min


def yaw_R(yaw):
    c, s = yaw.cos(), yaw.sin()
    z, o = torch.zeros_like(c), torch.ones_like(c)
    return torch.stack((c, -s, z, s, c, z, z, z, o), -1).reshape(*yaw.shape, 3, 3)


def tip_speed(v_ball, e, k):
    """Commanded tip speed for a launch speed v_ball (launch = k x tip speed x cos e)."""
    return v_ball / (k * e.cos())


def sample_params(gen, B, level, device):
    """Uniform shot parameters in a level box: bx, by (m, pelvis-yaw frame), psi_rel (rad), v (m/s), each (B,)."""
    u = torch.rand(B, 4, generator=gen).to(device)
    lerp = lambda r, x: r[0] + (r[1] - r[0]) * x
    psi = math.radians(float(level['psi_deg']))
    return (lerp(level['bx_m'], u[:, 0]), lerp(level['by_m'], u[:, 1]), (2 * u[:, 2] - 1) * psi, lerp(level['v_mps'], u[:, 3]))


def in_level(c, level, tol=1e-6):
    """(B,) whether candidates c (dict of bx, by, psi_rel, v) lie in a level box."""
    psi = math.radians(float(level['psi_deg']))
    inside = lambda x, r: (x >= r[0] - tol) & (x <= r[1] + tol)
    return (inside(c['bx'], level['bx_m']) & inside(c['by'], level['by_m']) & (c['psi_rel'].abs() <= psi + tol)
            & inside(c['v'], level['v_mps']))


def check_candidates(chain, q_start, pelvis_pos, pelvis_R, bx, by, psi_rel, v, spec, geom, q_home):
    """Key-point solves and checks of B shots (all tensors (B, ...), env frame). Returns a dict of per-shot tensors:
    ball, psi, e, depth, e_min, v, v_c, q_hover, feasible and one boolean per rejection reason (reasons)."""
    B, dev, dt = len(q_start), q_start.device, q_start.dtype
    tl, ik, fz, sc = spec['timeline'], spec['ik'], spec['feasibility'], spec['self_collision']
    kw = P.solve_kw(ik)
    kw['w'] = kw['w'].to(dev, dt)
    pure = dict(kw, null_gain=0.)
    yaw = P.yaw_of(pelvis_R)
    ball = torch.stack((pelvis_pos[:, 0] + yaw.cos() * bx - yaw.sin() * by, pelvis_pos[:, 1] + yaw.sin() * bx + yaw.cos() * by,
                        torch.full_like(bx, P.BALL_Z)), -1)
    psi = yaw + psi_rel
    e, depth, e_min = elevation(ball, psi, geom, spec['elevation'], float(fz['line_rail_clear_m']))
    u = K.line_direction(psi, e)
    C = ball - K.RADIUS * u
    v_c = tip_speed(v, e, float(spec['launch_over_tip']))
    s_b, F, _, _ = Timeline.stroke(v_c, tl)
    s_a, lift = float(tl['address_m']), float(tl['hover_lift_m'])
    zhat = torch.tensor([0., 0., 1.], device=dev, dtype=dt).expand(B, 3)
    u_P = P.rotate_to_pelvis(u, pelvis_R)
    to_P = lambda p: P.to_pelvis(p, pelvis_pos, pelvis_R)
    hover = C - s_a * u + lift * zhat
    q_hover, h_err, h_ax = K.solve(chain, q_start, to_P(hover), u_P, q_start, int(ik['hover_iters']), **kw)
    q_hover, h_err, h_ax = K.solve(chain, q_hover, to_P(hover), u_P, q_hover, int(ik['polish_iters']), **pure)
    keys = dict(address=C - s_a * u, back=C - s_b[:, None] * u, contact=C, follow=C + F[:, None] * u,
                lifted=C + F[:, None] * u + lift * zhat)
    if tl.get('retreat_lift_m') is not None:
        keys['raised'] = C - s_a * u + float(tl['retreat_lift_m']) * zhat
    tol, tol_deg = float(fz['tip_err_m']), float(fz['axis_err_deg'])
    ik_bad = (h_err > tol) | (h_ax > tol_deg)
    inf = lambda: torch.full((B,), float('inf'), device=dev, dtype=dt)
    rail, cloth, pre_ball, selfc = inf(), inf(), inf(), inf()
    colliders = sc['cylinders']
    q = q_hover
    sols = dict(hover=q_hover)
    for name, target in keys.items():
        q, _, _ = K.solve(chain, q, to_P(target), u_P, q_hover, int(ik['key_iters']), **kw)
        q, te, ae = K.solve(chain, q, to_P(target), u_P, q, int(ik['polish_iters']), **pure)
        sols[name] = q
        ik_bad |= (te > tol) | (ae > tol_deg)
    for name, q in sols.items():
        c = chain.cue(q)
        before = name in ('hover', 'address', 'back')
        cl = P.clearance(P.to_env(c['tip'], pelvis_pos, pelvis_R), P.rotate_to_env(c['x'], pelvis_R), geom, ball if before else None)
        rail, cloth = torch.minimum(rail, cl['rail']), torch.minimum(cloth, cl['cloth'])
        if before:
            pre_ball = torch.minimum(pre_ball, cl['ball'])
        selfc = torch.minimum(selfc, P.self_clearance(chain, q, colliders, c)[0])
    app = dict(rail=inf(), cloth=inf(), ball=inf())
    ret = dict(rail=inf(), cloth=inf())
    app_self, ret_self = inf(), inf()
    q_back = sols.get('raised', q_hover)
    for m in torch.linspace(0., 1., int(fz['path_samples']), device=dev, dtype=dt):
        for path, q, store in (('approach', q_start + m * (q_hover - q_start), app),
                               ('return', q_back + m * (q_home - q_back), ret)):
            c = chain.cue(q)
            cl = P.clearance(P.to_env(c['tip'], pelvis_pos, pelvis_R), P.rotate_to_env(c['x'], pelvis_R), geom,
                             ball if path == 'approach' else None)
            for key in store:
                store[key] = torch.minimum(store[key], cl[key])
            sc_ = P.self_clearance(chain, q, colliders, c)[0]
            if path == 'approach':
                app_self = torch.minimum(app_self, sc_)
            else:
                ret_self = torch.minimum(ret_self, sc_)
    # joint speed per unit tip speed at contact: rejects near-singular arms
    qd_unit = K.joint_velocity(chain, sols['contact'], u_P, kw['w'], lam=float(ik['velocity_lam']), axis_weight=kw['axis_weight'])
    qd_contact = qd_unit.abs().amax(-1) * v_c
    reasons = dict(
        illegal_ball=~geom.ball_ok(ball[:, :2]),
        elevation=e > math.radians(float(spec['elevation']['max_deg'])),
        ik=ik_bad,
        line_rail=rail < float(fz['line_rail_clear_m']),
        line_cloth=cloth < float(fz['line_cloth_clear_m']),
        pre_contact_ball=pre_ball < float(fz['pre_contact_ball_clear_m']),
        approach=(app['rail'] < float(fz['path_clear_m'])) | (app['cloth'] < float(fz['path_clear_m']))
        | (app['ball'] < float(fz['path_clear_m'])),
        exit_return=(ret['rail'] < float(fz['path_clear_m'])) | (ret['cloth'] < float(fz['path_clear_m'])),
        self_collision=torch.minimum(selfc, torch.minimum(app_self, ret_self)) < float(sc['clear_m']),
        dynamics=qd_contact > float(fz['qd_contact_max']))
    feasible = ~torch.stack(list(reasons.values())).any(0)
    return dict(ball=ball, psi=psi, psi_rel=psi_rel, bx=bx, by=by, e=e, depth=depth, e_min=e_min, v=v, v_c=v_c,
                q_hover=q_hover, feasible=feasible, reasons=reasons,
                record=dict(line_rail_clear_m=rail, line_cloth_clear_m=cloth, pre_contact_ball_clear_m=pre_ball,
                            self_clear_m=selfc, approach_rail_clear_m=app['rail'], approach_cloth_clear_m=app['cloth'],
                            approach_ball_clear_m=app['ball'], return_rail_clear_m=ret['rail'],
                            return_cloth_clear_m=ret['cloth'], return_self_clear_m=ret_self, approach_self_clear_m=app_self,
                            qd_contact_rad_s=qd_contact, hover_tip_err_m=h_err))


class StrokeScript:
    """Per-env scripted chain targets. start() sets an env's shot at reset; targets() runs once per control step for
    every env. Buffers are updated in place because rsl_rl steps the env in inference mode."""

    def __init__(self, chain, spec, n, device, q_home):
        self.chain, self.spec, self.n, self.device = chain, spec, n, device
        ik = spec['ik']
        self.kw = P.solve_kw(ik)
        self.kw['w'] = self.kw['w'].to(device)
        self.iters, self.vlam = int(ik['track_iters']), float(ik['velocity_lam'])
        self.qdd_max = float(spec['feedforward']['qdd_max'])
        self.tl = Timeline(spec['timeline'], n, device)
        z = lambda *s: torch.zeros(n, *s, device=device)
        self.q_home = q_home.to(device).expand(n, 7).clone()
        self.ball, self.u, self.C = z(3), z(3), z(3)
        self.psi, self.e, self.v = z(), z(), z()
        self.q_start, self.q_hover, self.q_ik, self.q_ret0 = z(7), z(7), z(7), z(7)
        self.qd_line_prev = z(7)
        self.started = torch.zeros(n, dtype=torch.bool, device=device)
        self.returning = torch.zeros(n, dtype=torch.bool, device=device)
        self.zhat = torch.tensor([0., 0., 1.], device=device)

    def start(self, ids, ball, psi, e, v, v_c, q_hover, q_home):
        """A new shot for envs ids; q_home (k, 7) is the chain posture held before the approach and after the return."""
        self.ball[ids], self.psi[ids], self.e[ids], self.v[ids] = ball, psi, e, v
        self.q_home[ids] = q_home
        u = K.line_direction(psi, e)
        self.u[ids], self.C[ids] = u, ball - K.RADIUS * u
        self.q_hover[ids] = q_hover
        self.q_ik[ids] = q_hover
        self.tl.set(ids, v_c)
        self.started[ids] = False
        self.returning[ids] = False
        self.qd_line_prev[ids] = 0.

    def begin_approach(self, ids, q_measured, pelvis_pos, pelvis_R):
        """At an env's first approach step: start from the measured chain joints and re-solve the hover point in the
        measured pelvis frame."""
        self.q_start[ids] = q_measured
        tl, s_a = self.spec['timeline'], float(self.spec['timeline']['address_m'])
        hover = self.C[ids] - s_a * self.u[ids] + float(tl['hover_lift_m']) * self.zhat
        u_P = P.rotate_to_pelvis(self.u[ids], pelvis_R)
        q, _, _ = K.solve(self.chain, self.q_hover[ids], P.to_pelvis(hover, pelvis_pos, pelvis_R), u_P, self.q_hover[ids],
                          int(self.spec['ik']['rehover_iters']), **self.kw)
        self.q_hover[ids] = q
        self.q_ik[ids] = q
        self.started[ids] = True

    def targets(self, tau, pelvis_pos, pelvis_R, pelvis_v, pelvis_w, q_measured):
        """Every env at times tau (n,): (q_des, qd_des, qdd_des (n, 7), w_ff (n,), phase (n,), tip target (n, 3) env
        frame, line axis u (n, 3), the line's tip velocity (n, 3) env frame)."""
        tl, dt = self.tl, K.DT
        ph = tl.phase(tau)
        new = (ph >= APPROACH) & ~self.started
        if bool(new.any()):
            ids = new.nonzero().flatten()
            self.begin_approach(ids, q_measured[ids], pelvis_pos[ids], pelvis_R[ids])
        ret = (ph >= RETURN) & ~self.returning
        if bool(ret.any()):
            self.q_ret0[ret] = self.q_ik[ret]
            self.returning |= ret
        q_des, qd_des, qdd_des = self.q_home.clone(), torch.zeros_like(self.q_home), torch.zeros_like(self.q_home)
        w_ff = torch.zeros(self.n, device=self.device)
        # approach: joint-space min-jerk start -> hover, full feedforward
        m, dm, ddm = tl.joint_weight(tau, tl.t_hold, self.spec['timeline']['approach_s'])
        a = ph == APPROACH
        dq = self.q_hover - self.q_start
        q_des = torch.where(a[:, None], self.q_start + m[:, None] * dq, q_des)
        qd_des = torch.where(a[:, None], dm[:, None] * dq, qd_des)
        qdd_des = torch.where(a[:, None], ddm[:, None] * dq, qdd_des)
        w_ff = torch.where(a, torch.ones_like(w_ff), w_ff)
        # Cartesian phases: the line target solved from the previous solution, null space toward the hover solution
        cart = (ph >= LOWER) & (ph <= RETREAT)
        s, ds, lift, dlift = tl.line(tau)
        tip_w = self.C - s[:, None] * self.u + lift[:, None] * self.zhat
        v_line = -ds[:, None] * self.u + dlift[:, None] * self.zhat
        u_P = P.rotate_to_pelvis(self.u, pelvis_R)
        q, _, _ = K.solve(self.chain, self.q_ik, P.to_pelvis(tip_w, pelvis_pos, pelvis_R), u_P, self.q_hover, self.iters,
                          **self.kw)
        self.q_ik.copy_(torch.where(cart[:, None], q, self.q_ik))
        rel = P.rotate_to_pelvis(v_line, pelvis_R)
        qd_line = K.joint_velocity(self.chain, q, rel, self.kw['w'], lam=self.vlam, axis_weight=self.kw['axis_weight'])
        comp = P.rotate_to_pelvis(-pelvis_v - torch.cross(pelvis_w, tip_w - pelvis_pos, dim=-1), pelvis_R)
        a_P = -torch.cross(P.rotate_to_pelvis(pelvis_w, pelvis_R), u_P, dim=-1)
        qd_comp = K.joint_velocity(self.chain, q, comp, self.kw['w'], lam=self.vlam, axis_weight=self.kw['axis_weight'],
                                   axis_rate=a_P)
        qdd_line = ((qd_line - self.qd_line_prev) / dt).clamp(-self.qdd_max, self.qdd_max)
        first = cart & (ph == LOWER) & (self.qd_line_prev.abs().sum(-1) == 0)
        qdd_line = torch.where(first[:, None], torch.zeros_like(qdd_line), qdd_line)
        self.qd_line_prev.copy_(torch.where(cart[:, None], qd_line, torch.zeros_like(qd_line)))
        q_des = torch.where(cart[:, None], q, q_des)
        qd_des = torch.where(cart[:, None], qd_line + qd_comp, qd_des)
        qdd_des = torch.where(cart[:, None], qdd_line, qdd_des)
        w_ff = torch.where(cart, torch.ones_like(w_ff), w_ff)
        # return: joint-space min-jerk from the raised point to home; the feedforward ramps out
        m, dm, ddm = tl.joint_weight(tau, tl.t_return, self.spec['timeline']['return_s'])
        r = ph == RETURN
        dq = self.q_home - self.q_ret0
        q_des = torch.where(r[:, None], self.q_ret0 + m[:, None] * dq, q_des)
        qd_des = torch.where(r[:, None], dm[:, None] * dq, qd_des)
        qdd_des = torch.where(r[:, None], ddm[:, None] * dq, qdd_des)
        w_ff = torch.where(r, 1 - m, w_ff)
        return q_des, qd_des, qdd_des.clamp(-self.qdd_max, self.qdd_max), w_ff, ph, tip_w, self.u, v_line


def make_candidates(chain, rows, per_row, level, spec, geom, gen, chunk=4096):
    """per_row shots for each start-state row (dict: q_chain (R, 7), pelvis_pos (R, 3), pelvis_R (R, 3, 3),
    q_home (R, 7)) sampled in `level` and checked; flat per-candidate tensors (R * per_row) with the row index."""
    R = len(rows['q_chain'])
    dev = rows['q_chain'].device
    row = torch.arange(R, device=dev).repeat_interleave(per_row)
    bx, by, psi_rel, v = sample_params(gen, len(row), level, dev)
    parts = []
    for i in range(0, len(row), chunk):
        j = row[i:i + chunk]
        parts.append(check_candidates(chain, rows['q_chain'][j], rows['pelvis_pos'][j], rows['pelvis_R'][j], bx[i:i + chunk],
                                      by[i:i + chunk], psi_rel[i:i + chunk], v[i:i + chunk], spec, geom, rows['q_home'][j]))
    out = dict(row=row)
    for key in parts[0]:
        if key in ('reasons', 'record'):
            out[key] = {k: torch.cat([p[key][k] for p in parts]) for k in parts[0][key]}
        else:
            out[key] = torch.cat([p[key] for p in parts])
    return out
