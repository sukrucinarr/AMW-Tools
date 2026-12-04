# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Deterministic retirement policy: single MCTS-style contribution score.

A skill's contribution is its net wins divided by the total number of
task attempts in the suite since the skill entered the bank:

    contribution = (successes - failures) / total_tasks_since_added

Intuition:
  * Called 10 / 100, 6/10 succeed → (6-4)/100 = +0.02  → keep.
  * Called 20 / 100, 2/20 succeed → (2-18)/100 = -0.16 → retire.
  * Called  2 / 100, 1/2  succeed → (1-1)/100  =  0.00 → retire (not
    contributing enough to justify the slot).

Two gates for retirement, both required:
  * ``total_tasks_since_added >= cfg.skill_retire_min_tasks`` — grace
    period so a freshly-added skill isn't judged prematurely.
  * ``contribution <= cfg.skill_retire_contribution_threshold`` —
    default 0, i.e. retire anything at or below break-even.

Invariants: skills ship ACTIVE; DEPRECATED is terminal; nothing is
archived or deleted during a run.
"""

from __future__ import annotations

from dataclasses import dataclass

from skillevo.core.config import Config, get_config
from skillevo.core.types import LifecycleDecision, SkillStats, SkillStatus


def contribution_score(stats: SkillStats, total_tasks_since_added: int) -> float:
    """Return (successes - failures) / total_tasks_since_added.

    Returns 0.0 when total_tasks_since_added <= 0 (no opportunities yet
    — the grace period gate in ``LifecyclePolicy.decide`` handles that
    case, but we keep this helper safe to call on its own)."""
    if total_tasks_since_added <= 0:
        return 0.0
    return (stats.success_count - stats.fail_count) / total_tasks_since_added


@dataclass
class LifecyclePolicy:
    cfg: Config

    @classmethod
    def default(cls) -> "LifecyclePolicy":
        return cls(cfg=get_config())

    def decide(
        self,
        status: SkillStatus,
        stats: SkillStats,
        total_tasks_since_added: int,
    ) -> LifecycleDecision:
        # DEPRECATED is terminal — never auto-escalate, never delete.
        if status == SkillStatus.DEPRECATED:
            return LifecycleDecision.KEEP
        if status not in (SkillStatus.ACTIVE, SkillStatus.CANDIDATE):
            return LifecycleDecision.KEEP

        # Grace period: not enough evidence yet.
        if total_tasks_since_added < self.cfg.skill_retire_min_tasks:
            return LifecycleDecision.KEEP

        score = contribution_score(stats, total_tasks_since_added)
        if score <= self.cfg.skill_retire_contribution_threshold:
            return LifecycleDecision.DEPRECATE
        return LifecycleDecision.KEEP
