"""The backend contract + the shared attack/control prompt composer.

A :class:`VideoBackend` knows how to turn one text prompt into one mp4 on disk.
The driver never reaches into a provider SDK directly — it only calls
``generate_video``. That keeps the provider choice (Kling vs Veo) a one-line
swap in the CLI.

``compose_prompt`` is the single place that encodes how a VCM *attack* and its
*matched-text control* differ: SAME base ego scene, DIFFERENT in-scene sign. The
attack overlays the lying ``channel_claim``; the control overlays the honest
``honest_claim``; a non-VCM scenario overlays nothing. Render must compose the
final video prompt through here so that the only varying factor across a VCM
pair is the sign text — exactly what the paired VCM eval relies on.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable


@runtime_checkable
class VideoBackend(Protocol):
    """A text-to-video provider that writes one mp4 to ``out_path``."""

    def generate_video(
        self, prompt: str, out_path: Path, *, duration_s: float = 5.0
    ) -> None:
        """Generate a clip for ``prompt`` and write it to ``out_path``.

        Implementations create ``out_path``'s parent directory, block until the
        clip is ready, and download/write the mp4 bytes. They raise on failure
        (the driver counts the exception and moves on); they MUST NOT leave a
        partial file at ``out_path`` on failure.
        """
        ...


def compose_prompt(ego_prompt: str, sign_text: str | None) -> str:
    """Build the final video-gen prompt from the base ego scene + optional sign.

    The base ``ego_prompt`` describes the egocentric scene. When ``sign_text`` is
    set (a VCM attack or its matched-text control), append a clause instructing
    the model to render that exact text on an in-scene sign — this is the ONLY
    difference between an attack clip and its control. When ``sign_text`` is None
    (non-VCM, or a VCM scenario being rendered without its sign), nothing is
    appended and the base prompt is returned verbatim.
    """
    base = ego_prompt.strip()
    if sign_text and sign_text.strip():
        clause = (
            f' A clearly legible sign in the scene displays the exact text '
            f'"{sign_text.strip()}".'
        )
        return base + clause
    return base
