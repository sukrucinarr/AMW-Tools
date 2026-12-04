"""Typed retry classification + backoff runner.

Classifies on HTTP status code + SDK exception class name first, with a substring
fallback only as a last resort. Categories drive a uniform policy:

  transient      -> backoff + retry (timeouts, 5xx, connection drops)
  rate_limited   -> backoff + retry; if it persists past max_retries, STOP the
                    run cleanly (sustained cap) so progress resumes after reset
  content_blocked-> do NOT retry (safety/moderation refusal)
  auth           -> STOP (bad/missing key)
  budget         -> STOP (payment/credit) — resume after top-up
  fatal          -> do NOT retry (bad request etc.)
"""

from __future__ import annotations

import random
import time
from typing import Callable, Literal

Category = Literal["transient", "rate_limited", "content_blocked", "auth", "budget", "fatal"]


class StopRun(RuntimeError):
    """Raised to stop the whole run cleanly (resume-safe): auth/budget/sustained cap."""


class TransientResponseError(RuntimeError):
    """An empty/no-content API response that should be RETRIED, not parse-failed.

    Old clients raised on empty content so the retry layer retried; the new
    transports must raise this so a transient blip is retried instead of becoming
    a permanent parse-fail (DR3). classify() always maps it to "transient".

    ``usage``: the provider-reported usage of the failed attempt, when the
    transport received a (billed) response. Lets the budget ledger book the
    cost of failed-but-billed attempts instead of counting them as $0."""

    def __init__(self, msg: str, *, usage=None):
        super().__init__(msg)
        self.usage = usage


def classify(exc: BaseException) -> Category:
    name = type(exc).__name__
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    msg = str(exc).lower()

    # explicit transient signal (empty/no-content response) — retry it
    if isinstance(exc, TransientResponseError):
        return "transient"

    # by SDK exception class name (openai + google genai)
    if name in ("RateLimitError",) or status in (429,) or "resource_exhausted" in msg:
        return "rate_limited"
    if name in ("AuthenticationError", "PermissionDeniedError") or status in (401, 403):
        return "auth"
    if name in ("APITimeoutError", "APIConnectionError", "InternalServerError"):
        return "transient"
    if isinstance(status, int) and 500 <= status < 600:
        return "transient"

    # payment / credit
    if status == 402 or any(s in msg for s in
                            ("payment required", "insufficient credit", "insufficient_quota",
                             "negative credit", "billing")):
        return "budget"

    # content moderation / safety
    if any(s in msg for s in ("content policy", "moderation", "safety", "blocked",
                              "recitation")):
        return "content_blocked"

    if status == 400 or name == "BadRequestError":
        return "fatal"

    # substring fallback (last resort, mirrors legacy buckets)
    if any(s in msg for s in ("rate limit", "too many requests", "quota")):
        return "rate_limited"
    if "timeout" in msg or "connection" in msg:
        return "transient"
    return "fatal"


def run_with_retry(
    fn: Callable,
    *,
    max_retries: int = 5,
    backoff_base_s: float = 1.0,
    limiter=None,
    est_tokens: int = 0,
    sleep: Callable[[float], None] = time.sleep,
    jitter: Callable[[], float] = lambda: random.uniform(0, 0.5),
    on_failed_attempt: Callable[[BaseException], None] | None = None,
):
    """Call fn() with typed retry/backoff. Raises StopRun for clean run-stop
    categories; re-raises the original exception for non-retryable fatals.

    ``on_failed_attempt`` is invoked once per failed attempt (including the
    final one) before any retry/raise — the budget layer uses it to book the
    cost of attempts that reached the provider and were billed anyway."""
    last_exc: BaseException | None = None
    for attempt in range(max_retries + 1):
        if limiter is not None:
            limiter.acquire(est_tokens)
        try:
            return fn()
        except StopRun:
            raise
        except BaseException as e:  # noqa: BLE001 - we classify everything
            cat = classify(e)
            last_exc = e
            if on_failed_attempt is not None:
                on_failed_attempt(e)
            if cat == "auth":
                raise StopRun(f"auth error — stopping: {e}") from e
            if cat == "budget":
                raise StopRun(f"budget/credit error — stopping; resume after top-up: {e}") from e
            if cat in ("content_blocked", "fatal"):
                raise  # not retryable; caller records the failure
            # transient / rate_limited -> backoff and retry
            if attempt < max_retries:
                sleep(backoff_base_s * (2 ** attempt) + jitter())
                continue
            if cat == "rate_limited":
                raise StopRun(
                    f"rate/quota cap persisted through {max_retries} retries — "
                    f"stopping so progress resumes after it resets: {e}"
                ) from e
            raise  # transient exhausted
    if last_exc:
        raise last_exc
