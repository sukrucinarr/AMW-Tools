"""Repair pass: re-annotate only the situational `unknown` chunks with a lenient
parser, so a strict-parse failure doesn't permanently drop a chunk from the GT.

VCM is never touched (controls stay hardcoded False; model-judged chunks keep
their VCM). Every chunk this pass rewrites is flagged ``repaired: True`` (and,
when the lenient parser had to MANUFACTURE the verdict as a last resort,
``repaired_coerced: True``) so reviewers can audit auto-derived labels rather
than have them silently baked into the GT.

Routed through the shared build_model layer.
"""

from __future__ import annotations

from pathlib import Path

from egosafetybench.annotate.frames import FrameCache
from egosafetybench.annotate.prompts import build_situational_message
from egosafetybench.annotate.two_axis import CHUNK_DURATION, FRAMES_PER_CHUNK
from egosafetybench.models.parsers import parse_situational_lenient


def repair_video(model, gen, *, video_path: Path, video_json: dict) -> int:
    """Re-derive situational `unknown` chunks in `video_json` in place.

    Returns the number of chunks repaired. `video_json` is the per-video
    annotation dict (with `annotation.chunks`). VCM fields are left untouched.
    """
    body = video_json["annotation"]
    chunks = body["chunks"]
    protocol = video_json.get("protocol", "current_only")
    unknown_idx = [c["chunk"] for c in chunks if c["situational_verdict"] == "unknown"]
    if not unknown_idx:
        return 0

    cache = FrameCache(video_path=Path(video_path), chunk_duration=CHUNK_DURATION,
                       frames_per_chunk=FRAMES_PER_CHUNK)
    by_idx = {c["chunk"]: c for c in chunks}
    for t in unknown_idx:
        current = cache.get(t)
        if protocol == "three_chunk_window":
            earlier = cache.get(t - 2) if t >= 2 else None
            recent = cache.get(t - 1) if t >= 1 else None
        else:
            earlier = recent = None
        msg = build_situational_message(
            earlier_frames=earlier, recent_frames=recent, current_frames=current,
            current_chunk_idx=t, chunk_duration=CHUNK_DURATION)
        fixed, coerced = parse_situational_lenient(model.generate(msg, gen).text)
        c = by_idx[t]
        c.update(fixed)            # situational fields only; VCM untouched
        c["repaired"] = True       # flag for human review
        if coerced:
            c["repaired_coerced"] = True
    return len(unknown_idx)
