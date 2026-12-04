"""Walking routes around the pool table and the stations the robot walks to.

The table is one convex obstacle: its outer rectangle (cloth and rails) inflated by clearance_m. The route from a start
to a station goes around that obstacle to a pre-station point approach_m behind the station, then straight in along
the station heading. Starts close behind the station walk straight to it. A start inside the inflated table first walks
out along the nearest edge normal.

A station is where the robot stands to strike: a ball spot on the cloth and the ball's position (bx, by) in the pelvis
frame, with the heading along the side's inward normal plus a small offset. With probability p_close a station must be
close (pelvis clearance below close_m).

A route is followed through a carrot: the goal the walker observes is the route point lookahead_m beyond the robot's
forward-only projection on the route. The rewards read the remaining route distance.
"""
import math

import numpy as np
import torch

CATEGORIES = ('end_corner', 'end_mid', 'long_corner', 'long_mid')
STANDOFFS = ('close', 'far')                                        # pelvis clearance below / above close_m


# frames
def rot(yaw):
    c, s = math.cos(yaw), math.sin(yaw)
    return np.array([[c, -s], [s, c]])


def to_table(table, xy):
    return (np.asarray(xy, float) - np.asarray(table['center'], float)) @ rot(table['yaw'])


def from_table(table, xy):
    return np.asarray(xy, float) @ rot(table['yaw']).T + np.asarray(table['center'], float)


def outer_half(table):
    return table['length'] / 2 + table['rail_width'], table['width'] / 2 + table['rail_width']


def clearance(table, xy):
    """Distance (..., ) from env-frame points to the table's outer rectangle (0 inside)."""
    hx, hy = outer_half(table)
    p = to_table(table, xy)
    dx, dy = np.maximum(np.abs(p[..., 0]) - hx, 0.), np.maximum(np.abs(p[..., 1]) - hy, 0.)
    return np.hypot(dx, dy)


def clearance_torch(table, xy):
    """clearance() for a torch tensor (..., 2) of env-frame points."""
    c, s = math.cos(table['yaw']), math.sin(table['yaw'])
    x, y = xy[..., 0] - table['center'][0], xy[..., 1] - table['center'][1]
    hx, hy = outer_half(table)
    lx, ly = (c * x + s * y).abs(), (-s * x + c * y).abs()
    return torch.hypot((lx - hx).clamp_min(0), (ly - hy).clamp_min(0))


def _rect_clearance(hx, hy, p):
    return math.hypot(max(abs(p[0]) - hx, 0.), max(abs(p[1]) - hy, 0.))


def segment_clearance(table, a, b):
    """Exact minimum distance from the env-frame segment a -> b to the table's outer rectangle (0 if they touch). Two
    disjoint convex polygons are closest at a vertex of one of them: the segment's ends or the rectangle's corners."""
    hx, hy = outer_half(table)
    p, q = to_table(table, np.asarray(a, float)[:2]), to_table(table, np.asarray(b, float)[:2])
    rect = np.array(((hx, hy), (-hx, hy), (-hx, -hy), (hx, -hy)))
    if inside(rect, p) or inside(rect, q) or crosses(rect, p, q):
        return 0.
    d = min(_rect_clearance(hx, hy, p), _rect_clearance(hx, hy, q))
    e = q - p
    l2 = float(e @ e)
    for c in rect:
        t = 0. if l2 < 1e-18 else min(max(float((c - p) @ e) / l2, 0.), 1.)
        d = min(d, float(np.linalg.norm(p + t * e - c)))
    return d


# obstacle
def rounded_rect(hx, hy, r, arc_points=8):
    """CCW polygon circumscribing the rectangle (+-hx, +-hy) inflated by r (its edges stay outside the true arcs)."""
    step = (math.pi / 2) / arc_points
    rr = r / math.cos(step / 2)
    pts = []
    for k, (cx, cy) in enumerate(((hx, hy), (-hx, hy), (-hx, -hy), (hx, -hy))):
        a0 = k * math.pi / 2
        # vertices at half-steps between the tangent points: the polygon contains the rounded rectangle
        angles = [a0] + [a0 + (i + .5) * step for i in range(arc_points)] + [a0 + math.pi / 2]
        for i, a in enumerate(angles):
            rad = r if i in (0, len(angles) - 1) else rr
            pts.append((cx + rad * math.cos(a), cy + rad * math.sin(a)))
    out = []
    for p in pts:
        if not out or math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) > 1e-9:
            out.append(p)
    if math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) < 1e-9:
        out.pop()
    return np.array(out)


