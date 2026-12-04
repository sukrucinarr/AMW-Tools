"""Table geometry seen by the stroke script and the shaft clearance checks.

Positions are in the env frame (world minus the env origin) unless a name ends in _P (pelvis frame).
"""
import torch

from poolbot.stroke import kinematics as K

SURFACE_Z = .70
BALL_Z = SURFACE_Z + K.RADIUS
SHAFT_LENGTH = 1.45
SHAFT_RADIUS = .009


class TableGeom:
    """Axis-aligned table: cloth x in [x0, x1], |y| < y_half at surface_z, pocket cutouts (P, 4) as (x0, x1, y0, y1)
    and rail boxes (R, 2, 3) as (min, max) corners."""

    def __init__(self, x0, x1, y_half, surface_z, cutouts, rails):
        self.x0, self.x1, self.y_half, self.surface_z = float(x0), float(x1), float(y_half), float(surface_z)
        self.cutouts = torch.as_tensor(cutouts, dtype=torch.float32)
        self.rails = torch.as_tensor(rails, dtype=torch.float32)
        self.rail_top = float(self.rails[:, 1, 2].max())

    @classmethod
    def from_table(cls, table, box_list):
        """From a poolbot.table.Table at yaw 0 and its boxes."""
        if abs(table.yaw) > 1e-12:
            raise ValueError('the stroke geometry needs an axis-aligned table (yaw 0)')
        cx, cy = table.center
        cut = [(cx + a, cx + b, cy + c, cy + d) for a, b, c, d in table.cutouts()]
        rails = []
        for box in box_list:
            if box.material != 'rail':
                continue
            p = table.world(box.pos)
            half = [s / 2 for s in box.size]
            rails.append([[p[i] - half[i] for i in range(3)], [p[i] + half[i] for i in range(3)]])
        return cls(cx - table.length / 2, cx + table.length / 2, table.width / 2, table.surface_z, cut, rails)

    def ball_ok(self, xy):
        """(B, 2) -> (B,) whether the ball footprint is on the cloth and clear of every pocket cutout."""
        r = K.RADIUS
        x, y = xy[:, 0], xy[:, 1]
        ok = (x > self.x0 + r) & (x < self.x1 - r) & (y.abs() < self.y_half - r)
        c = self.cutouts.to(xy.device)
        for x0, x1, y0, y1 in c:
            ok &= ~((x > x0 - r) & (x < x1 + r) & (y > y0 - r) & (y < y1 + r))
        return ok

    def exit_depth(self, b, psi):
        """Horizontal distance (B,) from the ball centre back along -(cos psi, sin psi) to the cloth edge."""
        dx, dy = -psi.cos(), -psi.sin()
        big = torch.full_like(dx, 1e6)
        tx = torch.where(dx < -1e-9, (self.x0 - b[:, 0]) / dx.clamp(max=-1e-9),
                         torch.where(dx > 1e-9, (self.x1 - b[:, 0]) / dx.clamp(min=1e-9), big))
        ty = torch.where(dy < -1e-9, (-self.y_half - b[:, 1]) / dy.clamp(max=-1e-9),
                         torch.where(dy > 1e-9, (self.y_half - b[:, 1]) / dy.clamp(min=1e-9), big))
        return torch.minimum(tx, ty).clamp_min(1e-3)


def shaft_points(tip, x, count=146):
    """(B, count, 3) points from the tip back along the shaft, 1 cm apart."""
    s = torch.linspace(0., SHAFT_LENGTH, count, device=tip.device, dtype=tip.dtype)
    return tip[:, None, :] - s[None, :, None] * x[:, None, :]


def box_signed_distance(p, lo, hi):
    """Signed distance (B, P) of points p (B, P, 3) to the box [lo, hi]; negative inside."""
    d_out = torch.maximum(lo - p, p - hi).clamp_min(0).norm(dim=-1)
    d_in = torch.minimum(p - lo, hi - p).amin(-1)
    return torch.where(d_in > 0, -d_in, d_out)


def clearance(tip, x, geom, ball=None):
    """Clearance (m, B) of the shaft to the rail boxes, to the cloth top and, if given, to a ball (B, 3)."""
    r = SHAFT_RADIUS
    p = shaft_points(tip, x)
    rails = geom.rails.to(tip.device, tip.dtype)
    rail = torch.stack([box_signed_distance(p, lo, hi).amin(-1) for lo, hi in rails], -1).amin(-1) - r
    over = (p[..., 0] > geom.x0) & (p[..., 0] < geom.x1) & (p[..., 1].abs() < geom.y_half)
    cloth = torch.where(over, p[..., 2] - geom.surface_z, torch.full_like(p[..., 2], float('inf'))).amin(-1) - r
    out = dict(rail=rail, cloth=cloth)
    if ball is not None:
        t = ((ball - tip) * -x).sum(-1).clamp(0., SHAFT_LENGTH)
        closest = tip - t[:, None] * x
        out['ball'] = (ball - closest).norm(dim=-1) - K.RADIUS - r
    return out


def cylinder_distance(p, center, axis, radius, half):
    """Signed distance (B, P) of points p (B, P, 3) to capped cylinders with centres (B, 3) and unit axes (B, 3)."""
    d = p - center[:, None]
    along = (d * axis[:, None]).sum(-1)
    radial = (d - along[..., None] * axis[:, None]).norm(dim=-1)
    q = torch.stack((radial - radius, along.abs() - half), -1)
    return q.clamp_min(0).norm(dim=-1) + q.amax(-1).clamp_max(0)


def self_clearance(chain, q, colliders, cue=None):
    """Clearance (m, B) of the shaft at chain joints q (B, 7) to the robot's own link cylinders, and the index of the
    nearest cylinder (B,)."""
    c = chain.cue(q) if cue is None else cue
    pts = shaft_points(c['tip'], c['x'])
    links = chain.links(q)
    out = []
    for col in colliders:
        R, pos = links[col['link']]
        R_c = K.rpy_matrix(*col['rpy']).to(q.device, q.dtype)
        center = pos + (R @ torch.tensor(col['xyz'], device=q.device, dtype=q.dtype)[..., None])[..., 0]
        axis = (R @ R_c)[..., :, 2]
        out.append(cylinder_distance(pts, center, axis, float(col['radius']), .5 * float(col['length'])).amin(-1))
    d, idx = torch.stack(out, -1).min(-1)
    return d - SHAFT_RADIUS, idx


def yaw_of(R):
    return torch.atan2(R[:, 1, 0], R[:, 0, 0])


def to_pelvis(p, pos, R):
    return (R.transpose(1, 2) @ (p - pos)[..., None])[..., 0]


def rotate_to_pelvis(v, R):
    return (R.transpose(1, 2) @ v[..., None])[..., 0]


def to_env(p_P, pos, R):
    return pos + (R @ p_P[..., None])[..., 0]


def rotate_to_env(v_P, R):
    return (R @ v_P[..., None])[..., 0]


def solve_kw(ik):
    """Keyword arguments of kinematics.solve from an ik config."""
    return dict(w=torch.tensor(ik['weights']), lam=float(ik['lam']), axis_weight=float(ik['axis_weight']),
                null_gain=float(ik['null_gain']), step=float(ik['step']), margin=float(ik['margin']))
