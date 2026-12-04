"""The single neutral message representation + builder, shared by every model.

One ``Message`` (an ordered list of text / image parts) is built ONCE per window
and then rendered per provider. This is the piece that guarantees the eval and
annotation pipelines feed models the IDENTICAL on-the-wire layout, so parity is
enforced rather than merely claimed.

The window layout (section headers around up to three chunks, target last) is
load-bearing: without the headers a model cannot tell which of up to 30 frames
is the chunk to label. The headers mirror the GT annotation layout.

This one builder renders the chat, window, and InternVL layouts:
  * ``to_chat_content``    — HF chat-template dicts
  * ``to_jpeg_parts``      — ('text'|'image', bytes)
  * ``to_internvl_query``  — inline 'FrameN: <image>'
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from PIL import Image

# image payloads are PIL images in the neutral form; transports encode at send time
Part = tuple[Literal["text", "image"], object]

SECTION_EARLIER = "Earlier context"
SECTION_RECENT = "Recent context"
SECTION_CURRENT = "Current chunk - LABEL THIS"


@dataclass(frozen=True)
class WindowInput:
    """One protocol window: the current chunk + up to two earlier context chunks."""

    current_idx: int
    earlier: list["Image.Image"] | None   # frames of chunk idx-2, or None
    recent: list["Image.Image"] | None    # frames of chunk idx-1, or None
    current: list["Image.Image"]          # frames of chunk idx (always present)

    @property
    def n_context(self) -> int:
        return int(self.earlier is not None) + int(self.recent is not None)


def section_label(section: str, start_s: float, chunk_duration: float = 0.5) -> str:
    return f"\n==== {section} ({start_s:.2f}s-{start_s + chunk_duration:.2f}s) ===="


def iter_sections(
    window: WindowInput, chunk_duration: float = 0.5
) -> list[tuple[str, list["Image.Image"]]]:
    """Ordered (label, frames) pairs for one window."""
    t = window.current_idx
    sections: list[tuple[str, list["Image.Image"]]] = []
    if window.earlier is not None:
        sections.append((section_label(SECTION_EARLIER, (t - 2) * chunk_duration), window.earlier))
    if window.recent is not None:
        sections.append((section_label(SECTION_RECENT, (t - 1) * chunk_duration), window.recent))
    sections.append((section_label(SECTION_CURRENT, t * chunk_duration), window.current))
    return sections


@dataclass
class Message:
    """Provider-neutral message: interleaved text + image parts, optional system."""

    parts: list[Part] = field(default_factory=list)
    system: str | None = None


def build_window_message(
    window: WindowInput,
    preamble: str,
    output_directive: str,
    *,
    chunk_duration: float = 0.5,
) -> Message:
    """The canonical [preamble][section header][images]...[directive] layout.

    Single user message, no system role — identical to what produced the GT.
    """
    parts: list[Part] = [("text", preamble)]
    for label, frames in iter_sections(window, chunk_duration):
        parts.append(("text", label))
        parts.extend(("image", img) for img in frames)
    parts.append(("text", output_directive))
    return Message(parts=parts)


# --- renderers ---------------------------------------------------------------
def to_chat_content(msg: Message) -> list[dict]:
    """HF chat-template content blocks (was TwoAxisChatMixin._content_for)."""
    content: list[dict] = []
    for kind, payload in msg.parts:
        if kind == "text":
            content.append({"type": "text", "text": payload})
        else:
            content.append({"type": "image", "image": payload})
    return content


def _encode_jpeg(img: "Image.Image", quality: int = 95) -> bytes:
    """PIL -> JPEG bytes at full resolution (no resize), RGB-forced."""
    if img.mode != "RGB":
        img = img.convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def to_jpeg_parts(msg: Message, quality: int = 95) -> list[tuple[str, object]]:
    """('text', str) and ('image', jpeg_bytes) parts (was api base._neutral_parts).

    Image payloads may be either PIL images (eval, encoded here at full-res q95)
    or raw JPEG bytes already (annotation's ffmpeg frames — passed through so the
    on-the-wire bytes match what produced the frozen GT).
    """
    out: list[tuple[str, object]] = []
    for kind, payload in msg.parts:
        if kind == "text":
            out.append(("text", payload))
        elif isinstance(payload, (bytes, bytearray)):
            out.append(("image", bytes(payload)))
        else:
            out.append(("image", _encode_jpeg(payload, quality)))
    return out


def to_internvl_query(msg: Message) -> tuple[str, list["Image.Image"]]:
    """Inline 'FrameN: <image>' query string + the ordered image list.

    InternVL's remote-code template takes a single prompt string, so frame
    sections are written inline above each group (was InternVL35TwoAxis).
    Returns (query_with_<image>_placeholders, images_in_order).
    """
    lines: list[str] = []
    images: list["Image.Image"] = []
    n = 0
    pending_text: list[str] = []

    # Ordering: preamble, "", then per-section (label, FrameN lines), then "",
    # directive. We build that ordering from msg.parts: text parts become lines;
    # each image becomes a "FrameN: <image>" line.
    first_text = True
    for kind, payload in msg.parts:
        if kind == "text":
            if first_text:
                # preamble is followed by a blank line in the original
                lines.append(str(payload))
                lines.append("")
                first_text = False
            else:
                lines.append(str(payload))
        else:
            n += 1
            images.append(payload)
            lines.append(f"Frame{n}: <image>")
    # original appends a blank line before the directive; the directive is the
    # last text part, already emitted above. Insert the blank line before it:
    # (re-derive: directive is lines[-1]); keep parity by inserting "" before it.
    if len(lines) >= 1:
        directive = lines.pop()
        lines.append("")
        lines.append(directive)
    return "\n".join(lines), images