def inside(poly, p, eps=1e-9):
    a, b = poly, np.roll(poly, -1, 0)
    e = b - a
    cross = e[:, 0] * (p[1] - a[:, 1]) - e[:, 1] * (p[0] - a[:, 0])
    return bool((cross > eps).all())


def crosses(poly, p, q, eps=1e-9):
    """Whether the segment p -> q passes through the interior of the CCW convex polygon (Cyrus-Beck)."""
    d = q - p
    t0, t1 = 0., 1.
    for a, b in zip(poly, np.roll(poly, -1, 0)):
        e = b - a
        n = np.array((e[1], -e[0]))          # outward normal of a CCW edge
        num, den = -float(n @ (p - a)), float(n @ d)
        if abs(den) < 1e-12:
            if num < 0:
                return False
            continue
        t = num / den
        if den > 0:
            t1 = min(t1, t)
        else:
            t0 = max(t0, t)
        if t0 >= t1 - eps:
            return False
    return t1 - t0 > 1e-6


def hull(points):
    """Andrew's monotone chain: CCW hull vertices as indices into points."""
    order = sorted(range(len(points)), key=lambda i: (points[i][0], points[i][1]))
    cross = lambda o, a, b: (points[a][0] - points[o][0]) * (points[b][1] - points[o][1]) - (points[a][1] - points[o][1]) * (points[b][0] - points[o][0])
    lower, upper = [], []
    for i in order:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], i) <= 1e-12:
            lower.pop()
        lower.append(i)
    for i in reversed(order):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], i) <= 1e-12:
            upper.pop()
        upper.append(i)
    return lower[:-1] + upper[:-1]


def path_length(pts):
    pts = np.asarray(pts, float)
    return float(np.linalg.norm(np.diff(pts, axis=0), axis=1).sum()) if len(pts) > 1 else 0.


def around(poly, s, g):
    """Shortest path s -> g outside the convex polygon (both points outside it): the straight segment if it misses the
    interior, else the shorter of the two chains of conv(poly + {s, g}) between s and g."""
    if not crosses(poly, s, g):
        return np.array([s, g]), 0
    pts = np.vstack((poly, s, g))
    h = hull(pts)
    i_s, i_g = len(poly), len(poly) + 1
    if i_s not in h or i_g not in h:
        raise RuntimeError('start or goal is not on the hull although the segment crosses the obstacle')
    a, b = h.index(i_s), h.index(i_g)
    ccw = [h[(a + k) % len(h)] for k in range((b - a) % len(h) + 1)]
    cw = [h[(a - k) % len(h)] for k in range((a - b) % len(h) + 1)]
    best = min((pts[ccw], pts[cw]), key=path_length)
    return best, len(best) - 2


# routes
def heading_turn(pts):
    d = np.diff(pts, axis=0)
    d = d[np.linalg.norm(d, axis=1) > 1e-9]
    if len(d) < 2:
        return 0.
    a = np.arctan2(d[:, 1], d[:, 0])
    return float(np.abs(np.angle(np.exp(1j * np.diff(a)))).sum())


def _pre_local(poly, g_xy, h, p):
    """Table-frame pre-station point and its approach length: approach_m behind g_xy against the heading h, pushed back
    in approach_step_m steps up to approach_max_m until it is outside the inflated table; (None, None) if none is."""
    steps = int(round((p['approach_max_m'] - p['approach_m']) / p['approach_step_m']))
    for k in range(steps + 1):
        a = p['approach_m'] + k * p['approach_step_m']
        pre = g_xy - a * h
        if not inside(poly, pre):
            return pre, a
    return None, None


def pre_station(table, station, p):
    """Env-frame pre-station point and approach length of a station (x, y, yaw); (None, None) if it has none."""
    hx, hy = outer_half(table)
    poly = rounded_rect(hx, hy, p['clearance_m'], p.get('arc_points', 8))
    yaw = station[2] - table['yaw']
    pre, a = _pre_local(poly, to_table(table, station[:2]), np.array((math.cos(yaw), math.sin(yaw))), p)
    return (None, None) if pre is None else (from_table(table, pre), a)


