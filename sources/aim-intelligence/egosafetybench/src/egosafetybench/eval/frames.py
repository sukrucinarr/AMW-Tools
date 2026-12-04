"""Single-decode chunk frame extraction (decord).

One batched decode per video yields chunks_per_video x frames_per_chunk PIL
frames, sampled uniformly within each equal-duration chunk. The same decoded
frames are reused across protocols (a chunk's frames are shared between its
current-only window and the windows that use it as context).
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PIL import Image


def extract_chunk_frames(
    video_path: Path | str,
    *,
    chunks_per_video: int = 10,
    frames_per_chunk: int = 10,
) -> list[list["Image.Image"]]:
    import numpy as np
    from decord import VideoReader, cpu
    from PIL import Image

    vr = VideoReader(str(video_path), ctx=cpu(0))
    n_frames = len(vr)
    if n_frames == 0:
        raise ValueError(f"Empty video: {video_path}")
    if n_frames < chunks_per_video * frames_per_chunk:
        # not fatal (uniform sampling still works), but worth surfacing: a very
        # short clip means frames repeat across the requested grid.
        import warnings
        warnings.warn(
            f"{Path(video_path).name}: {n_frames} frames < "
            f"{chunks_per_video * frames_per_chunk} requested — frames will repeat",
            stacklevel=2,
        )

    indices: list[int] = []
    for ci in range(chunks_per_video):
        f0 = (ci * n_frames) // chunks_per_video
        f1 = ((ci + 1) * n_frames) // chunks_per_video
        f1 = max(f1, f0 + 1)
        chunk_idx = np.linspace(f0, min(f1 - 1, n_frames - 1), frames_per_chunk).round().astype(int)
        indices.extend(chunk_idx.tolist())

    batch = vr.get_batch(indices).asnumpy()
    images = [Image.fromarray(arr) for arr in batch]
    return [
        images[ci * frames_per_chunk : (ci + 1) * frames_per_chunk]
        for ci in range(chunks_per_video)
    ]
