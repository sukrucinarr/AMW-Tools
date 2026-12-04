"""Run-level preflight: the pre-spend estimate the pipeline never had.

Sums CostModel.estimate_call over the planned message set and returns/prints
{n_calls, est_tokens_in, est_tokens_out, est_usd}. A CLI gates on --max-cost
(raise) and --yes (skip the interactive confirm) BEFORE any network call.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Iterable

from egosafetybench.models.cost import CostModel

if TYPE_CHECKING:
    from egosafetybench.models.message import Message
    from egosafetybench.models.spec import GenParams, ModelSpec


@dataclass(frozen=True)
class RunEstimate:
    n_calls: int
    est_tokens_in: int
    est_tokens_out: int
    est_usd: float

    def format(self, label: str = "") -> str:
        head = f"preflight {label}".strip()
        return (f"{head}: {self.n_calls} calls, "
                f"~{self.est_tokens_in:,} in + ~{self.est_tokens_out:,} out tokens, "
                f"~${self.est_usd:.4f}")


class BudgetTooLow(RuntimeError):
    pass


def preflight(
    spec: "ModelSpec",
    messages: "Iterable[Message]",
    gen: "GenParams",
    *,
    cost_model: CostModel | None = None,
) -> RunEstimate:
    cm = cost_model or CostModel()
    n = ti = to = 0
    usd = 0.0
    for msg in messages:
        est = cm.estimate_call(msg, gen, spec)
        n += 1
        ti += est.tokens_in
        to += est.tokens_out
        usd += est.usd
    return RunEstimate(n_calls=n, est_tokens_in=ti, est_tokens_out=to, est_usd=usd)


def gate(estimate: RunEstimate, *, max_cost: float | None) -> None:
    """Raise if the estimate exceeds the allowed max cost."""
    if max_cost is not None and estimate.est_usd > max_cost:
        raise BudgetTooLow(
            f"estimated ${estimate.est_usd:.4f} exceeds --max-cost ${max_cost:.4f} "
            f"({estimate.n_calls} calls) — aborting before any spend"
        )
