"""Local HuggingFace transport: wraps a per-family hook behind the neutral
generate interface. The family owns weights + message rendering; this transport
adapts its decoded strings into GenerationResults.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from egosafetybench.models.result import GenerationResult, Usage

if TYPE_CHECKING:
    from egosafetybench.models.families.base import HFFamily
    from egosafetybench.models.message import Message
    from egosafetybench.models.spec import GenParams, ModelSpec


class HFLocalTransport:
    def __init__(self, spec: "ModelSpec", family: "HFFamily"):
        self.spec = spec
        self.family = family

    def load(self) -> None:
        self.family.load(self.spec)

    def generate_batch(
        self, messages: list["Message"], gen: "GenParams"
    ) -> list[GenerationResult]:
        texts = self.family.generate(messages, gen)
        return [
            GenerationResult(text=t, usage=Usage(), finish_reason="stop",
                             status="ok", raw=t)
            for t in texts
        ]

    def generate(self, message: "Message", gen: "GenParams") -> GenerationResult:
        return self.generate_batch([message], gen)[0]
