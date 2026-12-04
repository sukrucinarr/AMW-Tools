# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
from datetime import datetime, timezone

from skillevo.aggregator.stats import StatsAggregator
from skillevo.core.types import Capsule, Outcome, Skill, SkillStatus


def _save_skill(storage, sid: str) -> None:
    storage.save_skill(
        Skill(
            id=sid,
            name=sid,
            version="0.1.0",
            description="t",
            status=SkillStatus.ACTIVE,
        )
    )


def _cap(sid: str, outcome: Outcome) -> Capsule:
    return Capsule(
        skill_id=sid,
        skill_version="0.1.0",
        outcome=outcome,
        timestamp=datetime.now(timezone.utc),
    )


def test_recompute_for_skill_counts_outcomes(storage):
    _save_skill(storage, "s1")
    for _ in range(8):
        storage.save_capsule(_cap("s1", Outcome.SUCCESS))
    for _ in range(2):
        storage.save_capsule(_cap("s1", Outcome.FAIL))

    stats = StatsAggregator(storage).recompute_for_skill("s1")
    assert stats.success_count == 8
    assert stats.fail_count == 2
    assert 0.0 < stats.score < 1.0
