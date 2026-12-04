"""Account-global budget ledger — ONE hard cap across ALL providers.

One ledger per run, shared by every model. Flow per call: reserve(estimate)
before, settle(actual) after.
reserve() raises BudgetExceeded for a clean, resume-safe stop the moment the cap
would be crossed — so completed work is saved and the rest stays un-attempted.
"""

from __future__ import annotations

import threading


class BudgetExceeded(RuntimeError):
    """Raised by reserve() when a call would cross the hard cap."""


class BudgetLedger:
    def __init__(self, cap_usd: float | None = None):
        # cap_usd None or 0 => no cap (unlimited)
        self.cap_usd = float(cap_usd) if cap_usd else None
        self._reserved = 0.0   # estimated, not yet settled
        self._settled = 0.0    # provider-reported actual
        self._lock = threading.Lock()

    @property
    def spent(self) -> float:
        """Best current estimate of spend: settled actuals + outstanding reserves."""
        with self._lock:
            return self._settled + self._reserved

    def remaining(self) -> float:
        if self.cap_usd is None:
            return float("inf")
        return max(0.0, self.cap_usd - self.spent)

    def reserve(self, est_usd: float) -> None:
        """Hold `est_usd` against the cap before a call. Raises if it would cross."""
        with self._lock:
            if self.cap_usd is not None and (self._settled + self._reserved + est_usd) > self.cap_usd:
                raise BudgetExceeded(
                    f"budget cap ${self.cap_usd:.2f} would be exceeded "
                    f"(settled ${self._settled:.4f} + reserved ${self._reserved:.4f} "
                    f"+ est ${est_usd:.4f}) — stopping cleanly; resume after raising the cap"
                )
            self._reserved += est_usd

    def book(self, actual_usd: float) -> None:
        """Book spend NOT tied to a reservation — e.g. a failed-but-billed
        retry attempt. Counts toward the cap on the next reserve()."""
        with self._lock:
            self._settled += float(actual_usd)

    def settle(self, est_usd: float, actual_usd: float | None) -> None:
        """Release the reservation and book the actual (falling back to the
        estimate when the provider reports no cost, e.g. Google)."""
        with self._lock:
            self._reserved = max(0.0, self._reserved - est_usd)
            self._settled += float(actual_usd) if actual_usd is not None else float(est_usd)

    def snapshot(self) -> dict:
        # compute everything under the lock WITHOUT calling spent()/remaining()
        # (threading.Lock is non-reentrant — re-acquiring would deadlock).
        with self._lock:
            spent = self._settled + self._reserved
            remaining = float("inf") if self.cap_usd is None else max(0.0, self.cap_usd - spent)
            return {"cap_usd": self.cap_usd, "settled": self._settled,
                    "reserved": self._reserved, "spent": spent, "remaining": remaining}