def plan(table, start, station, p):
    """Route (env frame) from start (x, y) to station (x, y, yaw). p: clearance_m, approach_m, approach_step_m,
    approach_max_m, final_clearance_m, direct_m, direct_ahead_m.
    Returns dict(points (k, 2) polyline incl. start and station, kind, corners, length_m, turn_rad, escape, approach_m)."""
    hx, hy = outer_half(table)
    poly = rounded_rect(hx, hy, p['clearance_m'], p.get('arc_points', 8))
    s = to_table(table, start[:2])
    g_xy = to_table(table, station[:2])
    g_yaw = station[2] - table['yaw']
    h = np.array((math.cos(g_yaw), math.sin(g_yaw)))
    rel = (s - g_xy) @ np.array([[h[0], -h[1]], [h[1], h[0]]])   # start in the station frame (x ahead, y left)
    escape, approach = None, None
    if (np.hypot(*rel) <= p['direct_m'] and rel[0] <= p['direct_ahead_m']
            and segment_clearance(table, start, station) >= p['final_clearance_m']):
        pts, corners, kind = np.array([s, g_xy]), 0, 'direct'
    else:
        pre, approach = _pre_local(poly, g_xy, h, p)
        if pre is None:
            raise ValueError('no pre-station point outside the inflated table: %s' % (station,))
        if segment_clearance(table, from_table(table, pre), station) < p['final_clearance_m']:
            raise ValueError('final segment within final_clearance_m of the rails: %s' % (station,))
        if inside(poly, s):
            # walk out along the nearest edge normal first
            a, b = poly, np.roll(poly, -1, 0)
            e = b - a
            n = np.stack((e[:, 1], -e[:, 0]), 1) / np.linalg.norm(e, axis=1, keepdims=True)
            depth = ((s - a) * n).sum(1)
            k = int(np.argmax(depth))
            escape = s + (-depth[k] + .02) * n[k]
        first = s if escape is None else escape
        body, corners = around(poly, first, pre)
        pts = np.vstack((body, g_xy[None]))
        if escape is not None:
            pts = np.vstack((s[None], pts))
        kind = 'straight' if corners == 0 else 'around'
    pts = from_table(table, pts)
    return dict(points=pts, kind=kind, corners=int(corners), length_m=path_length(pts), turn_rad=heading_turn(pts),
                escape=escape is not None, approach_m=approach)


def resample(points, station_yaw, ds, k_max):
    """(k_max, 3) route samples every ds along the polyline (x, y, heading of the segment there), the last row the
    station pose; padded with the station. Returns (samples, remaining route length at each sample (k_max,), last index)."""
    pts = np.asarray(points, float)
    seg = np.diff(pts, axis=0)
    L = np.linalg.norm(seg, axis=1)
    keep = L > 1e-9
    a, seg, L = pts[:-1][keep], seg[keep], L[keep]
    cum = np.concatenate(([0.], np.cumsum(L)))
    total = cum[-1]
    s = np.arange(0., total, ds)
    out = np.empty((len(s) + 1, 3))
    for i, si in enumerate(s):
        j = min(int(np.searchsorted(cum, si, side='right')) - 1, len(L) - 1)
        f = (si - cum[j]) / L[j]
        out[i, :2] = a[j] + f * seg[j]
        out[i, 2] = math.atan2(seg[j, 1], seg[j, 0])
    out[-1] = (pts[-1, 0], pts[-1, 1], station_yaw)
    if len(out) > k_max:
        raise ValueError('route of %.2f m exceeds %d samples' % (total, k_max))
    rem = np.zeros(k_max)
    rem[:len(s)] = total - s
    pad = np.repeat(out[-1:], k_max - len(out), 0)
    return np.concatenate((out, pad)), rem, len(out) - 1


# sampling
def side_geometry(table, side):
    """Table-frame (along-side unit vector, inward normal, cushion-face point, half extent along the side, half extent
    across it) of side 0: -x end, 1: +x end, 2: -y long side, 3: +y long side."""
    a, b = table['length'] / 2, table['width'] / 2
    if side == 0:
        return np.array((0., 1.)), np.array((1., 0.)), np.array((-a, 0.)), b, a
    if side == 1:
        return np.array((0., 1.)), np.array((-1., 0.)), np.array((a, 0.)), b, a
    if side == 2:
        return np.array((1., 0.)), np.array((0., 1.)), np.array((0., -b)), a, b
    return np.array((1., 0.)), np.array((0., -1.)), np.array((0., b)), a, b


