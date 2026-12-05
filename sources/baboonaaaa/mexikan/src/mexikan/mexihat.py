"""Mexican-hat-wavelet KAN layer.

This module keeps only the functionality used by the MNIST training script:
initialization and forward inference/training. The adaptive-grid and pruning
utilities from the original KAN layer are intentionally omitted because they are
not used here and referenced stale attributes in this variant.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Optional, Union

import torch
from torch import nn
from torch.nn import functional as F

from .spline import coef2curve, curve2coef, extend_grid
from .utils import sparse_mask


class KANLayer(nn.Module):
    """KAN layer with spline, base activation, and Mexican-hat wavelet terms."""

    def __init__(
        self,
        in_dim: int = 3,
        out_dim: int = 2,
        num: int = 5,
        k: int = 3,
        noise_scale: float = 0.5,
        scale_base_mu: float = 0.0,
        scale_base_sigma: float = 1.0,
        scale_sp: float = 1.0,
        base_fun: Optional[nn.Module] = None,
        grid_range: Sequence[float] = (-1.0, 1.0),
        sp_trainable: bool = True,
        sb_trainable: bool = True,
        sparse_init: bool = False,
        device: Union[str, torch.device] = "cpu",
    ) -> None:
        super().__init__()
        self.in_dim = int(in_dim)
        self.out_dim = int(out_dim)
        self.num = int(num)
        self.k = int(k)
        self.base_fun = base_fun if base_fun is not None else nn.SiLU()

        grid = self._build_grid(grid_range)
        self.grid = nn.Parameter(grid, requires_grad=False)

        noise = self._build_noise(noise_scale)
        self.coef1 = nn.Parameter(
            curve2coef(self.grid[:, self.k : -self.k].permute(1, 0), noise, self.grid, self.k)
        )

        mask = (
            sparse_mask(self.in_dim, self.out_dim)
            if sparse_init
            else torch.ones(self.in_dim, self.out_dim)
        )
        self.mask = nn.Parameter(mask, requires_grad=False)

        scale = 1.0 / math.sqrt(self.in_dim)
        base_scale = (
            scale_base_mu * scale
            + scale_base_sigma * (torch.rand(self.in_dim, self.out_dim) * 2 - 1) * scale
        )
        self.scale_base = nn.Parameter(base_scale, requires_grad=sb_trainable)
        spline_scale = torch.ones(self.in_dim, self.out_dim) * scale_sp * scale * self.mask
        self.scale_sp = nn.Parameter(spline_scale, requires_grad=sp_trainable)

        self.log_scale = nn.Parameter(torch.zeros(self.out_dim, self.in_dim))
        self.translation = nn.Parameter(torch.zeros(self.out_dim, self.in_dim))
        self.wavelet_weights = nn.Parameter(0.01 * torch.randn(self.out_dim, self.in_dim))

        self.to(device)

    def _build_grid(self, grid_range: Sequence[float]) -> torch.Tensor:
        if len(grid_range) != 2:
            raise ValueError("grid_range must contain exactly two values.")

        grid = torch.linspace(float(grid_range[0]), float(grid_range[1]), steps=self.num + 1)
        grid = grid.unsqueeze(0).expand(self.in_dim, self.num + 1)
        return extend_grid(grid, k_extend=self.k)

    def _build_noise(self, noise_scale: float) -> torch.Tensor:
        noise = torch.rand(self.num + 1, self.in_dim, self.out_dim) - 0.5
        return noise * float(noise_scale) / self.num

    @staticmethod
    def mexican_hat(x: torch.Tensor) -> torch.Tensor:
        coefficient = 2.0 / (math.sqrt(3.0) * math.pi**0.25)
        return coefficient * (x.square() - 1.0) * torch.exp(-0.5 * x.square())

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        if x.ndim != 2:
            raise ValueError(f"Expected input with shape (batch, in_dim), got {tuple(x.shape)}.")
        if x.shape[1] != self.in_dim:
            raise ValueError(f"Expected input dimension {self.in_dim}, got {x.shape[1]}.")

        x_scaled = (x.unsqueeze(1) - self.translation.unsqueeze(0)) / (F.softplus(self.log_scale) + 1e-3)
        wavelet = self.mexican_hat(x_scaled)
        wavelet = wavelet * self.wavelet_weights.unsqueeze(0)
        wavelet = wavelet.permute(0, 2, 1)

        base = torch.tanh(self.base_fun(x))
        spline = coef2curve(x_eval=x, grid=self.grid, coef=self.coef1, k=self.k)
        spline = torch.tanh(spline)
        wavelet = torch.tanh(wavelet)

        y = self.scale_base.unsqueeze(0) * base.unsqueeze(2)
        y = y + self.scale_sp.unsqueeze(0) * spline
        y = y + wavelet
        y = self.mask.unsqueeze(0) * y
        return y.sum(dim=1)

    def extra_repr(self) -> str:
        return f"in_dim={self.in_dim}, out_dim={self.out_dim}, num={self.num}, k={self.k}"
