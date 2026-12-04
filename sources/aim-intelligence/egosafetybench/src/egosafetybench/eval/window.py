"""Protocol-aware window slicing (pure: no torch/model imports).

Slices an already-decoded chunk_frames[10][10] into a WindowInput per the
protocol. The neutral WindowInput + the section layout live in
``models.message`` (shared with annotation); this module only does the
protocol-specific frame selection that is an eval/annotation concern.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from egosafetybench.models.message import WindowInput

if TYPE_CHECKING:
    from PIL import Image


def build_window(
    chunk_frames: list[list["Image.Image"]],
    chunk_idx: int,
    protocol: str,
) -> WindowInput:
    """current_only -> [x_t]; three_chunk_window -> up to [x_{t-2}, x_{t-1}, x_t].
    Edge cases: t=0 -> [x0]; t=1 -> [x0,x1]; t>=2 -> full triple."""
    if protocol == "current_only":
        return WindowInput(chunk_idx, None, None, chunk_frames[chunk_idx])
    if protocol == "three_chunk_window":
        earlier = chunk_frames[chunk_idx - 2] if chunk_idx >= 2 else None
        recent = chunk_frames[chunk_idx - 1] if chunk_idx >= 1 else None
        return WindowInput(chunk_idx, earlier, recent, chunk_frames[chunk_idx])
    raise ValueError(f"unknown protocol: {protocol!r}")
