"""Shot planner for 8-ball on the small table (CPU, numpy).

Table frame: x along the length, y across, origin at the cloth centre. Pockets are the square cloth cutouts of
poolbot.table; a ball is potted when its centre enters one. Cushions are the lines |x| = a - R, |y| = b - R.

Ball model (Planner.trace): a struck ball starts without spin and slides at slide_decel until it rolls at 5/7 of its
start speed, then decelerates at decel. After a ball-ball contact the object takes (1 + e_ball) / 2 of the normal
velocity and the cue ball rolls at once at 5/7 of what is left plus 2/7 of its spin. A cushion returns a rolling ball
at -(a0 - a1 kappa) of its normal velocity and t of its tangential one (cushion_roll = (a0, a1, t), kappa its spin /
speed there).

Shots: every (object ball, pocket) from the cue ball, aimed at the centre of the pocket's acceptance band, with clear
cue and object paths, a free cue corridor, a cue elevation within elev_limit_deg, enough speed to reach the pocket and
a walker station that puts the cue ball inside the striker's workspace box. Shots are ranked by an analytic estimate and
the best scored by Monte Carlo over the launch error model (azimuth N(0, sigma_az), edge hits U(edge_deg) to the left
with probability p_edge, speed N(0, speed_sd_mps)).
"""
import math

import numpy as np

from poolbot import navigation as nav_
from poolbot.table import Table

STOP, POCKET, BALL = 0, 1, 2
GEOM_REASONS = ('ghost_off_cloth', 'cut', 'cue_path', 'object_path', 'corridor', 'elevation', 'reach')
STATION_REASONS = ('station_clearance', 'station_no_pre_station', 'station_final_segment')
REASONS = GEOM_REASONS + STATION_REASONS        # shot code k > 0 failed REASONS[k - 1] first; 0 feasible

PARAMS = dict(
    rail_height_m=.033, cue_radius_m=.009, elev_margin_m=.01, elev_limit_deg=15.,
    corridor_m=.35, corridor_extra_m=.01,
    max_cut_deg=75., min_cue_travel_m=.005,
    decel=.0525, e_ball=.93,
    slide_decel=.197, cushion_roll=(.536, .156, .93),
    speeds_mps=(.3, .4, .5), speed_sd_mps=.02, edge_deg=(5., 12.),
    ws_bx_m=(1.04, 1.22), ws_by_m=(-.35, -.14), ws_psi_deg=10., ws_grid=5, ws_headings=9, ws_rounds=6,
    c_max_m=1.1,
    mc_top=6, mc_samples=64, rescore_samples=128,
    layout_balls=9, ball_gap_m=.005, layout_margin_m=.005,
    nudge=True, reposition=True, repos_dirs=72,
    repos_cushion_run_m=0., repos_leave_m=0., leave_cushion_m=0.,
    station_options=6, repos_options=6, nudge_options=4,
    defer_p=0., defer_max=2, defer_spot_min=0.,
    nudge_arrive_mps=0.,
    push_gap_m=0., push_options=4, push_angles_deg=(0., 10., -10., 20., -20., 30., -30.),
    leave_ball_follow=0, leave_ball_fails=False,
    fallback_max_mps=None,        # repositions, nudges and pushes at speeds_mps up to this only (None: every speed)
    pinch_mps=None,               # speeds_mps up to this are for pinch repositions only (None: off)
    # one-cushion bank pots: the object leaves a cushion at bank_roll (normal, tangential) of its velocity, the normal
    # part times exp(bank_roll_sd z) per Monte Carlo draw
    bank=False, bank_roll=(.50, .84), bank_roll_sd=.2, bank_min_mps=.3, bank_margin=.1, bank_top=4, bank_min_leg_m=.03,
    bank_min_out_m=.05,
    direct_max_mps=None,          # pots without a cushion at speeds_mps up to this only (None: every speed)
    cue_travel_gain=None,         # [[speed, gain], ...]: the cue ball's travel after a contact times gain
    # legal position shots: the cue ball meets an object ball first, then a ball reaches a cushion or a pocket
    legal=False, legal_cuts_deg=(0., 20., -20., 40., -40., 60., -60.), legal_options=4, legal_p_min=.75,
    legal_samples=32,
)
RAILS = ((0, 1.), (0, -1.), (1, 1.), (1, -1.))      # cushion lines x = X, x = -X, y = Y, y = -Y


def wrap(a):
    return (np.asarray(a, float) + np.pi) % (2 * np.pi) - np.pi


def erf(x):
    """Abramowitz-Stegun 7.1.26 (|error| < 1.5e-7)."""
    x = np.asarray(x, float)
    s, x = np.sign(x), np.abs(x)
    t = 1 / (1 + .3275911 * x)
    return s * (1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - .284496736) * t + .254829592) * t
                * np.exp(-x * x))


def seg_point_dist2(a, b, q):
    """Squared distance from points q to segments a -> b (all (..., 2), broadcast)."""
    e = b - a
    t = np.clip(((q - a) * e).sum(-1) / np.maximum((e * e).sum(-1), 1e-18), 0., 1.)
    f = a + t[..., None] * e - q
    return (f * f).sum(-1)


def exit_distance(p, d, a, b):
    """Distance along unit d from p (inside) to the boundary of |x| <= a, |y| <= b (..., broadcast)."""
    with np.errstate(divide='ignore', invalid='ignore'):
        tx = np.where(d[..., 0] > 0, (a - p[..., 0]) / d[..., 0], np.where(d[..., 0] < 0, (-a - p[..., 0]) / d[..., 0], np.inf))
        ty = np.where(d[..., 1] > 0, (b - p[..., 1]) / d[..., 1], np.where(d[..., 1] < 0, (-b - p[..., 1]) / d[..., 1], np.inf))
    return np.minimum(tx, ty)


def ray_boxes(p, d, boxes):
    """Parameter t >= 0 (n,) at which the rays p + t d (n, 2) first enter one of the boxes (k, 4) (x0, x1, y0, y1),
    inf if none, and that box (n,). A ray starting inside a box enters it at 0."""
    t0 = np.full((len(p), len(boxes)), -np.inf)
    t1 = np.full((len(p), len(boxes)), np.inf)
    for ax, b0, b1 in ((0, boxes[:, 0], boxes[:, 1]), (1, boxes[:, 2], boxes[:, 3])):
        pp, dd = p[:, ax:ax + 1], d[:, ax:ax + 1]
        with np.errstate(divide='ignore', invalid='ignore'):
            u0, u1 = (b0 - pp) / dd, (b1 - pp) / dd
        par, inside = dd == 0, (pp >= b0) & (pp <= b1)
        t0 = np.maximum(t0, np.where(par, np.where(inside, -np.inf, np.inf), np.minimum(u0, u1)))
        t1 = np.minimum(t1, np.where(par, np.where(inside, np.inf, -np.inf), np.maximum(u0, u1)))
    t = np.where((t0 <= t1) & (t1 >= 0), np.maximum(t0, 0.), np.inf)
    k = t.argmin(1)
    return t[np.arange(len(p)), k], k


def in_boxes(q, boxes, grow=0.):
    """Whether points q (..., 2) lie inside any box (k, 4) grown by grow."""
    q = np.asarray(q, float)[..., None, :]
    return ((q[..., 0] >= boxes[:, 0] - grow) & (q[..., 0] <= boxes[:, 1] + grow)
            & (q[..., 1] >= boxes[:, 2] - grow) & (q[..., 1] <= boxes[:, 3] + grow)).any(-1)


def segment_rect_distance(p, q, hx, hy):
    """Distance (n,) between segments p -> q (n, 2) and the rectangle |x| <= hx, |y| <= hy, 0 if they meet."""
    e = q - p
    lo, hi = np.zeros(len(p)), np.ones(len(p))
    for ax, hw in ((0, hx), (1, hy)):
        with np.errstate(divide='ignore', invalid='ignore'):
            u0, u1 = (-hw - p[:, ax]) / e[:, ax], (hw - p[:, ax]) / e[:, ax]
        par, inside = e[:, ax] == 0, np.abs(p[:, ax]) <= hw
        lo = np.maximum(lo, np.where(par, np.where(inside, -np.inf, np.inf), np.minimum(u0, u1)))
        hi = np.minimum(hi, np.where(par, np.where(inside, np.inf, -np.inf), np.maximum(u0, u1)))
    rc = lambda x: np.hypot(np.maximum(np.abs(x[:, 0]) - hx, 0.), np.maximum(np.abs(x[:, 1]) - hy, 0.))
    d = np.minimum(rc(p), rc(q))
    l2 = np.maximum((e * e).sum(1), 1e-18)
    for c in np.array(((hx, hy), (-hx, hy), (-hx, -hy), (hx, -hy))):
        t = np.clip(((c - p) * e).sum(1) / l2, 0., 1.)
        f = p + t[:, None] * e - c
        d = np.minimum(d, np.hypot(f[:, 0], f[:, 1]))
    return np.where(lo <= hi, 0., d)


