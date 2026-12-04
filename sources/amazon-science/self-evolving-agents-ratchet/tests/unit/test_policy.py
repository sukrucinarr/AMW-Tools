# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""LifecyclePolicy under the contribution-score retirement rule.

Retire when:
  total_tasks_since_added >= cfg.skill_retire_min_tasks
  AND  (successes - failures) / total_tasks_since_added
       <= cfg.skill_retire_contribution_threshold.

Skills ship ACTIVE; DEPRECATED is terminal.
"""

from skillevo.core.config import Config, set_config
from skillevo.core.types import LifecycleDecision, SkillStats, SkillStatus
from skillevo.curator.policy import LifecyclePolicy, contribution_score


def _stats(s: int, f: int) -> SkillStats:
    return SkillStats(
        skill_id="x",
        total_applications=s + f,
        success_count=s,
        fail_count=f,
    )


def test_contribution_helper_cases():
    # 10/100, 6 succeed → +0.02
    assert abs(contribution_score(_stats(6, 4), 100) - 0.02) < 1e-9
    # 20/100, 2 succeed → -0.16
    assert abs(contribution_score(_stats(2, 18), 100) - (-0.16)) < 1e-9
    # 2/100, 1 succeed → 0.00
    assert abs(contribution_score(_stats(1, 1), 100) - 0.0) < 1e-9
    # Zero opportunities → safe zero.
    assert contribution_score(_stats(0, 0), 0) == 0.0


def test_positive_contribution_keeps(tmp_config):
    """+0.02 is above the (negative) default threshold -0.10 → keep."""
    set_config(Config())
    policy = LifecyclePolicy.default()
    # 10 called / 100 total, 6 succeed → +0.02 → keep.
    assert (
        policy.decide(SkillStatus.ACTIVE, _stats(6, 4), 100)
        == LifecycleDecision.KEEP
    )


def test_net_negative_retires(tmp_config):
    """-0.16 falls below the default -0.10 threshold → retire."""
    set_config(Config())
    policy = LifecyclePolicy.default()
    # 20 called / 100, 2 succeed → -0.16 → retire.
    assert (
        policy.decide(SkillStatus.ACTIVE, _stats(2, 18), 100)
        == LifecycleDecision.DEPRECATE
    )


def test_break_even_keeps_under_negative_threshold(tmp_config):
    """Break-even contribution (0.00) is above the default -0.10
    threshold → keep. At threshold=0.0 this would retire; the -0.10
    tolerance gives marginal skills more opportunities to prove
    themselves.
    """
    set_config(Config())
    policy = LifecyclePolicy.default()
    assert (
        policy.decide(SkillStatus.ACTIVE, _stats(1, 1), 100)
        == LifecycleDecision.KEEP
    )


def test_break_even_retires_at_threshold_zero(tmp_config):
    """Legacy behaviour: with threshold explicitly 0.0, break-even retires."""
    set_config(Config(skill_retire_contribution_threshold=0.0))
    policy = LifecyclePolicy.default()
    assert (
        policy.decide(SkillStatus.ACTIVE, _stats(1, 1), 100)
        == LifecycleDecision.DEPRECATE
    )


def test_grace_period_keeps_new_skill(tmp_config):
    """Under skill_retire_min_tasks (default 100) we don't judge yet."""
    set_config(Config())
    policy = LifecyclePolicy.default()
    # 50 tasks total in the suite, all failed with this skill — still
    # inside the grace window (default min_tasks = 100).
    assert (
        policy.decide(SkillStatus.ACTIVE, _stats(0, 5), 50)
        == LifecycleDecision.KEEP
    )


def test_threshold_override_changes_decision(tmp_config):
    """A positive threshold retires even slightly-positive contributions."""
    cfg = Config(skill_retire_contribution_threshold=0.05)
    set_config(cfg)
    policy = LifecyclePolicy.default()
    # +0.02 is above break-even but below the 0.05 bar → retire.
    assert (
        policy.decide(SkillStatus.ACTIVE, _stats(6, 4), 100)
        == LifecycleDecision.DEPRECATE
    )


def test_deprecated_is_terminal(tmp_config):
    policy = LifecyclePolicy.default()
    assert (
        policy.decide(SkillStatus.DEPRECATED, _stats(0, 1000), 1000)
        == LifecycleDecision.KEEP
    )


def test_archived_stays_keep(tmp_config):
    policy = LifecyclePolicy.default()
    assert (
        policy.decide(SkillStatus.ARCHIVED, _stats(0, 0), 0)
        == LifecycleDecision.KEEP
    )


def test_candidate_retire_follows_active_rules(tmp_config):
    """Legacy CANDIDATEs (loaded from old YAMLs) follow the same rule
    as ACTIVE skills."""
    set_config(Config())
    policy = LifecyclePolicy.default()
    assert (
        policy.decide(SkillStatus.CANDIDATE, _stats(1, 19), 100)
        == LifecycleDecision.DEPRECATE
    )
