"""OpenAI-Chat-Completions-compatible transport (OpenRouter + any base_url).

Carries the non-Google roster (Claude Sonnet, GPT, Gemini-via-OpenRouter).
Images go as base64 data-URL image_url parts after the text, per OpenRouter's
image guide.

Opts into usage accounting (extra_body usage.include) so resp.usage.cost is
populated, which is what makes the hard budget cap effective. Cost + token usage
are returned on the GenerationResult for the budget ledger to settle.
"""

from __future__ import annotations

import base64
from typing import TYPE_CHECKING

from egosafetybench.models.result import GenerationResult, Usage
from egosafetybench.models.retry import TransientResponseError
from egosafetybench.models.transports.api_base import ApiTransport

if TYPE_CHECKING:
    from egosafetybench.models.spec import GenParams


class OpenAICompatTransport(ApiTransport):
    def _init_client(self) -> None:
        from openai import OpenAI

        self.client = OpenAI(
            base_url=self.spec.base_url or "https://openrouter.ai/api/v1",
            api_key=self.api_key,
            timeout=self.spec.limits.timeout_s,
            max_retries=0,  # retry is the shared middleware's job
            default_headers=self.spec.extra.get("default_headers") or {},
        )

    def _one(self, parts: list, gen: "GenParams") -> GenerationResult:
        content: list[dict] = []
        for kind, val in parts:
            if kind == "text":
                content.append({"type": "text", "text": val})
            else:
                b64 = base64.b64encode(val).decode()
                content.append({
                    "type": "image_url",
                    "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
                })

        resp = self.client.chat.completions.create(
            model=self.spec.slug or self.spec.model_id,
            messages=[{"role": "user", "content": content}],
            temperature=gen.temperature,
            max_tokens=gen.max_output_tokens,
            extra_body={"usage": {"include": True}},  # <-- the cost-accounting fix
        )

        u = getattr(resp, "usage", None)
        usage = Usage(
            prompt_tokens=getattr(u, "prompt_tokens", None),
            completion_tokens=getattr(u, "completion_tokens", None),
            cost_usd=getattr(u, "cost", None),
        )
        choices = getattr(resp, "choices", None)
        if not choices:
            # No choices = transient API blip; RAISE so the retry layer retries
            # (DR3) instead of recording a permanent parse-fail.
            raise TransientResponseError(
                f"empty response: no choices ({getattr(resp, 'error', resp)!r})"
            )
        finish = choices[0].finish_reason
        text = choices[0].message.content
        if not text:
            raise TransientResponseError(f"empty response: blank content (finish={finish})")
        return GenerationResult(text.strip(), usage, finish_reason=finish,
                                status="ok", raw=resp)