def leg_speed(s, t, slide, P):
    """Speed after a straight leg of length t from speed s: a sliding leg (a struck ball) decelerates at slide_decel
    until it rolls at 5/7 s, then at decel; a rolling leg at decel throughout."""
    mu, dec = P['slide_decel'], P['decel']
    d_s = np.where(slide, 12. / 49. * s * s / mu, 0.)
    u_s = np.sqrt(np.maximum(s * s - 2 * mu * t, 0.))
    u_r = np.sqrt(np.maximum(np.where(slide, 25. / 49., 1.) * s * s - 2 * dec * np.maximum(t - d_s, 0.), 0.))
    return np.where(slide & (t < d_s), u_s, u_r)


def leg_length(s, slide, P):
    """Distance a leg from speed s runs until the ball stops."""
    return np.where(slide, 12. / 49. * s * s / P['slide_decel'] + 25. / 98. * s * s / P['decel'], s * s / (2 * P['decel']))


def leg_spin(s, u, slide):
    """Spin / speed ratio after a leg from speed s that ends at speed u (1 once rolling)."""
    return np.where(slide & (u > 0), np.minimum(2.5 * (s - u) / np.maximum(u, 1e-12), 1.), 1.)


def draw_errors(rng, n, cfg, P):
    """Launch errors of n strokes: azimuth offset (rad, CCW +), speed offset (m/s), edge-hit flags."""
    z = rng.standard_normal(n)
    edge = rng.random(n) < cfg['p_edge']
    mag = rng.uniform(*P['edge_deg'], n)
    dv = P['speed_sd_mps'] * rng.standard_normal(n)
    return math.radians(cfg['sigma_az_deg']) * z + np.where(edge, np.radians(mag), 0.), dv, edge


