"""Per-family local-HF hooks: load weights + render the neutral Message and
generate. The generate logic lives in ONE place per family, and the message
assembly comes from the shared message-builder, so eval and annotation feed
models identical bytes.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from egosafetybench.models.message import Message
    from egosafetybench.models.spec import GenParams, ModelSpec


class HFFamily:
    """A model-family strategy: owns the loaded model/processor and knows how to
    turn a list of neutral Messages into decoded text strings."""

    def load(self, spec: "ModelSpec") -> None:
        raise NotImplementedError

    def generate(self, messages: list["Message"], gen: "GenParams") -> list[str]:
        raise NotImplementedError