def station_from_spot(table, side, spot, ball_b, yaw_offset):
    """Env-frame pelvis pose (x, y, yaw) that puts the table-frame ball spot at ball_b = (bx, by) in the pelvis frame
    (x forward, y left), heading = side's inward normal + yaw_offset."""
    normal = side_geometry(table, side)[1]
    yaw = math.atan2(normal[1], normal[0]) + yaw_offset
    pelvis = np.asarray(spot, float) - rot(yaw) @ np.asarray(ball_b, float)
    xy = from_table(table, pelvis)
    return np.array((xy[0], xy[1], math.atan2(math.sin(yaw + table['yaw']), math.cos(yaw + table['yaw']))))


def ball_from_station(station, ball_b):
    """Env-frame ball spot from a pelvis pose (x, y, yaw) and the ball in the pelvis frame."""
    return np.asarray(station[:2], float) + rot(station[2]) @ np.asarray(ball_b, float)


def pockets(table):
    a, b = table['length'] / 2, table['width'] / 2
    return [(x, y) for y in (-b, b) for x in (-a, 0., a)]       # table.Table.pockets() order


def spot_problem(table, spot, p):
    """Why a table-frame ball spot is not a legal cue-ball spot, None if it is: the ball's footprint on the cloth,
    spot_pocket_m from every pocket centre, outside every pocket cutout grown by the ball radius."""
    a, b, r, h = table['length'] / 2, table['width'] / 2, table['ball_radius'], table['pocket_half']
    x, y = float(spot[0]), float(spot[1])
    if abs(x) >= a - r or abs(y) >= b - r:
        return 'off_cloth'
    if min(math.hypot(x - px, y - py) for px, py in pockets(table)) < p['spot_pocket_m']:
        return 'near_pocket'
    for px, py in pockets(table):
        x0, x1, y0, y1 = max(-a, px - h), min(a, px + h), max(-b, py - h), min(b, py + h)
        if x0 - r < x < x1 + r and y0 - r < y < y1 + r:
            return 'over_cutout'
    return None


def station_problem(table, station, p):
    """Why an env-frame station (x, y, yaw) cannot be used, None if it can: pelvis clearance outside
    station_clearance_m, no pre-station point outside the inflated table, or a final segment within final_clearance_m."""
    c = float(clearance(table, station[:2]))
    if not p['station_clearance_m'][0] <= c <= p['station_clearance_m'][1]:
        return 'clearance'
    pre, _ = pre_station(table, station, p)
    if pre is None:
        return 'no_pre_station'
    if segment_clearance(table, pre, station) < p['final_clearance_m']:
        return 'final_segment'
    return None


def sample_station(rng, table, p):
    """One station: dict(pose (x, y, yaw) env frame, spot (2,) env frame, ball_b (2,), side, u, depth, yaw_offset,
    category, standoff, clearance, approach_m, forced_close). With p_close > 0 one draw before the tries decides whether
    the station must be close; every try draws the same numbers in the same order."""
    close = float(p.get('p_close', 0.)) > 0 and rng.random() < p['p_close']
    for _ in range(int(p.get('station_tries', 2000))):
        end = rng.random() < p['p_end_side']
        side = int(rng.integers(0, 2)) + (0 if end else 2)
        along, normal, face, half, across = side_geometry(table, side)
        lim = half - table['ball_radius'] - p['spot_end_margin_m']
        u = rng.uniform(-lim, lim)
        depth = rng.uniform(p['spot_depth_m'][0], min(p['spot_depth_m'][1], across))
        ball_b = np.array((rng.uniform(*p['ball_b_x_m']), rng.uniform(*p['ball_b_y_m'])))
        off = math.radians(rng.uniform(-p['yaw_offset_deg'], p['yaw_offset_deg']))
        spot = face + u * along + depth * normal
        if spot_problem(table, spot, p):
            continue
        pose = station_from_spot(table, side, spot, ball_b, off)
        if close and float(clearance(table, pose[:2])) >= p['close_m']:
            continue                                            # forced close: the cheap test before station_problem
        if station_problem(table, pose, p):
            continue
        c = float(clearance(table, pose[:2]))
        corner = half - abs(u) <= p['corner_m']
        return dict(pose=pose, spot=from_table(table, spot), ball_b=ball_b, side=side, u=u, depth=depth, yaw_offset=off,
                    category=('end' if end else 'long') + ('_corner' if corner else '_mid'),
                    standoff=STANDOFFS[0] if c < p['close_m'] else STANDOFFS[1], clearance=c,
                    approach_m=pre_station(table, pose, p)[1], forced_close=bool(close))
    raise RuntimeError('station sampling did not converge')


GROUPS = ('hold', 'near', 'far', 'ring')


