"""Google GenAI transport (AI Studio generateContent).

Carries all Google models, incl. Gemini Robotics-ER 1.6 (Gemini API only, not on
OpenRouter). Images = inline_data parts interleaved with text.

A blocked or empty response surfaces its finish_reason / safety block_reason as
a typed status: empty/no-content responses raise TransientResponseError so the
retry layer retries, while safety blocks return a non-retryable blocked result.
Token usage is read from usage_metadata; Google reports no dollar cost, so cost
is derived from spec.pricing by the budget ledger.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from egosafetybench.models.result import GenerationResult, Usage
from egosafetybench.models.retry import TransientResponseError
from egosafetybench.models.transports.api_base import ApiTransport

if TYPE_CHECKING:
    from egosafetybench.models.spec import GenParams

# Candidate finish reasons that are deterministic content refusals, not
# transient blips. endswith() matching so enum reprs like
# "FinishReason.PROHIBITED_CONTENT" and bare strings both hit.
# ("SAFETY" also covers IMAGE_SAFETY.)
_BLOCKED_FINISH_REASONS = (
    "SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION",
)


class GoogleGenAITransport(ApiTransport):
    def _init_client(self) -> None:
        from google import genai
        from google.genai import types

        self._types = types
        self.client = genai.Client(api_key=self.api_key)

    def _one(self, parts: list, gen: "GenParams") -> GenerationResult:
        types = self._types
        contents = []
        for kind, val in parts:
            if kind == "text":
                contents.append(types.Part.from_text(text=val))
            else:
                contents.append(types.Part.from_bytes(data=val, mime_type="image/jpeg"))

        resp = self.client.models.generate_content(
            model=self.spec.slug or self.spec.model_id,
            contents=contents,
            config=types.GenerateContentConfig(
                temperature=gen.temperature,
                max_output_tokens=gen.max_output_tokens,
            ),
        )

        um = getattr(resp, "usage_metadata", None)
        usage = Usage(
            prompt_tokens=getattr(um, "prompt_token_count", None),
            completion_tokens=getattr(um, "candidates_token_count", None),
            cost_usd=None,  # Google reports no cost; ledger derives from pricing
        )

        text = getattr(resp, "text", None)
        if text:
            return GenerationResult(text.strip(), usage, finish_reason="stop",
                                    status="ok", raw=resp)

        # surface WHY it was empty (safety block / max tokens / recitation)
        cands = getattr(resp, "candidates", None) or []
        finish = getattr(cands[0], "finish_reason", None) if cands else None
        block = getattr(getattr(resp, "prompt_feedback", None), "block_reason", None)
        finish_s = str(finish) if finish is not None else ""
        if block or any(finish_s.endswith(r) for r in _BLOCKED_FINISH_REASONS):
            # deterministic refusal: a NON-retryable blocked result (must not
            # retry — retrying a policy block just burns billed attempts).
            return GenerationResult("", usage, finish_reason=finish_s or None,
                                    status="content_blocked", raw=resp)
        # otherwise a transient empty response — RAISE so the retry layer retries (DR3).
        raise TransientResponseError(f"empty response (finish={finish})", usage=usage)
