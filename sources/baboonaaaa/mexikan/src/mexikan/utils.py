"""Utility helpers used by the MexiKAN layer."""

from __future__ import annotations

import torch


def sparse_mask(in_dim: int, out_dim: int) -> torch.Tensor:
    """Build the sparse input-output mask used by KAN-style layers."""
    in_coord = torch.arange(in_dim) / in_dim + 1 / (2 * in_dim)
    out_coord = torch.arange(out_dim) / out_dim + 1 / (2 * out_dim)

    dist_mat = torch.abs(out_coord[:, None] - in_coord[None, :])
    in_nearest = torch.argmin(dist_mat, dim=0)
    in_connection = torch.stack([torch.arange(in_dim), in_nearest]).permute(1, 0)
    out_nearest = torch.argmin(dist_mat, dim=1)
    out_connection = torch.stack([out_nearest, torch.arange(out_dim)]).permute(1, 0)

    all_connection = torch.cat([in_connection, out_connection], dim=0)
    mask = torch.zeros(in_dim, out_dim)
    mask[all_connection[:, 0], all_connection[:, 1]] = 1.0
    return mask
