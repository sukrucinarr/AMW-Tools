"""Cost/budget/rate/retry middleware wrapping ANY transport.

build_model wraps API transports in a MeteredModel so every call uniformly:
  1. estimates cost (CostModel)
  2. reserves it against the shared BudgetLedger (clean stop if it would exceed)
  3. acquires a rate-limit slot + retries on typed-transient errors (RateLimiter
     + RetryPolicy)
  4. settles the reservation with the provider-reported actual cost

Transports stay pure (encode + one call). Local HF models skip this (no network,
no billing).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from egosafetybench.models.cost import CostModel
from egosafetybench.models.retry import run_with_retry

if TYPE_CHECKING:
    from egosafetybench.models.budget import BudgetLedger
    from egosafetybench.models.limits import RateLimiter
    from egosafetybench.models.message import Message
    from egosafetybench.models.result import GenerationResult
    from egosafetybench.models.spec import GenParams, ModelSpec


class MeteredModel:
    def __init__(self, transport, spec: "ModelSpec", *,
                 ledger: "BudgetLedger | None" = None,
                 limiter: "RateLimiter | None" = None,
                 cost_model: CostModel | None = None):
        self.transport = transport
        self.spec = spec
        self.ledger = ledger
        self.limiter = limiter
        self.cost = cost_model or CostModel()

    def load(self) -> None:
        self.transport.load()

    def generate(self, message: "Message", gen: "GenParams") -> "GenerationResult":
        est = self.cost.estimate_call(message, gen, self.spec)
        if self.ledger is not None:
            self.ledger.reserve(est.usd)   # raises BudgetExceeded -> clean stop

        def _book_failed_attempt(exc: BaseException) -> None:
            # A failed attempt that carries provider-reported usage reached the
            # provider and was billed — book it so --max-cost cannot undercount
            # under retry storms. Attempts without usage (connection drops,
            # 429s) are not known to be billed and book nothing.
            if self.ledger is None:
                return
            usage = getattr(exc, "usage", None)
            if usage is None:
                return
            actual = self.cost.usage_cost(usage, self.spec)
            # response received but no token counts either: book the estimate
            self.ledger.book(actual if actual is not None else est.usd)

        try:
            result = run_with_retry(
                lambda: self.transport.generate(message, gen),
                max_retries=self.spec.limits.max_retries,
                backoff_base_s=self.spec.limits.backoff_base_s,
                limiter=self.limiter,
                est_tokens=est.tokens_in,
                on_failed_attempt=_book_failed_attempt,
            )
        except BaseException:
            # release the reservation; failed-but-billed attempts were already
            # booked per attempt above — only the unspent final estimate drops
            if self.ledger is not None:
                self.ledger.settle(est.usd, 0.0)
            raise
        if self.ledger is not None:
            actual = result.usage.cost_usd if result.usage else None
            self.ledger.settle(est.usd, actual)
        return result

    def generate_batch(self, messages: list["Message"], gen: "GenParams") -> list["GenerationResult"]:
        return [self.generate(m, gen) for m in messages]
