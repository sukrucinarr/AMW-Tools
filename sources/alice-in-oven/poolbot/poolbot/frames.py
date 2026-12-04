"""Angle and frame helpers. Quaternions are (w, x, y, z)."""
import torch


def wrap(a):
    return torch.atan2(a.sin(), a.cos())


def yaw_of(quat):
    w, x, y, z = quat.unbind(-1)
    return torch.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))


def yaw_quat(yaw):
    """Quaternions (..., 4) of rotations by yaw about z."""
    return torch.stack((torch.cos(yaw / 2), torch.zeros_like(yaw), torch.zeros_like(yaw), torch.sin(yaw / 2)), -1)


def quat_mul(a, b):
    """Hamilton product of quaternions (..., 4)."""
    w1, v1, w2, v2 = a[..., :1], a[..., 1:], b[..., :1], b[..., 1:]
    return torch.cat((w1 * w2 - (v1 * v2).sum(-1, keepdim=True), w1 * v2 + w2 * v1 + torch.cross(v1, v2, dim=-1)), -1)


def rotate(q, v):
    """Rotate vectors v (..., 3) by quaternions q (..., 4)."""
    q = q / q.norm(dim=-1, keepdim=True).clamp_min(1e-12)
    t = 2 * torch.cross(q[..., 1:], v, dim=-1)
    return v + q[..., :1] * t + torch.cross(q[..., 1:], t, dim=-1)


def to_yaw_frame(xy, yaw):
    """Horizontal vectors (..., 2) expressed in the frame rotated by yaw."""
    c, s = yaw.cos(), yaw.sin()
    return torch.stack((c * xy[..., 0] + s * xy[..., 1], -s * xy[..., 0] + c * xy[..., 1]), -1)


def to_station_frame(xy, station):
    """Points (n, ..., 2) in each env's station frame (station (n, 3): x, y, yaw)."""
    shape = (len(xy),) + (1,) * (xy.dim() - 2)
    return to_yaw_frame(xy - station[:, :2].reshape(*shape, 2), station[:, 2].reshape(shape))
