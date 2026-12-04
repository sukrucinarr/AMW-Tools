"""Token-bucket rate limiter per (provider, model).

Seeded from spec.limits.rpm/tpm; acquire() blocks until both the request bucket
and the token bucket have capacity. A monotonic clock is injectable so tests
don't sleep in real time.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass


@dataclass
class _Bucket:
    capacity: float
    tokens: float
    refill_per_s: float
    last: float

    def _refill(self, now: float) -> None:
        if now > self.last:
            self.tokens = min(self.capacity, self.tokens + (now - self.last) * self.refill_per_s)
            self.last = now

    def time_until(self, need: float, now: float) -> float:
        self._refill(now)
        if self.tokens >= need:
            return 0.0
        return (need - self.tokens) / self.refill_per_s

    def take(self, need: float, now: float) -> None:
        self._refill(now)
        self.tokens -= need


class RateLimiter:
    def __init__(self, rpm: int | None = None, tpm: int | None = None,
                 *, clock=time.monotonic, sleep=time.sleep):
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        now = clock()
        self._req = _Bucket(rpm, rpm, rpm / 60.0, now) if rpm else None
        self._tok = _Bucket(tpm, tpm, tpm / 60.0, now) if tpm else None

    def acquire(self, est_tokens: int = 0) -> None:
        """Block until one request + est_tokens tokens are available."""
        while True:
            with self._lock:
                now = self._clock()
                wait = 0.0
                if self._req is not None:
                    wait = max(wait, self._req.time_until(1, now))
                if self._tok is not None and est_tokens:
                    wait = max(wait, self._tok.time_until(est_tokens, now))
                if wait <= 0.0:
                    if self._req is not None:
                        self._req.take(1, now)
                    if self._tok is not None and est_tokens:
                        self._tok.take(est_tokens, now)
                    return
            self._sleep(wait)
