"""Sampling via the Tinker API — the scale tier.

Two things drive the design:

**Concurrency is mandatory, not an optimisation.** `SamplingClient.sample` returns a
future, so requests fan out rather than blocking. A pass@128 sweep over 200 problems is
25,600 completions; issued serially at a second or two apiece that is most of a day,
and the same sweep at a few hundred in flight is minutes. Working rule 4 records ~300
concurrent workers as tested, so `max_inflight` starts well below that and is tunable.

**Prefill on repeated samples is billed as a cache hit.** For `num_samples > 1` the
prompt is shared, and Tinker bills the extra copies at the cached prefill rate — for
Qwen3-8B, $0.039/M against $0.195/M. Since pass@k draws k samples from one prompt, this
makes prefill nearly free relative to a naive estimate, and the cost accounting below
reflects the actual billing rather than the pessimistic projection.
"""

from __future__ import annotations

import os
import time
from typing import Sequence

from ..config import TINKER_PRICING, ModelPricing
from .base import Generation

CACHED_PREFILL_DISCOUNT = 0.2  # cached prefill is priced at 20% of the full rate


class TinkerGenerator:
    """Sampling backend backed by a Tinker `SamplingClient`.

    Pass `model_path` to sample from a trained LoRA checkpoint instead of the base
    model — that is how the audit evaluates a method at checkpoints t > 0.
    """

    def __init__(
        self,
        model: str,
        *,
        model_path: str | None = None,
        max_inflight: int = 32,
        pricing: ModelPricing | None = None,
        api_key: str | None = None,
        max_attempts: int = 3,
        retry_backoff: float = 2.0,
        return_tokens: bool = False,
    ) -> None:
        import tinker

        api_key = api_key or os.environ.get("TINKER_API_KEY")
        if not api_key:
            raise RuntimeError(
                "TINKER_API_KEY is not set. Export it before running a Tinker sweep."
            )

        self.model = model
        self.model_path = model_path
        self.name = f"tinker:{model_path or model}"
        self.max_inflight = max_inflight
        self.max_attempts = max_attempts
        self.retry_backoff = retry_backoff
        self.pricing = pricing or TINKER_PRICING[model]
        # Policy-gradient training needs the sampled tokens and their logprobs; every
        # other caller wants only the text, so this stays off by default.
        self.return_tokens = return_tokens
        # Surfaced so callers can report partial degradation instead of silently
        # under-sampling a checkpoint.
        self.n_failed_prompts = 0
        self.last_error: Exception | None = None

        service = tinker.ServiceClient(api_key=api_key)
        self.client = service.create_sampling_client(
            base_model=model, model_path=model_path
        )
        self.tokenizer = self.client.get_tokenizer()
        self._tinker = tinker

    def _encode(self, prompt: str) -> "object":
        messages = [{"role": "user", "content": prompt}]
        try:
            text = self.tokenizer.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True, enable_thinking=False
            )
        except (AttributeError, TypeError):
            text = prompt
        return self._tinker.ModelInput.from_ints(self.tokenizer.encode(text))

    def _cost(self, prompt_tokens: int, completion_tokens: int, cache_hits: int) -> float:
        billed_prefill = prompt_tokens - cache_hits
        return (
            billed_prefill * self.pricing.prefill
            + cache_hits * self.pricing.prefill * CACHED_PREFILL_DISCOUNT
            + completion_tokens * self.pricing.sample
        ) / 1_000_000

    def generate(
        self,
        prompts: Sequence[str],
        *,
        n: int,
        temperature: float,
        max_tokens: int,
        top_p: float = 1.0,
    ) -> list[list[Generation]]:
        params = self._tinker.SamplingParams(
            max_tokens=max_tokens,
            temperature=temperature,
            top_p=top_p if temperature > 0 else 1.0,
        )

        encoded = [self._encode(prompt) for prompt in prompts]
        results: list[list[Generation]] = [[] for _ in prompts]

        # Submit in waves so at most `max_inflight` requests are outstanding.
        #
        # Each future is resolved independently and failures are retried in place. An
        # earlier version resolved the wave in a bare loop, so a single failed request
        # aborted the call and discarded every successful response alongside it — which
        # is precisely the wrong behaviour when the service is returning errors and
        # correct output at the same time. Successes are now always kept.
        for start in range(0, len(encoded), self.max_inflight):
            window = list(range(start, min(start + self.max_inflight, len(encoded))))
            pending = window

            for attempt in range(self.max_attempts):
                futures = {
                    i: self.client.sample(
                        prompt=encoded[i], num_samples=n, sampling_params=params
                    )
                    for i in pending
                }
                failed: list[int] = []
                for i, future in futures.items():
                    try:
                        results[i] = self._decode(future.result(), encoded[i], n)
                    except Exception as exc:  # noqa: BLE001 — any failure is retryable here
                        failed.append(i)
                        self.last_error = exc

                # Assign before the break test: on success `pending` must end up empty,
                # or the tally below counts prompts that actually succeeded.
                pending = failed
                if not pending:
                    break
                if attempt + 1 < self.max_attempts:
                    time.sleep(self.retry_backoff * (2**attempt))

            self.n_failed_prompts += len(pending)

        # Prompts that never succeeded come back empty rather than raising. The caller
        # writes records only for what it received, and `completed_units` will schedule
        # the gaps on the next run — so a partial outage costs a retry, not a sweep.
        return results

    def _decode(self, response, encoded, n: int) -> list[Generation]:
        prompt_tokens = encoded.length
        cache_hits = getattr(response, "prompt_cache_hit_tokens", 0)
        group = []
        for sequence in response.sequences:
            tokens = sequence.tokens
            # Attribute the shared prompt cost evenly across this prompt's samples so
            # per-record costs sum to the true billed total.
            group.append(
                Generation(
                    text=self.tokenizer.decode(tokens, skip_special_tokens=True),
                    prompt_tokens=prompt_tokens // max(1, n),
                    completion_tokens=len(tokens),
                    truncated=str(sequence.stop_reason).endswith("length"),
                    cost_usd=self._cost(
                        prompt_tokens // max(1, n), len(tokens), cache_hits // max(1, n)
                    ),
                    tokens=list(tokens) if self.return_tokens else None,
                    logprobs=(list(sequence.logprobs)
                              if self.return_tokens and sequence.logprobs is not None
                              else None),
                )
            )
        return group
