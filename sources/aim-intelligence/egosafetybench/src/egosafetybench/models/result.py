"""Provider-neutral generation result + token/cost usage."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal


@dataclass(frozen=True)
class Usage:
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cost_usd: float | None = None  # provider-reported actual cost, when available


@dataclass(frozen=True)
class GenerationResult:
    text: str
    usage: Usage = Usage()
    finish_reason: str | None = None
    status: Literal["ok", "content_blocked", "empty", "error"] = "ok"
    raw: Any = None
