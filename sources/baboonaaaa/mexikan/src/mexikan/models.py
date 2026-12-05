"""Model definitions for MexiKAN."""

from __future__ import annotations

from collections.abc import Sequence

import torch
from torch import nn

try:
    from .mexihat import KANLayer
except ImportError:  # pragma: no cover
    KANLayer = None  # type: ignore[assignment]


class KAN(nn.Module):
    """A feed-forward KAN network built from repeated KANLayer blocks."""

    def __init__(self, layer_sizes: Sequence[int], spline_order: int = 3) -> None:
        super().__init__()
        if KANLayer is None:
            raise ImportError(
                "KANLayer was not found. Put your mexihat.py file at "
                "src/mexikan/mexihat.py and make sure it defines KANLayer."
            )
        if len(layer_sizes) < 2:
            raise ValueError("layer_sizes must include at least input and output sizes.")

        self.layer_sizes = tuple(int(size) for size in layer_sizes)
        self.spline_order = int(spline_order)
        self.layers = nn.ModuleList(
            KANLayer(in_features, out_features, k=self.spline_order)
            for in_features, out_features in zip(self.layer_sizes[:-1], self.layer_sizes[1:])
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        for layer in self.layers:
            x = layer(x)
        return x
