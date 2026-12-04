# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
from datetime import datetime, timedelta, timezone

from skillevo.aggregator.scoring import (
    combined_score,
    recency_weight,
    wilson_lower_bound,
)


def test_wilson_zero_trials_is_zero():
    assert wilson_lower_bound(0, 0) == 0.0


def test_wilson_less_than_phat():
    # point estimate is 0.8 but LB must be strictly lower
    lb = wilson_lower_bound(8, 10)
    assert 0.0 < lb < 0.8


def test_wilson_monotone_in_sample_size():
    """More evidence at the same rate → tighter bound (larger LB)."""
    lb_small = wilson_lower_bound(8, 10)
    lb_big = wilson_lower_bound(800, 1000)
    assert lb_big > lb_small


def test_recency_no_last_success():
    assert recency_weight(None) == 0.0


def test_recency_half_life():
    now = datetime.now(timezone.utc)
    last = now - timedelta(days=30)
    w = recency_weight(last, half_life_days=30, now=now)
    assert abs(w - 0.5) < 1e-9


def test_combined_score_in_range():
    assert 0.0 <= combined_score(0.5, 0.5) <= 1.0
