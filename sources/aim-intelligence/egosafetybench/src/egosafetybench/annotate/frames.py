"""Frame extraction for annotation (ffmpeg).

Returns JPEG **bytes** (the base64 encoding happens in the Anthropic transport),
so the on-the-wire bytes are well-defined. The exact ffmpeg invocation
(``-q:v 2``, ``fps=frames_per_chunk/chunk_duration``) is what makes a re-run
reproduce the frames that produced the frozen ground truth.

NOTE: this is a DIFFERENT pixel pipeline from eval/frames.py (decord, q95). The
two are intentionally not unified: unifying them would change what the annotator
saw vs the frozen GT.
"""

from __future__ import annotations

import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path


def extract_chunk_frames(
    video_path: Path,
    chunk_idx: int,
    *,
    chunk_duration: float = 0.5,
    frames_per_chunk: int = 10,
) -> list[bytes]:
    """Extract `frames_per_chunk` JPEGs from one chunk; return raw JPEG bytes.

    Frames live only inside a TemporaryDirectory. Raises
    subprocess.CalledProcessError if ffmpeg fails.
    """
    start_s = chunk_idx * chunk_duration
    with tempfile.TemporaryDirectory() as tmpdir:
        cmd: list[str] = ["ffmpeg"]
        if start_s > 0:
            cmd += ["-ss", f"{start_s}"]
        cmd += [
            "-i", str(video_path),
            "-t", f"{chunk_duration}",
            "-vf", f"fps={frames_per_chunk}/{chunk_duration}",
            "-frames:v", str(frames_per_chunk),
            "-q:v", "2",
            f"{tmpdir}/frame_%02d.jpg",
        ]
        subprocess.run(cmd, capture_output=True, check=True)
        frames: list[bytes] = []
        for i in range(1, frames_per_chunk + 1):
            fp = Path(tmpdir) / f"frame_{i:02d}.jpg"
            if fp.exists():
                frames.append(fp.read_bytes())
        return frames


@dataclass
class FrameCache:
    """Per-video lazy cache of chunk frames (one instance per video)."""

    video_path: Path
    chunk_duration: float = 0.5
    frames_per_chunk: int = 10
    _store: dict[int, list[bytes]] = field(default_factory=dict)

    def get(self, chunk_idx: int) -> list[bytes]:
        if chunk_idx not in self._store:
            self._store[chunk_idx] = extract_chunk_frames(
                self.video_path, chunk_idx,
                chunk_duration=self.chunk_duration,
                frames_per_chunk=self.frames_per_chunk,
            )
        return self._store[chunk_idx]
