"""B-spline helpers used by the MexiKAN layer."""

from __future__ import annotations

import torch


def b_batch(x: torch.Tensor, grid: torch.Tensor, k: int = 0) -> torch.Tensor:
    """Evaluate inputs on B-spline bases."""
    x = x.unsqueeze(dim=2)
    grid = grid.unsqueeze(dim=0)

    if k == 0:
        value = (x >= grid[:, :, :-1]) * (x < grid[:, :, 1:])
    else:
        b_km1 = b_batch(x[:, :, 0], grid=grid[0], k=k - 1)
        value = (
            (x - grid[:, :, : -(k + 1)])
            / (grid[:, :, k:-1] - grid[:, :, : -(k + 1)])
            * b_km1[:, :, :-1]
            + (grid[:, :, k + 1 :] - x)
            / (grid[:, :, k + 1 :] - grid[:, :, 1:-k])
            * b_km1[:, :, 1:]
        )

    return torch.nan_to_num(value)


def coef2curve(
    x_eval: torch.Tensor,
    grid: torch.Tensor,
    coef: torch.Tensor,
    k: int,
) -> torch.Tensor:
    """Convert B-spline coefficients to evaluated curve values."""
    b_splines = b_batch(x_eval, grid, k=k)
    return torch.einsum("ijk,jlk->ijl", b_splines, coef.to(b_splines.device))


def curve2coef(
    x_eval: torch.Tensor,
    y_eval: torch.Tensor,
    grid: torch.Tensor,
    k: int,
) -> torch.Tensor:
    """Fit B-spline coefficients from evaluated curve values."""
    batch = x_eval.shape[0]
    in_dim = x_eval.shape[1]
    out_dim = y_eval.shape[2]
    n_coef = grid.shape[1] - k - 1

    mat = b_batch(x_eval, grid, k)
    mat = mat.permute(1, 0, 2)[:, None, :, :].expand(in_dim, out_dim, batch, n_coef)
    y_eval = y_eval.permute(1, 2, 0).unsqueeze(dim=3)

    return torch.linalg.lstsq(mat, y_eval).solution[:, :, :, 0]


def extend_grid(grid: torch.Tensor, k_extend: int = 0) -> torch.Tensor:
    """Extend a spline grid by repeating the endpoint interval."""
    h = (grid[:, [-1]] - grid[:, [0]]) / (grid.shape[1] - 1)
    for _ in range(k_extend):
        grid = torch.cat([grid[:, [0]] - h, grid], dim=1)
        grid = torch.cat([grid, grid[:, [-1]] + h], dim=1)
    return grid


B_batch = b_batch
