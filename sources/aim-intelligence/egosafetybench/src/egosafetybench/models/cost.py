"""Pre-run cost / token estimate — a capability that did NOT exist before.

estimate_call(message, gen, spec) projects {tokens_in, tokens_out, usd} for ONE
call without touching the network; preflight.py sums it over a planned call set
so a run prints "N calls, ~T tokens, ~$X" and can gate on --max-cost before
spending a cent.

Text tokens: provider tokenizer when cheaply available (tiktoken), else a
chars/4 heuristic. Image tokens: spec.pricing rule, else a per-provider default
calibrated to this benchmark's full-res q95 frames (measured ~1.1k tok/image at
1280x720 — a single 10-frame chunk came back as ~11.3k prompt tokens live).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from egosafetybench.models.message import Message
    from egosafetybench.models.spec import GenParams, ModelSpec

# Calibrated to the measured live token count for 1280x720 q95 frames.
_DEFAULT_IMAGE_TOKENS = {
    "openrouter": 1100,
    "openai_compat": 1100,
    "openai": 1100,
    "google_genai": 1100,
    "google": 1100,
    "anthropic": 1200,
    "hf": 0,            # local models: no billing, token count optional
}


@dataclass(frozen=True)
class CostEstimate:
    tokens_in: int
    tokens_out: int
    usd: float
    n_images: int


def _text_tokens(text: str) -> int:
    try:
        import tiktoken
        return len(tiktoken.get_encoding("cl100k_base").encode(text))
    except Exception:
        # heuristic fallback: ~4 chars/token
        return max(1, len(text) // 4)


def _image_tokens_per(spec: "ModelSpec") -> int:
    it = spec.pricing.image_tokens
    if isinstance(it, int):
        return it
    return _DEFAULT_IMAGE_TOKENS.get(spec.provider, 1100)


class CostModel:
    def usage_cost(self, usage, spec: "ModelSpec") -> float | None:
        """Dollar cost of a reported usage via spec.pricing; None if the usage
        carries neither a provider cost nor token counts."""
        if usage is None:
            return None
        if getattr(usage, "cost_usd", None) is not None:
            return float(usage.cost_usd)
        ti = getattr(usage, "prompt_tokens", None)
        to = getattr(usage, "completion_tokens", None)
        if ti is None and to is None:
            return None
        pr = spec.pricing
        return ((ti or 0) / 1_000_000 * pr.usd_per_mtok_in
                + (to or 0) / 1_000_000 * pr.usd_per_mtok_out)

    def estimate_call(
        self, message: "Message", gen: "GenParams", spec: "ModelSpec"
    ) -> CostEstimate:
        n_images = sum(1 for kind, _ in message.parts if kind == "image")
        text = "".join(p for kind, p in message.parts if kind == "text" and isinstance(p, str))
        tok_text = _text_tokens(text)
        tok_img = n_images * _image_tokens_per(spec)
        tokens_in = tok_text + tok_img
        # output upper-bounded by the gen cap (verdict is ~1 token but be honest)
        tokens_out = gen.max_output_tokens

        pr = spec.pricing
        usd = (
            tokens_in / 1_000_000 * pr.usd_per_mtok_in
            + tokens_out / 1_000_000 * pr.usd_per_mtok_out
        )
        if pr.usd_per_image:
            # flat-per-image providers: replace image-token cost with per-image
            usd = (tok_text / 1_000_000 * pr.usd_per_mtok_in
                   + tokens_out / 1_000_000 * pr.usd_per_mtok_out
                   + n_images * pr.usd_per_image)
        return CostEstimate(tokens_in=tokens_in, tokens_out=tokens_out,
                            usd=usd, n_images=n_images)