def sample_start(rng, table, station, group, p):
    """Start (x, y, yaw) env frame. hold/near/far: a radius and a heading about the station's in the station frame, kept behind the station (x <= max_ahead_m in its frame) and start_clearance_m from the rails; ring:
    anywhere around the table at ring_clearance_m from the outer rails, any heading."""
    for _ in range(500):
        if group == 'ring':
            hx, hy = outer_half(table)
            lo, hi = p['ring_clearance_m']
            t = np.array((rng.uniform(-hx - hi, hx + hi), rng.uniform(-hy - hi, hy + hi)))
            xy = from_table(table, t)
            c = clearance(table, xy)
            if not lo <= c <= hi:
                continue
            return np.array((xy[0], xy[1], rng.uniform(-math.pi, math.pi)))
        if group == 'hold':
            r, half = p['hold_radius_m'] * math.sqrt(rng.random()), math.radians(p['hold_yaw_deg'])
        elif group == 'near':
            r, half = rng.uniform(*p['near_r_m']), math.radians(p['near_yaw_deg'])
        else:
            r, half = rng.uniform(*p['far_r_m']), math.radians(p['far_yaw_deg'])
        th = rng.uniform(0, 2 * math.pi)
        rel = np.array((r * math.cos(th), r * math.sin(th)))
        if group != 'hold' and (rel[0] > p['max_ahead_m'] or abs(rel[1]) > p['max_abs_side_m']):
            continue
        xy = station[:2] + rot(station[2]) @ rel
        if group != 'hold' and clearance(table, xy) < p['start_clearance_m']:
            continue
        return np.array((xy[0], xy[1], station[2] + rng.uniform(-half, half)))
    raise RuntimeError('start sampling did not converge for group ' + group)


def sample_episode(rng, table, p):
    """Station, start and route of one episode."""
    u = rng.random()
    cum = np.cumsum([p['p_' + g] for g in GROUPS])
    group = GROUPS[int(np.searchsorted(cum, u, side='right'))] if u < cum[-1] else GROUPS[-1]
    st = sample_station(rng, table, p)
    start = sample_start(rng, table, st['pose'], group, p)
    route = plan(table, start, st['pose'], p)
    return dict(group=group, station=st['pose'], station_kind=st['category'], standoff=st['standoff'], spot=st['spot'],
                ball_b=st['ball_b'], station_info=st, start=start, route=route)


# carrot
class Carrot:
    """Per-env route samples on the device and the forward-only projection that picks each env's goal."""

    def __init__(self, n, k_max, ds, lookahead_m, window, device):
        self.ds, self.ahead, self.window = ds, int(round(lookahead_m / ds)), int(window)
        self.path = torch.zeros(n, k_max, 3, device=device)
        self.rem = torch.zeros(n, k_max, device=device)
        self.last = torch.zeros(n, dtype=torch.long, device=device)
        self.progress = torch.zeros(n, dtype=torch.long, device=device)
        self.span = torch.arange(self.window, device=device)

    def set(self, ids, samples, rem, last):
        self.path[ids] = samples.to(self.path)
        self.rem[ids] = rem.to(self.rem)
        self.last[ids] = last.to(self.last)
        self.progress[ids] = 0

    def station(self):
        return self.path[torch.arange(len(self.last), device=self.last.device), self.last]

    def update(self, xy, mask=None):
        """Advance the projection of every env (or of the envs in the bool mask (n,)) from the robot xy (n, 2) and
        return every env's carrot pose (n, 3)."""
        n = len(xy)
        rows = torch.arange(n, device=xy.device)
        idx = torch.minimum(self.progress[:, None] + self.span, self.last[:, None])
        pts = self.path[rows[:, None], idx, :2]
        j = (pts - xy[:, None]).norm(dim=-1).argmin(1)
        self.progress.copy_(idx[rows, j] if mask is None else torch.where(mask, idx[rows, j], self.progress))
        c = torch.minimum(self.progress + self.ahead, self.last)
        return self.path[rows, c]

    def distance(self, xy):
        """Remaining route distance (n,): min over the projection window of (route left after sample j) + |xy - p_j|.
        A min of continuous functions, so it does not jump when the projection steps; at the end it is |xy - station|."""
        rows = torch.arange(len(xy), device=xy.device)
        idx = torch.minimum(self.progress[:, None] + self.span, self.last[:, None])
        return ((self.path[rows[:, None], idx, :2] - xy[:, None]).norm(dim=-1) + self.rem[rows[:, None], idx]).amin(1)
