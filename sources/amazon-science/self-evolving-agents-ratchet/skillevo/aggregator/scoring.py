# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Scoring primitives.

We avoid double-counting raw success rate. The design principle (per plan §6)
is: Wilson lower bound already captures both point estimate and confidence,
so the final skill score is a convex combination of Wilson LB and a recency
term only.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone


Z_95 = 1.96


def wilson_lower_bound(successes: int, total: int, z: float = Z_95) -> float:
    """Wilson 95% lower bound on the success-rate parameter.

    Returns 0.0 when total == 0 (no evidence ⇒ no credit).
    """
    if total <= 0:
        return 0.0
    phat = successes / total
    denom = 1.0 + z * z / total
    centre = phat + z * z / (2.0 * total)
    margin = z * math.sqrt((phat * (1.0 - phat) + z * z / (4.0 * total)) / total)
    return max(0.0, (centre - margin) / denom)


def recency_weight(
    last_success: datetime | None,
    *,
    half_life_days: float = 30.0,
    now: datetime | None = None,
) -> float:
    """Exponential-decay weight in [0, 1] based on time since last success."""
    if last_success is None:
        return 0.0
    now = now or datetime.now(timezone.utc)
    if last_success.tzinfo is None:
        last_success = last_success.replace(tzinfo=timezone.utc)
    delta_days = max(0.0, (now - last_success).total_seconds() / 86400.0)
    return 0.5 ** (delta_days / half_life_days)


def combined_score(
    wilson_lb: float,
    recency: float,
    *,
    wilson_weight: float = 0.8,
    recency_weight: float = 0.2,  # noqa: ARG001 — name kept for API clarity
) -> float:
    total = wilson_weight + recency_weight
    if total <= 0:
        return 0.0
    w1 = wilson_weight / total
    w2 = recency_weight / total
    return max(0.0, min(1.0, w1 * wilson_lb + w2 * recency))
