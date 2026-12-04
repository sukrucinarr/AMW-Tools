"""Anthropic transport — the public Claude client for annotation (and any eval
use of Claude direct rather than via OpenRouter).

Takes the public pinned model id from the spec and sends no custom headers.

IMPORTANT (Opus 4.7 / 4.8): these models REJECT temperature/top_p/top_k and
budget_tokens with a 400. This transport therefore never sends sampling params;
determinism is the model default. Cost is derived from usage tokens x spec
pricing (the Anthropic SDK does not return a dollar cost).
"""

from __future__ import annotations

import base64
from typing import TYPE_CHECKING

from egosafetybench.models.result import GenerationResult, Usage
from egosafetybench.models.retry import TransientResponseError
from egosafetybench.models.transports.api_base import ApiTransport

if TYPE_CHECKING:
    from egosafetybench.models.spec import GenParams

# Model ids that reject sampling params (Opus 4.7+ family / Fable 5).
_NO_SAMPLING_PARAMS = ("claude-opus-4-7", "claude-opus-4-8", "claude-fable-5", "claude-mythos-5")


class AnthropicTransport(ApiTransport):
    def _init_client(self) -> None:
        import anthropic

        # Optional private routing override (internal alias) — OFF by default and
        # never shipped; only used if someone sets it in a local spec/env.
        headers = self.spec.extra.get("default_headers") or None
        self.client = anthropic.Anthropic(
            api_key=self.api_key,
            timeout=self.spec.limits.timeout_s,
            max_retries=0,  # retry is the shared middleware's job
            default_headers=headers,
        )

    def _one(self, parts: list, gen: "GenParams") -> GenerationResult:
        content: list[dict] = []
        for kind, val in parts:
            if kind == "text":
                content.append({"type": "text", "text": val})
            else:
                b64 = base64.b64encode(val).decode()
                content.append({
                    "type": "image",
                    "source": {"type": "base64", "media_type": "image/jpeg", "data": b64},
                })

        kwargs: dict = dict(
            model=self.spec.model_id,
            max_tokens=gen.max_output_tokens,
            messages=[{"role": "user", "content": content}],
        )
        # Only send temperature to models that accept it (NOT Opus 4.7/4.8/Fable).
        if self.spec.model_id not in _NO_SAMPLING_PARAMS and gen.temperature is not None:
            kwargs["temperature"] = gen.temperature

        resp = self.client.messages.create(**kwargs)

        u = getattr(resp, "usage", None)
        tin = getattr(u, "input_tokens", None)
        tout = getattr(u, "output_tokens", None)
        pr = self.spec.pricing
        cost = None
        if tin is not None and tout is not None and (pr.usd_per_mtok_in or pr.usd_per_mtok_out):
            cost = tin / 1e6 * pr.usd_per_mtok_in + tout / 1e6 * pr.usd_per_mtok_out
        usage = Usage(prompt_tokens=tin, completion_tokens=tout, cost_usd=cost)

        if resp.stop_reason == "refusal":
            # safety refusal: a NON-retryable blocked result (must not retry).
            return GenerationResult("", usage, finish_reason="refusal",
                                    status="content_blocked", raw=resp)
        text = next((b.text for b in resp.content if getattr(b, "type", None) == "text"), "")
        if not text:
            # transient empty response — RAISE so the retry layer retries (DR3).
            raise TransientResponseError(f"empty response (stop={resp.stop_reason})")
        return GenerationResult(text.strip(), usage, finish_reason=resp.stop_reason,
                                status="ok", raw=resp)