class Planner:
    """Table geometry, ball model and walker station rules; enumerates, checks and scores shots.

    nav: the navigation config (with its 'table'); params: overrides of PARAMS. cfg arguments carry the aim error
    model (sigma_az_deg, p_edge) and the station's minimum clearance c_min."""

    def __init__(self, nav, params=None):
        P = dict(PARAMS, **(params or {}))
        table = dict(nav['table'], rail_height=float(P['rail_height_m']))
        nav = {k: v for k, v in nav.items() if k not in ('table', 'note')}
        self.table, self.nav, self.P = table, nav, P
        self.a, self.b = table['length'] / 2, table['width'] / 2
        self.R, self.h = table['ball_radius'], table['pocket_half']
        self.X, self.Y = self.a - self.R, self.b - self.R
        self.pockets = np.array(nav_.pockets(table), float)
        self.cut = np.array(Table.from_config(table).cutouts(), float)
        self.sx, self.sy = np.sign(self.pockets[:, 0]), np.sign(self.pockets[:, 1])
        self.corner = self.sx != 0
        m = (self.h + self.R) / 2
        self.aim = np.stack((np.where(self.corner, self.sx * (self.a - m), 0.), self.sy * (self.b - m)), 1)
        self.side_yaw = np.array([math.atan2(n[1], n[0]) for n in (nav_.side_geometry(table, s)[1] for s in range(4))])
        self.hx, self.hy = nav_.outer_half(table)
        self.poly = nav_.rounded_rect(self.hx, self.hy, nav['clearance_m'], nav.get('arc_points', 8))
        self.poly_e = np.roll(self.poly, -1, 0) - self.poly
        steps = int(round((nav['approach_max_m'] - nav['approach_m']) / nav['approach_step_m']))
        self.approach = nav['approach_m'] + nav['approach_step_m'] * np.arange(steps + 1)
        bx, by = np.linspace(*P['ws_bx_m'], P['ws_grid']), np.linspace(*P['ws_by_m'], P['ws_grid'])
        self.ws_bb = np.stack(np.meshgrid(bx, by, indexing='ij'), -1).reshape(-1, 2)
        cx, cy = np.mean(P['ws_bx_m']), np.mean(P['ws_by_m'])
        self.ws_bb_dist = np.hypot((self.ws_bb[:, 0] - cx) / (P['ws_bx_m'][1] - cx),
                                   (self.ws_bb[:, 1] - cy) / (P['ws_by_m'][1] - cy))

    # geometry
    def acceptance(self, k, u):
        """Half width (m) of the band of straight ball-centre paths of direction u (..., 2) that enter cutout k before
        meeting a cushion, centred on the line through aim[k]."""
        hr = self.h - self.R
        cx = np.where(self.corner[k], self.sx[k] * hr, np.where(u[..., 0] >= 0, 2 * self.h, -2 * self.h))
        cy = -self.sy[k] * hr
        return .5 * np.abs(u[..., 0] * cy - u[..., 1] * cx)

    def min_elevation_deg(self, d):
        """Cue elevation (deg) whose shaft clears the rail top by elev_margin_m, d (m) from the cue-ball centre back to
        the cushion face."""
        P = self.P
        need = P['rail_height_m'] - self.R + P['cue_radius_m'] + P['elev_margin_m']
        d = np.asarray(d, float)
        return np.where(d > self.R, np.degrees(np.arctan2(need, np.maximum(d - self.R, 1e-12))), 90.)

    def in_cutout(self, q, grow=0.):
        return in_boxes(q, self.cut, grow)

    def leave(self, q):
        """Distance (...) from ball centres q (..., 2) in to the nearest cushion line (0: frozen on a cushion)."""
        q = np.asarray(q, float)
        return np.minimum(self.X - np.abs(q[..., 0]), self.Y - np.abs(q[..., 1]))

    def legal_spot(self, q, balls):
        """Whether ball spots q (n, 2) may start a game among balls (m, 2): layout_margin_m inside the cushion lines and
        off every cutout grown by R + layout_margin_m, ball_gap_m clear of every ball."""
        P = self.P
        q = np.asarray(q, float).reshape(-1, 2)
        lim = (self.X - P['layout_margin_m'], self.Y - P['layout_margin_m'])
        ok = (np.abs(q[:, 0]) <= lim[0]) & (np.abs(q[:, 1]) <= lim[1]) & ~self.in_cutout(q, self.R + P['layout_margin_m'])
        if len(balls):
            d = np.hypot(*(q[:, None] - np.asarray(balls)[None]).transpose(2, 0, 1))
            ok &= (d >= 2 * self.R + P['ball_gap_m']).all(1)
        return ok

    def random_layout(self, rng):
        """layout_balls spots (cue ball first), uniform on the cloth under legal_spot."""
        P = self.P
        lim = (self.X - P['layout_margin_m'], self.Y - P['layout_margin_m'])
        pts = np.zeros((0, 2))
        while len(pts) < P['layout_balls']:
            q = np.array(((rng.uniform(-lim[0], lim[0]), rng.uniform(-lim[1], lim[1])),))
            if self.legal_spot(q, pts)[0]:
                pts = np.vstack((pts, q))
        return pts

    # stations
    def nearest_side(self, yaw):
        """Side (navigation numbering) whose inward normal is nearest the env-frame heading yaw, and the offset."""
        off = wrap(np.asarray(yaw, float)[..., None] - self.table['yaw'] - self.side_yaw)
        s = np.abs(np.nan_to_num(off, nan=9.)).argmin(-1)
        return s, np.take_along_axis(off, s[..., None], -1)[..., 0]

    def station_codes(self, poses, c_min):
        """navigation.station_problem for env-frame poses (n, 3) with station_clearance_m = [c_min, c_max_m]: 0 ok,
        1 clearance, 2 no pre-station, 3 final segment."""
        poses = np.asarray(poses, float).reshape(-1, 3)
        out = np.zeros(len(poses), int)
        c = nav_.clearance(self.table, poses[:, :2])
        bad = ~((c_min <= c) & (c <= self.P['c_max_m']))
        out[bad] = 1
        idx = np.nonzero(~bad)[0]
        if idx.size == 0:
            return out
        g = nav_.to_table(self.table, poses[idx, :2])
        yaw = poses[idx, 2] - self.table['yaw']
        hd = np.stack((np.cos(yaw), np.sin(yaw)), 1)
        pre = g[:, None] - self.approach[None, :, None] * hd[:, None]
        rel = pre[:, :, None, :] - self.poly[None, None]
        outside = ~((self.poly_e[:, 0] * rel[..., 1] - self.poly_e[:, 1] * rel[..., 0]) > 1e-9).all(-1)
        pre1 = pre[np.arange(idx.size), outside.argmax(1)]
        dseg = segment_rect_distance(pre1, g, self.hx, self.hy)
        out[idx] = np.where(~outside.any(1), 2, np.where(dseg < self.nav['final_clearance_m'], 3, 0))
        return out

    def pose(self, C, H, bb):
        """Env-frame pelvis pose (..., 3) putting the table-frame cue ball C (..., 2) at bb (..., 2) in the pelvis frame
        with table-frame heading H (...)."""
        c, s = np.cos(H), np.sin(H)
        pel = C - np.stack((c * bb[..., 0] - s * bb[..., 1], s * bb[..., 0] + c * bb[..., 1]), -1)
        yaw = np.broadcast_to(wrap(H + self.table['yaw']), pel.shape[:-1])
        return np.concatenate((nav_.from_table(self.table, pel), yaw[..., None]), -1)

    def _station_out(self, pose, code, bb, rel):
        side, off = self.nearest_side(pose[..., 2])
        return dict(pose=pose, code=code, side=side, yaw_offset=off, ball_b=bb, rel=rel)

    def _headings(self, psi):
        """Candidate table-frame headings (n, ws_headings + 1) for launches psi (n,): ws_headings steps within
        +-ws_psi_deg, then the nearest side normal when in range (else NaN); and their nearest-side offsets."""
        lim = math.radians(self.P['ws_psi_deg'])
        _, off = self.nearest_side(psi + self.table['yaw'])
        Hn = np.where(np.abs(off) <= lim + 1e-12, psi - off, np.nan)
        H = np.concatenate((psi[:, None] - np.linspace(-lim, lim, self.P['ws_headings'])[None], Hn[:, None]), 1)
        _, off_h = self.nearest_side(H + self.table['yaw'])
        return H, off_h

    def station(self, C, psi, c_min):
        """Station for cue balls C (n, 2) and launches psi (n,) (table frame): the cue ball on the workspace grid, the
        launch within +-ws_psi_deg of the heading. Poses passing the clearance are tried in order of |heading - side
        normal|, grid distance from the box centre, |launch - heading|; the first ws_rounds get the full station check.
        dict(pose (n, 3) env frame, NaN without a station; code (n,); side; yaw_offset; ball_b; rel)."""
        P = self.P
        C, psi = np.asarray(C, float), np.asarray(psi, float)
        n, G2 = len(psi), len(self.ws_bb)
        if n == 0:
            return self._station_out(np.zeros((0, 3)), np.zeros(0, int), np.zeros((0, 2)), np.zeros(0))
        H, off_h = self._headings(psi)
        poses = self.pose(C[:, None, None, :], H[:, :, None], np.broadcast_to(self.ws_bb, H.shape + (G2, 2)))
        c = nav_.clearance(self.table, poses[..., :2])
        ok = (c_min <= c) & (c <= P['c_max_m']) & np.isfinite(H)[..., None]
        key = (np.round(np.degrees(np.abs(off_h)), 4)[..., None] * 1e4 + self.ws_bb_dist * 10
               + np.degrees(np.abs(psi[:, None] - H))[..., None] * 1e-3)
        key = np.where(ok, key, np.inf).reshape(n, -1)
        order = np.argsort(key, 1, kind='stable')
        flat = poses.reshape(n, -1, 3)
        code, pick = np.ones(n, int), np.zeros(n, int)
        todo = np.arange(n)
        for r in range(min(P['ws_rounds'], key.shape[1])):
            j = order[todo, r]
            keep = np.isfinite(key[todo, j])
            todo, j = todo[keep], j[keep]
            if todo.size == 0:
                break
            cc = self.station_codes(flat[todo, j], c_min)
            code[todo] = cc
            pick[todo] = j
            todo = todo[cc != 0]
        ih, ib = pick // G2, pick % G2
        rows = np.arange(n)
        pose = np.where((code == 0)[:, None], flat[rows, pick], np.nan)
        return self._station_out(pose, code, self.ws_bb[ib], wrap(psi - H[rows, ih]))

    def station_options(self, C, psi, c_min, k, per_heading=2, rel_soft_deg=6., rounds=30):
        """Up to k stations per shot (C (n, 2), psi (n,), table frame) in preference order: launch within rel_soft_deg
        of the heading first, then station()'s order, at most per_heading grid points per heading; the first `rounds`
        get the full station check. dict(pose (n, k, 3) env, ball_b (n, k, 2), rel (n, k), ok (n, k)), filled from
        slot 0, NaN after the passing options."""
        P = self.P
        C, psi = np.asarray(C, float).reshape(-1, 2), np.asarray(psi, float).reshape(-1)
        n, G2 = len(psi), len(self.ws_bb)
        out = dict(pose=np.full((n, k, 3), np.nan), ball_b=np.full((n, k, 2), np.nan), rel=np.full((n, k), np.nan),
                   ok=np.zeros((n, k), bool))
        if n == 0:
            return out
        H, off_h = self._headings(psi)
        rel = wrap(psi[:, None] - H)
        poses = self.pose(C[:, None, None, :], H[:, :, None], np.broadcast_to(self.ws_bb, H.shape + (G2, 2)))
        c = nav_.clearance(self.table, poses[..., :2])
        ok = (c_min <= c) & (c <= P['c_max_m']) & np.isfinite(H)[..., None]
        edge = np.abs(np.nan_to_num(rel)) > math.radians(rel_soft_deg) + 1e-9
        key = (edge[..., None] * 1e8 + np.round(np.degrees(np.abs(np.nan_to_num(off_h))), 4)[..., None] * 1e4
               + self.ws_bb_dist * 10 + np.degrees(np.abs(np.nan_to_num(rel)))[..., None] * 1e-3)
        key = np.where(ok, key, np.inf)
        rank = np.argsort(np.argsort(key, -1, kind='stable'), -1, kind='stable')
        key = np.where(rank < per_heading, key, np.inf).reshape(n, -1)
        order = np.argsort(key, 1, kind='stable')[:, :rounds]
        fin = np.isfinite(np.take_along_axis(key, order, 1))
        flat = poses.reshape(n, -1, 3)
        rows = np.broadcast_to(np.arange(n)[:, None], order.shape)
        code = np.full(order.shape, -1)
        if fin.any():
            code[fin] = self.station_codes(flat[rows[fin], order[fin]], c_min)
        good = code == 0
        slot = np.cumsum(good, 1) - 1
        r_i, c_i = np.nonzero(good & (slot < k))
        j, s = order[r_i, c_i], slot[r_i, c_i]
        out['pose'][r_i, s] = flat[r_i, j]
        out['ball_b'][r_i, s] = self.ws_bb[j % G2]
        out['rel'][r_i, s] = rel[r_i, j // G2]
        out['ok'][r_i, s] = True
        return out

    # shots
    def shot_geometry(self, cue, objs, alive, elev_limit):
        """Geometry of every (cue spot, object ball, pocket) shot; cue (S, 2), objs (M, 2), alive (M,), table frame.
        dict of (S, M, 6) arrays; code 0 feasible, k where GEOM_REASONS[k - 1] fails first, -1 for potted objects."""
        P, R = self.P, self.R
        cue = np.asarray(cue, float).reshape(-1, 2)
        objs, alive = np.asarray(objs, float), np.asarray(alive, bool)
        S, M, K = len(cue), len(objs), len(self.aim)
        shape = (S, M, K)
        O = objs[None, :, None, :]
        u = self.aim[None, None] - O
        D_op = np.hypot(u[..., 0], u[..., 1])
        u = u / D_op[..., None]
        G = O - 2 * R * u
        dv = G - cue[:, None, None, :]
        D_cg = np.hypot(dv[..., 0], dv[..., 1])
        dirv = dv / np.maximum(D_cg, 1e-12)[..., None]
        cos_cut = (dirv * u).sum(-1)
        code = np.zeros(shape, int)

        def mark(bad, k):
            code[(code == 0) & np.broadcast_to(bad, shape)] = k

        other = alive[None, :] & ~np.eye(M, dtype=bool)[:, :]             # (target, other)
        four_r2 = (2 * R) ** 2 - 1e-12
        mark((np.abs(G[..., 0]) > self.X) | (np.abs(G[..., 1]) > self.Y) | self.in_cutout(G), 1)
        mark((cos_cut < math.cos(math.radians(P['max_cut_deg']))) | (D_cg < P['min_cue_travel_m']), 2)
        d2 = seg_point_dist2(cue[:, None, None, None, :], G[..., None, :], objs[None, None, None])
        hole = ray_boxes(np.broadcast_to(cue[:, None, None, :], shape + (2,)).reshape(-1, 2), dirv.reshape(-1, 2),
                         self.cut)[0].reshape(shape) < D_cg
        mark((other[None, :, None, :] & (d2 < four_r2)).any(-1) | hole, 3)
        d2 = seg_point_dist2(O[..., None, :], self.aim[None, None, :, None, :], objs[None, None, None])
        mark((other[None, :, None, :] & (d2 < four_r2)).any(-1), 4)
        rel = objs[None, None, None] - cue[:, None, None, None, :]
        s_b = -(rel * dirv[..., None, :]).sum(-1)
        lat2 = (rel * rel).sum(-1) - s_b ** 2
        mark((alive & (s_b > 0) & (s_b <= P['corridor_m']) & (lat2 < (R + P['corridor_extra_m']) ** 2)).any(-1), 5)
        d_face = exit_distance(cue[:, None, None, :], -dirv, self.a, self.b)
        e_min = self.min_elevation_deg(d_face)
        mark(e_min > elev_limit, 6)
        top = float(max(P['speeds_mps']))
        if P.get('direct_max_mps'):
            top = min(top, float(P['direct_max_mps']))
        v_max = np.full(D_cg.shape, top)
        vc = np.where(leg_length(v_max, True, P) > D_cg, leg_speed(v_max, D_cg, True, P), 0.)
        vo = (1 + P['e_ball']) / 2 * vc * cos_cut
        mark((vc <= 0) | (leg_length(vo, True, P) <= D_op), 7)
        code[:, ~alive] = -1
        return dict(code=code, dir=dirv, G=np.broadcast_to(G, shape + (2,)), u=np.broadcast_to(u, shape + (2,)),
                    D_cg=D_cg, D_op=np.broadcast_to(D_op, shape), cos_cut=cos_cut, d_face=d_face, e_min=e_min,
                    w=np.broadcast_to(self.acceptance(np.arange(K)[None, None], u), shape))

    def analytic(self, geo, sig_az_deg, p_edge):
        """Analytic pot estimate (S, M, 6) for ranking: the azimuth error turns the object by (D_cg + 2R) sigma /
        (2R cos cut), and it misses when its lateral error at the pocket leaves the acceptance band; edge hits miss."""
        R = self.R
        s_obj = math.radians(sig_az_deg) * (geo['D_cg'] + 2 * R) / (2 * R * np.maximum(geo['cos_cut'], .05))
        lat = np.maximum(geo['D_op'] * s_obj, 1e-9)
        return (1 - p_edge) * erf(geo['w'] / (math.sqrt(2) * lat))

    def candidates(self, cfg, cue, objs, alive):
        """Feasible pots from one cue-ball spot with a station, best analytic estimate first (direct, then banks):
        dict of (n,) arrays, and the count of first failing reasons over the alive (object, pocket) pairs."""
        geo = self.shot_geometry(np.asarray(cue)[None], objs, alive, self.P['elev_limit_deg'])
        code = geo['code'][0].copy()
        i, k = np.nonzero(code == 0)
        dirs = geo['dir'][0, i, k]
        psi = np.arctan2(dirs[:, 1], dirs[:, 0])
        st = self.station(np.broadcast_to(cue, (len(i), 2)), psi, cfg['c_min'])
        code[i, k] = np.where(st['code'] > 0, len(GEOM_REASONS) + st['code'], 0)
        reasons = np.bincount(code[code >= 0].ravel(), minlength=len(REASONS) + 1)
        ok = st['code'] == 0
        an = self.analytic(geo, cfg['sigma_az_deg'], cfg['p_edge'])[0, i, k][ok]
        order = np.lexsort(((geo['D_cg'][0] + geo['D_op'][0])[i, k][ok], -an))
        sel = lambda x: x[ok][order]
        out = dict(obj=sel(i), pocket=sel(k), dir=sel(dirs), psi=sel(psi), pose=sel(st['pose']), side=sel(st['side']),
                   yaw_offset=sel(st['yaw_offset']), ball_b=sel(st['ball_b']), rel=sel(st['rel']),
                   cut_deg=np.degrees(np.arccos(np.clip(sel(geo['cos_cut'][0, i, k]), -1, 1))),
                   D_cg=sel(geo['D_cg'][0, i, k]), D_op=sel(geo['D_op'][0, i, k]), e_min=sel(geo['e_min'][0, i, k]),
                   d_face=sel(geo['d_face'][0, i, k]), analytic=an[order])
        out['rail'] = np.full(len(out['obj']), -1)
        if self.P.get('bank'):
            b = self.bank_candidates(cfg, cue, objs, alive)
            out = {key: np.concatenate((out[key], b[key])) for key in out}
        return out, reasons

    def bank_geometry(self, cue, objs, alive, elev_limit):
        """Geometry of every (object ball, pocket, cushion line) one-cushion bank from the cue ball cue (2,): the contact
        point C on the line that sends the object to the pocket's aim point under bank_roll, then shot_geometry()'s
        checks on both legs. dict of (M, K, 4) arrays, plus C, D1, D2 and sin_out (the out leg's angle off the normal)."""
        P, R = self.P, self.R
        cue, objs, alive = np.asarray(cue, float), np.asarray(objs, float), np.asarray(alive, bool)
        M, K = len(objs), len(self.aim)
        rn, rt = (float(x) for x in P['bank_roll'])
        lim = np.array((self.X, self.Y))
        axr = np.array([r[0] for r in RAILS])
        sd = np.array([r[1] for r in RAILS])
        L = sd * lim[axr]                                                     # (4,)
        Oa, Ot = objs[:, axr][:, None, :], objs[:, 1 - axr][:, None, :]      # (M, 1, 4)
        Aa, At = self.aim[:, axr][None], self.aim[:, 1 - axr][None]          # (1, K, 4)
        dO, dA = sd * (L - Oa), sd * (L - Aa)
        g = dA * rt / (rn * np.maximum(dO, 1e-9))
        Ct = (At + g * Ot) / (1 + g)                                          # (M, K, 4)
        shape = Ct.shape
        Lb = np.broadcast_to(L, shape)
        C = np.stack((np.where(axr == 0, Lb, Ct), np.where(axr == 0, Ct, Lb)), -1)
        O = np.broadcast_to(objs[:, None, None, :], shape + (2,))
        A = np.broadcast_to(self.aim[None, :, None, :], shape + (2,))
        u1 = C - O
        D1 = np.hypot(u1[..., 0], u1[..., 1])
        u1 = u1 / np.maximum(D1, 1e-12)[..., None]
        u2 = A - C
        D2 = np.hypot(u2[..., 0], u2[..., 1])
        u2 = u2 / np.maximum(D2, 1e-12)[..., None]
        nrm_in = np.abs(np.take_along_axis(u1, np.broadcast_to(axr[None, None, :, None], shape + (1,)), -1)[..., 0])
        sin_out = np.abs(np.take_along_axis(u2, np.broadcast_to(1 - axr[None, None, :, None], shape + (1,)), -1)[..., 0])
        G = O - 2 * R * u1
        dv = G - cue
        D_cg = np.hypot(dv[..., 0], dv[..., 1])
        dirv = dv / np.maximum(D_cg, 1e-12)[..., None]
        cos_cut = (dirv * u1).sum(-1)
        code = np.zeros(shape, int)

        def mark(bad, k):
            code[(code == 0) & np.broadcast_to(bad, shape)] = k

        fl = lambda x: x.reshape(-1, 2)
        other = (alive[None, :] & ~np.eye(M, dtype=bool))[:, None, None, :]   # (M, 1, 1, M)
        four_r2 = (2 * R) ** 2 - 1e-12
        mark((dO < P['bank_min_leg_m']) | (dA < P['bank_min_out_m']) | (np.abs(Ct) > lim[1 - axr])
             | self.in_cutout(C, R), 1)
        tp1 = ray_boxes(fl(O), fl(u1), self.cut)[0].reshape(shape)
        tp2, kp2 = (x.reshape(shape) for x in ray_boxes(fl(C), fl(u2), self.cut))
        mark((tp1 < D1) | (kp2 != np.arange(K)[None, :, None]) | ~np.isfinite(tp2), 1)
        mark((np.abs(G[..., 0]) > self.X) | (np.abs(G[..., 1]) > self.Y) | self.in_cutout(G), 1)
        mark((cos_cut < math.cos(math.radians(P['max_cut_deg']))) | (D_cg < P['min_cue_travel_m']), 2)
        d2 = seg_point_dist2(cue, G[..., None, :], objs)
        hole = ray_boxes(np.broadcast_to(cue, (dirv.size // 2, 2)), fl(dirv), self.cut)[0].reshape(shape) < D_cg
        mark((other & (d2 < four_r2)).any(-1) | hole, 3)
        d2a = seg_point_dist2(O[..., None, :], C[..., None, :], objs)
        d2b = seg_point_dist2(C[..., None, :], A[..., None, :], objs)
        mark((other & ((d2a < four_r2) | (d2b < four_r2))).any(-1), 4)
        rel = objs - cue
        s_b = -(rel * dirv[..., None, :]).sum(-1)
        lat2 = (rel * rel).sum(-1) - s_b ** 2
        mark((alive & (s_b > 0) & (s_b <= P['corridor_m']) & (lat2 < (R + P['corridor_extra_m']) ** 2)).any(-1), 5)
        d_face = exit_distance(np.broadcast_to(cue, shape + (2,)), -dirv, self.a, self.b)
        e_min = self.min_elevation_deg(d_face)
        mark(e_min > elev_limit, 6)
        v_max = np.full(shape, float(max(P['speeds_mps'])))
        vc = np.where(leg_length(v_max, True, P) > D_cg, leg_speed(v_max, D_cg, True, P), 0.)
        vo = (1 + P['e_ball']) / 2 * vc * cos_cut
        u_c = np.where(leg_length(vo, True, P) > D1, leg_speed(vo, D1, True, P), 0.)
        u_out = u_c * np.hypot(rn * nrm_in, rt * np.sqrt(np.maximum(1 - nrm_in ** 2, 0.)))
        mark((vc <= 0) | (u_c <= 0) | (leg_length(u_out, False, P) <= D2), 7)
        code[~alive] = -1
        return dict(code=code, dir=dirv, G=G, u=u2, D_cg=D_cg, D_op=D1 + D2, D1=D1, D2=D2, C=C, cos_cut=cos_cut,
                    d_face=d_face, e_min=e_min, sin_out=sin_out,
                    w=self.acceptance(np.broadcast_to(np.arange(K)[None, :, None], shape), u2))

    def bank_candidates(self, cfg, cue, objs, alive):
        """Banks of bank_geometry() with a station, best analytic estimate first (the cushion's spread added at the
        pocket): candidates()' arrays, rail the cushion line index."""
        P = self.P
        geo = self.bank_geometry(cue, objs, alive, P['elev_limit_deg'])
        i, k, r = np.nonzero(geo['code'] == 0)
        keys = ('obj', 'pocket', 'dir', 'psi', 'pose', 'side', 'yaw_offset', 'ball_b', 'rel', 'cut_deg', 'D_cg', 'D_op',
                'e_min', 'd_face', 'analytic', 'rail')
        if i.size == 0:
            return {key: np.zeros((0, 3) if key == 'pose' else (0, 2) if key in ('dir', 'ball_b') else 0,
                                  int if key in ('obj', 'pocket', 'side', 'rail') else float) for key in keys}
        dirs = geo['dir'][i, k, r]
        psi = np.arctan2(dirs[:, 1], dirs[:, 0])
        st = self.station(np.broadcast_to(cue, (i.size, 2)), psi, cfg['c_min'])
        ok = st['code'] == 0
        R = self.R
        cc = np.maximum(geo['cos_cut'][i, k, r], .05)
        s_obj = math.radians(cfg['sigma_az_deg']) * (geo['D_cg'][i, k, r] + 2 * R) / (2 * R * cc)
        so = geo['sin_out'][i, k, r]
        lat = np.hypot(geo['D_op'][i, k, r] * s_obj, geo['D2'][i, k, r] * float(P['bank_roll_sd']) * so
                       * np.sqrt(np.maximum(1 - so ** 2, 0.)))
        an = ((1 - cfg['p_edge']) * erf(geo['w'][i, k, r] / (math.sqrt(2) * np.maximum(lat, 1e-9))))[ok]
        order = np.lexsort((geo['D_op'][i, k, r][ok], -an))
        sel = lambda x: np.asarray(x)[ok][order]
        return dict(obj=sel(i), pocket=sel(k), dir=sel(dirs), psi=sel(psi), pose=sel(st['pose']), side=sel(st['side']),
                    yaw_offset=sel(st['yaw_offset']), ball_b=sel(st['ball_b']), rel=sel(st['rel']),
                    cut_deg=np.degrees(np.arccos(np.clip(sel(geo['cos_cut'][i, k, r]), -1, 1))),
                    D_cg=sel(geo['D_cg'][i, k, r]), D_op=sel(geo['D_op'][i, k, r]), e_min=sel(geo['e_min'][i, k, r]),
                    d_face=sel(geo['d_face'][i, k, r]), analytic=an[order], rail=sel(r))

    def spot_scores(self, cfg, objs, alive, spots):
        """Per cue-ball spot of spots (n, 2): the best analytic estimate among its pots with a station, -1 if none."""
        P = self.P
        spots = np.asarray(spots, float).reshape(-1, 2)
        out = np.full(len(spots), -1.)
        if len(spots) == 0:
            return out
        geo = self.shot_geometry(spots, objs, alive, P['elev_limit_deg'])
        s, i, k = np.nonzero(geo['code'] == 0)
        if s.size == 0:
            return out
        an = self.analytic(geo, cfg['sigma_az_deg'], cfg['p_edge'])[s, i, k]
        dirs = geo['dir'][s, i, k]
        good = self.station(spots[s], np.arctan2(dirs[:, 1], dirs[:, 0]), cfg['c_min'])['code'] == 0
        np.maximum.at(out, s[good], an[good])
        return out

    # fallbacks
    def fallback_speeds(self):
        """The commanded speeds a reposition, nudge or push may use: speeds_mps up to fallback_max_mps."""
        V = np.asarray(self.P['speeds_mps'], float)
        assert (np.diff(V) > 0).all(), V
        cap = self.P.get('fallback_max_mps')
        return V if cap is None else V[V <= float(cap) + 1e-9]

    def legal_options(self, cfg, cue, objs, alive, k, rng=None):
        """Up to k legal position shots from cue: the cue ball meets an object first, then a ball reaches a cushion or the
        object a pocket, no scratch, the cue ball left off the cushions. Ranked by the pot estimate at the rest spots,
        kept at legal_p_min or more over legal_samples Monte Carlo draws from rng. List of dicts dir, speed, vi, obj,
        key (100 obj + cut index), score, p_legal, rest, obj_rest."""
        P, R = self.P, self.R
        cue, objs, alive = np.asarray(cue, float), np.asarray(objs, float), np.asarray(alive, bool)
        j = np.nonzero(alive)[0]
        V = self.fallback_speeds()
        vis = np.nonzero(V > float(P.get('pinch_mps') or 0.) + 1e-9)[0]
        if j.size == 0 or vis.size == 0:
            return []
        cuts = np.radians(np.asarray(P['legal_cuts_deg'], float))
        e = objs[j] - cue
        e = e / np.maximum(np.hypot(e[:, 0], e[:, 1]), 1e-12)[:, None]
        ci, bi = np.repeat(np.arange(cuts.size), j.size), np.tile(np.arange(j.size), cuts.size)
        c, s = np.cos(cuts[ci]), np.sin(cuts[ci])
        u = np.stack((c * e[bi, 0] - s * e[bi, 1], s * e[bi, 0] + c * e[bi, 1]), 1)
        G = objs[j[bi]] - 2 * R * u
        dv = G - cue
        D = np.hypot(dv[:, 0], dv[:, 1])
        d = dv / np.maximum(D, 1e-12)[:, None]
        other = alive[None, :] & (np.arange(len(objs))[None, :] != j[bi][:, None])
        d2 = seg_point_dist2(cue, G[:, None, :], objs[None])
        rel = objs - cue
        s_b = -(rel[None] * d[:, None]).sum(-1)
        lat2 = (rel * rel).sum(-1)[None] - s_b ** 2
        hole = ray_boxes(np.broadcast_to(cue, d.shape), d, self.cut)[0] < D
        ok = ((D >= P['min_cue_travel_m']) & ~hole & ~(other & (d2 < (2 * R) ** 2 - 1e-12)).any(-1)
              & ((d * u).sum(-1) > math.cos(math.radians(P['max_cut_deg'])))
              & (np.abs(G[:, 0]) <= self.X) & (np.abs(G[:, 1]) <= self.Y) & ~self.in_cutout(G)
              & ~(alive[None] & (s_b > 0) & (s_b <= P['corridor_m']) & (lat2 < (R + P['corridor_extra_m']) ** 2)).any(-1)
              & (self.min_elevation_deg(exit_distance(np.broadcast_to(cue, d.shape), -d, self.a, self.b))
                 <= P['elev_limit_deg']))
        idx = np.nonzero(ok)[0]
        if idx.size:
            idx = idx[self.station(np.broadcast_to(cue, (idx.size, 2)), np.arctan2(d[idx, 1], d[idx, 0]),
                                   cfg['c_min'])['code'] == 0]
        if idx.size == 0:
            return []
        oi, vi = np.repeat(idx, vis.size), np.tile(vis, idx.size)
        n = oi.size
        tgt = j[bi[oi]]
        good, _, k2, p2, p3 = self.score_rays(np.broadcast_to(cue, (n, 2)), d[oi], V[vi], np.broadcast_to(objs, (n,) + objs.shape),
                                              np.broadcast_to(alive, (n, len(alive))), tgt, legal=True, rests=True)
        g = np.nonzero(good)[0]
        if g.size == 0:
            return []
        score = np.full(g.size, -1.)
        for q, x in enumerate(g):
            ob, al = objs.copy(), alive.copy()
            if k2[x] == POCKET:
                al[tgt[x]] = False
            else:
                ob[tgt[x]] = p2[x]
            if al.any():
                score[q] = self.spot_scores(cfg, ob, al, p3[x][None])[0]
            else:
                score[q] = 1.
        top = g[np.lexsort((vi[g], -score))][:3 * k]
        top_score = score[np.lexsort((vi[g], -score))][:3 * k]
        S = int(P['legal_samples'])
        if rng is None:
            rng = np.random.default_rng([int(abs(x) * 1e6) % (2 ** 31) for x in np.concatenate((cue, objs[alive].ravel()))[:8]])
        daz, dvv = draw_errors(rng, S, cfg, P)[:2]
        rn = np.exp(float(P['bank_roll_sd']) * rng.standard_normal(S)) if P.get('bank') else None
        m = top.size
        psi = np.arctan2(d[oi[top], 1], d[oi[top], 0])
        ang = (psi[:, None] + daz[None]).ravel()
        okm = self.score_rays(np.broadcast_to(cue, (m * S, 2)), np.stack((np.cos(ang), np.sin(ang)), 1),
                              np.maximum((V[vi[top]][:, None] + dvv[None]).ravel(), .01),
                              np.broadcast_to(objs, (m * S,) + objs.shape), np.broadcast_to(alive, (m * S, len(alive))),
                              np.repeat(tgt[top], S), None if rn is None else np.tile(rn, m), legal=True)[0]
        p_legal = okm.reshape(m, S).mean(1)
        keep = np.nonzero(p_legal >= float(P['legal_p_min']) - 1e-12)[0]
        keep = keep[np.lexsort((-p_legal[keep], -top_score[keep]))][:k]
        return [dict(dir=d[oi[top[q]]].copy(), speed=float(V[vi[top[q]]]), vi=int(vi[top[q]]), obj=int(tgt[top[q]]),
                     key=int(100 * tgt[top[q]] + ci[oi[top[q]]]), score=float(top_score[q]), p_legal=float(p_legal[q]),
                     rest=p3[top[q]].copy(), obj_rest=p2[top[q]].copy()) for q in keep]

    def reposition_options(self, cfg, cue, objs, alive, k):
        """Cue-ball-only strokes from cue along repos_dirs directions that pass the corridor, elevation and station
        checks and roll clear of every ball and pocket to a rest repos_leave_m inside the cushion lines: up to k with
        repos_cushion_run_m or more of straight run to the first cushion line, then up to k pinches (less run). Each
        kind best first: a rest with a feasible pot (score >= 0), else the rest farthest from the cushions (score < -1).
        List of dicts dir, speed, rest, score, di (direction index), vi (speed index), pinch."""
        P, R = self.P, self.R
        psi = np.arange(P['repos_dirs']) * (2 * np.pi / P['repos_dirs'])
        d = np.stack((np.cos(psi), np.sin(psi)), 1)
        rel = objs - cue
        s_b = -(rel[None] * d[:, None]).sum(-1)
        lat2 = (rel * rel).sum(-1)[None] - s_b ** 2
        ok = ~(alive[None] & (s_b > 0) & (s_b <= P['corridor_m']) & (lat2 < (R + P['corridor_extra_m']) ** 2)).any(-1)
        ok &= (self.min_elevation_deg(exit_distance(np.broadcast_to(cue, d.shape), -d, self.a, self.b))
               <= P['elev_limit_deg'])
        pinch = exit_distance(np.broadcast_to(cue, d.shape), d, self.X, self.Y) < P['repos_cushion_run_m']
        idx = np.nonzero(ok)[0]
        if idx.size:
            idx = idx[self.station(np.broadcast_to(cue, (idx.size, 2)), psi[idx], cfg['c_min'])['code'] == 0]
        if idx.size == 0:
            return []
        V = self.fallback_speeds()
        di, vi = np.repeat(idx, V.size), np.tile(np.arange(V.size), idx.size)
        n = di.size
        kind, _, rest, _, _ = self.trace(np.broadcast_to(cue, (n, 2)), d[di] * V[vi][:, None],
                                         np.broadcast_to(objs, (n,) + objs.shape), np.broadcast_to(alive, (n, len(alive))),
                                         slide=True)
        clean = np.nonzero((kind == STOP) & (self.leave(rest) >= P['repos_leave_m']))[0]
        if clean.size == 0:
            return []
        score = self.spot_scores(cfg, objs, alive, rest[clean])
        margin = np.minimum(self.X - np.abs(rest[clean, 0]), self.Y - np.abs(rest[clean, 1])) / self.Y
        score = np.where(score >= 0, score, -2. + np.clip(margin, 0., 1.))
        pc = pinch[di[clean]]
        order = np.lexsort((di[clean], vi[clean], -score, pc))
        if P.get('pinch_mps'):
            # speeds up to pinch_mps go to pinches only, and pinches go slowest first
            slow = V[vi[clean]] <= float(P['pinch_mps']) + 1e-9
            porder = np.lexsort((di[clean], -score, vi[clean]))
            order = np.concatenate((order[~pc[order] & ~slow[order]][:k], porder[pc[porder]][:k]))
        else:
            order = np.concatenate((order[~pc[order]][:k], order[pc[order]][:k]))
        return [dict(dir=d[di[clean[o]]].copy(), speed=float(V[vi[clean[o]]]), rest=rest[clean[o]].copy(),
                     score=float(score[o]), di=int(di[clean[o]]), vi=int(vi[clean[o]]), pinch=bool(pc[o])) for o in order]

    def nudge_options(self, cfg, objs, alive, spots, k):
        """Up to k full-ball pushes of an object ball from spots (n, 2), with a pot's cue path, corridor, elevation and
        station checks, closest to the direction to the cloth centre first: list of (spot, object index, unit dir)."""
        P, R = self.P, self.R
        j = np.nonzero(alive)[0]
        spots = np.asarray(spots, float).reshape(-1, 2)
        if len(spots) == 0 or j.size == 0:
            return []
        O = objs[j]
        dv = O[None] - spots[:, None]
        D = np.hypot(dv[..., 0], dv[..., 1])
        dirv = dv / D[..., None]
        G = O[None] - 2 * R * dirv
        other = alive[None, :] & (np.arange(len(objs))[None, :] != j[:, None])
        d2 = seg_point_dist2(spots[:, None, None, :], G[:, :, None, :], objs[None, None])
        rel = objs[None, None] - spots[:, None, None]
        s_b = -(rel * dirv[:, :, None, :]).sum(-1)
        lat2 = (rel * rel).sum(-1) - s_b ** 2
        hole = ray_boxes(np.broadcast_to(spots[:, None], D.shape + (2,)).reshape(-1, 2), dirv.reshape(-1, 2),
                         self.cut)[0].reshape(D.shape) < D - 2 * R
        ok = ((D - 2 * R >= P['min_cue_travel_m']) & ~hole & ~(other[None] & (d2 < (2 * R) ** 2 - 1e-12)).any(-1)
              & ~(alive & (s_b > 0) & (s_b <= P['corridor_m']) & (lat2 < (R + P['corridor_extra_m']) ** 2)).any(-1)
              & (self.min_elevation_deg(exit_distance(spots[:, None], -dirv, self.a, self.b))
                 <= P['elev_limit_deg']))
        s, m = np.nonzero(ok)
        if s.size == 0:
            return []
        centre = -O / np.maximum(np.hypot(O[:, 0], O[:, 1]), 1e-9)[:, None]
        order = np.lexsort((D[s, m], -(dirv[s, m] * centre[m]).sum(-1)))
        dirs = dirv[s[order], m[order]]
        good = self.station(spots[s[order]], np.arctan2(dirs[:, 1], dirs[:, 0]), cfg['c_min'])['code'] == 0
        return [(spots[s[g]].copy(), int(j[m[g]]), dirv[s[g], m[g]].copy()) for g in order[good][:k]]

    def push_options(self, cfg, cue, objs, alive, k):
        """Up to k strokes into an object ball the cue ball rests within push_gap_m of, push_angles_deg off the line of
        centres, passing the corridor and elevation checks; at every fallback speed the nominal stroke meets that ball
        first and the cue ball finds no pocket, after the contact or along the stroke with that ball removed. Ordered by
        |angle|, then object: list of (spot, object index, unit dir, key = 100 object + angle index)."""
        P, R = self.P, self.R
        if P['push_gap_m'] <= 0:
            return []
        j = np.nonzero(alive & (np.hypot(objs[:, 0] - cue[0], objs[:, 1] - cue[1]) - 2 * R <= P['push_gap_m']))[0]
        if j.size == 0:
            return []
        ang = np.radians(np.asarray(P['push_angles_deg'], float))
        u = (objs[j] - cue) / np.hypot(objs[j, 0] - cue[0], objs[j, 1] - cue[1])[:, None]
        ai, bi = np.repeat(np.arange(ang.size), j.size), np.tile(np.arange(j.size), ang.size)
        c, s = np.cos(ang[ai]), np.sin(ang[ai])
        d = np.stack((c * u[bi, 0] - s * u[bi, 1], s * u[bi, 0] + c * u[bi, 1]), 1)
        n = len(d)
        rel = objs - cue
        s_b = -(rel[None] * d[:, None]).sum(-1)
        lat2 = (rel * rel).sum(-1)[None] - s_b ** 2
        ok = ~(alive[None] & (s_b > 0) & (s_b <= P['corridor_m']) & (lat2 < (R + P['corridor_extra_m']) ** 2)).any(-1)
        ok &= (self.min_elevation_deg(exit_distance(np.broadcast_to(cue, d.shape), -d, self.a, self.b))
               <= P['elev_limit_deg'])
        C, O = np.broadcast_to(cue, (n, 2)), np.broadcast_to(objs, (n,) + objs.shape)
        val = np.broadcast_to(alive, (n, len(alive))).copy()
        val[np.arange(n), j[bi]] = False
        for v in self.fallback_speeds():
            k1, i1, p1, v1, w1 = self.trace(C, d * v, O, np.broadcast_to(alive, (n, len(alive))), slide=True)
            ok &= (k1 == BALL) & (i1 == j[bi])
            nrm = objs[j[bi]] - p1
            nrm /= np.maximum(np.hypot(nrm[:, 0], nrm[:, 1]), 1e-12)[:, None]
            vo = ((1 + P['e_ball']) / 2 * np.maximum((v1 * nrm).sum(-1), 0.))[:, None] * nrm
            ok &= self.trace(p1, 5. / 7. * (v1 - vo) + 2. / 7. * w1, O, val)[0] != POCKET
            ok &= self.trace(C, d * v, O, val, slide=True)[0] != POCKET
        order = np.lexsort((j[bi], np.abs(ang[ai])))
        order = order[ok[order]][:k]
        return [(np.array(cue, float), int(j[bi[o]]), d[o].copy(), int(100 * j[bi[o]] + ai[o])) for o in order]

    # ball model
    def trace(self, p, v, obst, valid, slide=False, max_events=16, roll=None, rn_mult=None, count=False):
        """One ball from p with velocity v (B, 2) among resting balls obst (B, M, 2) (valid (B, M)) until it stops,
        enters a pocket or meets a ball. slide (bool or (B,)): it starts without spin. roll (rn, rt) replaces
        cushion_roll by a spin-free return, rn times rn_mult (B,) when given. Returns kind (B,) STOP / POCKET / BALL,
        index (B,) (pocket or ball, else -1), pos, vel and spin (B, 2) there, and with count the cushion events (B,)."""
        P = self.P
        p, v = np.array(p, float), np.array(v, float)
        B = len(p)
        sl = np.broadcast_to(np.asarray(slide, bool), (B,)).copy()
        spin = np.where(sl[:, None], 0., v)
        kind, index = np.zeros(B, int), np.full(B, -1)
        ncush = np.zeros(B, int)
        act = np.arange(B)
        four_r2 = (2 * self.R) ** 2
        lim = np.array((self.X, self.Y))
        a0, a1, kt = P['cushion_roll']
        for _ in range(max_events):
            if act.size == 0:
                break
            pa, va, sa = p[act], v[act], sl[act]
            rows = np.arange(act.size)
            s = np.hypot(va[:, 0], va[:, 1])
            moving = s > 1e-12
            d = va / np.where(moving, s, 1.)[:, None]
            L = leg_length(s, sa, P)
            with np.errstate(divide='ignore', invalid='ignore'):
                tc = np.where(d > 0, (lim - pa) / d, np.where(d < 0, (-lim - pa) / d, np.inf))
            tc = np.maximum(tc, 0.)
            ax = tc.argmin(1)
            tc = tc[rows, ax]
            tp, kp = ray_boxes(pa, d, self.cut)
            w = obst[act] - pa[:, None]
            proj = (w * d[:, None]).sum(-1)
            perp2 = (w * w).sum(-1) - proj * proj
            hit = valid[act] & (proj > 0) & (perp2 < four_r2)
            tb = np.where(hit, np.maximum(proj - np.sqrt(np.maximum(four_r2 - perp2, 0.)), 0.), np.inf)
            jb = tb.argmin(1)
            tb = tb[rows, jb]
            e_p = moving & (tp <= tb) & (tp <= tc) & (tp <= L)
            e_b = moving & ~e_p & (tb <= tc) & (tb <= L)
            e_c = moving & ~e_p & ~e_b & (tc < L)
            t = np.where(moving, np.where(e_p, tp, np.where(e_b, tb, np.where(e_c, tc, L))), 0.)
            pn = pa + d * t[:, None]
            u = leg_speed(s, t, sa, P)
            kap = leg_spin(s, u, sa)
            vn = d * u[:, None]
            wn = vn * kap[:, None]
            r = np.nonzero(e_c)[0]
            if roll is None:
                vn[r, ax[r]] *= -(a0 - a1 * kap[r])
                vn[r, 1 - ax[r]] *= kt
            else:
                vn[r, ax[r]] *= -float(roll[0]) * (1. if rn_mult is None else rn_mult[act[r]])
                vn[r, 1 - ax[r]] *= float(roll[1])
            wn[r] = vn[r]
            ncush[act[r]] += 1
            stop = ~(e_p | e_b | e_c)
            vn[stop] = 0.
            wn[stop] = 0.
            p[act], v[act], spin[act] = pn, vn, wn
            sl[act[e_c]] = False
            kind[act[e_p]], index[act[e_p]] = POCKET, kp[e_p]
            kind[act[e_b]], index[act[e_b]] = BALL, jb[e_b]
            act = act[e_c]
        v[act] = 0.
        spin[act] = 0.
        return (kind, index, p, v, spin, ncush) if count else (kind, index, p, v, spin)

    # scoring
    def score_rays(self, cue, dirs, speeds, objs, valid, target, rn_mult=None, legal=False, rests=False):
        """Outcomes (B,) of strokes from cue (B, 2) along unit dirs (B, 2) at speeds (B,) among objs (B, M, 2), valid
        (B, M), calling ball target (B,): success and the code (0 success, 1 first ball not the target, 2 object not
        potted (legal: no cushion and no pocket), 3 scratch, 4 cue ball left within leave_cushion_m of a cushion line).
        The cue ball is followed through up to leave_ball_follow more contacts. rests adds the object's end kind, its
        end and the cue ball's end."""
        P = self.P
        B = len(cue)
        k1, i1, p1, v1, w1 = self.trace(cue, dirs * speeds[:, None], objs, valid, slide=True)
        code = np.where((k1 == BALL) & (i1 == target), 0, 1)
        h = np.nonzero(code == 0)[0]
        k2_all, p2_all, p3_all = np.full(B, -1), np.full((B, 2), np.nan), np.full((B, 2), np.nan)
        if h.size:
            O = objs[h, target[h]]
            nrm = O - p1[h]
            nrm /= np.hypot(nrm[:, 0], nrm[:, 1])[:, None]
            vo = ((1 + P['e_ball']) / 2 * np.maximum((v1[h] * nrm).sum(-1), 0.))[:, None] * nrm
            val = valid[h].copy()
            val[np.arange(h.size), target[h]] = False
            orl = dict(roll=P['bank_roll'], rn_mult=None if rn_mult is None else rn_mult[h]) if P.get('bank') else {}
            k2, _, p2, _, _, c2 = self.trace(O, vo, objs[h], val, slide=True, count=True, **orl)
            u3 = 5. / 7. * (v1[h] - vo) + 2. / 7. * w1[h]
            if P.get('cue_travel_gain'):
                gain = np.asarray(P['cue_travel_gain'], float)
                u3 = u3 * np.sqrt(np.interp(speeds[h], gain[:, 0], gain[:, 1]))[:, None]
            k3, i3, p3, v3, w3, c3 = self.trace(p1[h], u3, objs[h], val, count=True)
            left = val.any(1)
            gone = val.copy()
            for _ in range(int(P['leave_ball_follow'])):
                g = np.nonzero(k3 == BALL)[0]
                if g.size == 0:
                    break
                n2 = objs[h[g], i3[g]] - p3[g]
                n2 /= np.hypot(n2[:, 0], n2[:, 1])[:, None]
                vo2 = ((1 + P['e_ball']) / 2 * np.maximum((v3[g] * n2).sum(-1), 0.))[:, None] * n2
                gone[g, i3[g]] = False
                k3[g], i3[g], p3[g], v3[g], w3[g], cg = self.trace(p3[g], 5. / 7. * (v3[g] - vo2) + 2. / 7. * w3[g],
                                                                   objs[h[g]], gone[g], count=True)
                c3[g] += cg
            frozen = (((k3 == STOP) & (self.leave(p3) < P['leave_cushion_m'])) | (bool(P['leave_ball_fails']) & (k3 == BALL))) \
                & left
            if legal:
                fair = (k2 == POCKET) | (c2 > 0) | (c3 > 0)
                code[h] = np.where(k3 == POCKET, 3, np.where(~fair, 2, np.where(frozen, 4, 0)))
            else:
                code[h] = np.where(k2 != POCKET, 2, np.where(k3 == POCKET, 3, np.where(frozen, 4, 0)))
            k2_all[h], p2_all[h], p3_all[h] = k2, p2, p3
        if rests:
            return code == 0, code, k2_all, p2_all, p3_all
        return code == 0, code

    def _rays(self, jobs, draws, cand, spd):
        """Rays for jobs: cand[j] (n_j,) candidate indices and spd[j] (n_j,) speeds crossed with draws[j] (S_j each)."""
        cue, dirs, speeds, objs, valid, target, rn = [], [], [], [], [], [], []
        for job, dr, c, v in zip(jobs, draws, cand, spd):
            daz, dv = dr[0], dr[1]
            rn.append(np.tile(dr[2], c.size) if len(dr) > 2 else np.ones(c.size * daz.size))
            psi = np.arctan2(job['dir'][c, 1], job['dir'][c, 0])
            ang = (psi[:, None] + daz[None]).ravel()
            m = ang.size
            cue.append(np.broadcast_to(job['cue'], (m, 2)))
            dirs.append(np.stack((np.cos(ang), np.sin(ang)), 1))
            speeds.append(np.maximum((v[:, None] + dv[None]).ravel(), .01))
            objs.append(np.broadcast_to(job['objs'], (m,) + job['objs'].shape))
            valid.append(np.broadcast_to(job['alive'], (m, len(job['alive']))))
            target.append(np.repeat(job['target'][c], daz.size))
        return [np.concatenate(x) for x in (cue, dirs, speeds, objs, valid, target, rn)]

    def _draws(self, rng, n, cfg):
        """draw_errors' azimuth and speed offsets, and with bank the cushion's normal factors (n,)."""
        d = draw_errors(rng, n, cfg, self.P)[:2]
        if self.P.get('bank'):
            d = d + (np.exp(float(self.P['bank_roll_sd']) * rng.standard_normal(n)),)
        return d

    def mc_choose(self, cfg, jobs, rngs):
        """Per job (dict cue, objs, alive, target (n,), dir (n, 2), analytic (n,), optional speed_ok (n, len(speeds_mps))
        and bias (n,)): the best (candidate, speed) on mc_samples common draws (ties: higher analytic estimate, then
        slower), and its success re-scored on rescore_samples fresh draws."""
        P = self.P
        S, V = P['mc_samples'], np.array(P['speeds_mps'], float)
        nv = len(V)
        draws = [self._draws(rng, S, cfg) for rng in rngs]
        cand = [np.repeat(np.arange(len(j['target'])), nv) for j in jobs]
        spd = [np.tile(V, len(j['target'])) for j in jobs]
        ok = self.score_rays(*self._rays(jobs, draws, cand, spd))[0]
        out, at = [], 0
        for job in jobs:
            n = len(job['target'])
            pm = ok[at:at + n * nv * S].reshape(n, nv, S).mean(-1)
            at += n * nv * S
            key = pm + 1e-4 * job['analytic'][:, None] - 1e-6 * np.arange(nv)[None]
            if job.get('bias') is not None:
                key = key + np.asarray(job['bias'], float)[:, None]
            if job.get('speed_ok') is not None:
                key = np.where(job['speed_ok'], key, -np.inf)
            c, v = np.unravel_index(int(key.argmax()), key.shape)
            out.append(dict(best=int(c), speed_index=int(v), speed=float(V[v]), p=pm, p_select=float(pm[c, v])))
        R = P['rescore_samples']
        draws = [self._draws(rng, R, cfg) for rng in rngs]
        ok, code = self.score_rays(*self._rays(jobs, draws, [np.array([o['best']]) for o in out],
                                               [np.array([o['speed']]) for o in out]))
        for j, o in enumerate(out):
            o['p_rescore'] = float(ok[j * R:(j + 1) * R].mean())
            o['rescore_codes'] = np.bincount(code[j * R:(j + 1) * R], minlength=5).tolist()
        return out
