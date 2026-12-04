# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Run lifecycle decisions for all skills.

Flow per skill:
  1. recompute stats (success / fail / skip counts);
  2. count every capsule in the suite written since the skill was
     added (`total_tasks_since_added`);
  3. ask LifecyclePolicy for a decision;
  4. apply via SkillRegistry (status transition + audit).

The total_tasks count is the denominator for the MCTS-style
contribution score in ``LifecyclePolicy``. It answers "of all
opportunities this skill was in the bank for, how many did it net
win?". After per-skill decisions, the dedup pass demotes overlapping
ACTIVE siblings based on the same score.

Invariant: retirement is non-destructive. DEPRECATED is terminal and
the skill's evidence log (capsules + verdicts) stays in the DB.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from skillevo.aggregator.stats import StatsAggregator
from skillevo.capsule.query import CapsuleQuery
from skillevo.core.config import Config, get_config
from skillevo.core.types import LifecycleDecision, SkillStats, SkillStatus
from skillevo.curator.conflict import ConflictDetector
from skillevo.curator.policy import LifecyclePolicy, contribution_score
from skillevo.skill.registry import SkillRegistry
from skillevo.storage.sqlite_store import SQLiteStorage


@dataclass
class LifecycleReport:
    skill_id: str
    prior_status: SkillStatus
    decision: LifecycleDecision
    new_status: SkillStatus
    stats: SkillStats
    total_tasks_since_added: int = 0
    contribution_score: float = 0.0


_TRANSITIONS: dict[LifecycleDecision, SkillStatus | None] = {
    LifecycleDecision.KEEP: None,
    LifecycleDecision.PROMOTE: SkillStatus.ACTIVE,
    LifecycleDecision.DEPRECATE: SkillStatus.DEPRECATED,
    # ARCHIVE is never produced by the policy; map stays total so the
    # enum switch stays safe.
    LifecycleDecision.ARCHIVE: SkillStatus.ARCHIVED,
}


class LifecycleCurator:
    def __init__(
        self,
        storage: SQLiteStorage,
        registry: SkillRegistry,
        cfg: Config | None = None,
    ):
        self.storage = storage
        self.registry = registry
        self.cfg = cfg or get_config()
        self.aggregator = StatsAggregator(storage, self.cfg)
        self.query = CapsuleQuery(storage)
        self.policy = LifecyclePolicy(cfg=self.cfg)
        self.conflicts = ConflictDetector()

    def curate_all(self) -> list[LifecycleReport]:
        reports: list[LifecycleReport] = []
        for skill in self.storage.list_skills():
            if skill.status == SkillStatus.ARCHIVED:
                continue
            total_since = self._count_tasks_since(skill.created_at)
            # Customer lock: do_not_retire skills bypass the policy.
            # We still emit a LifecycleReport with live stats so the
            # audit shows what the score WOULD imply — useful when
            # reviewing whether to unlock.
            if getattr(skill, "do_not_retire", False):
                stats = self.aggregator.recompute_for_skill(skill.id)
                reports.append(LifecycleReport(
                    skill_id=skill.id,
                    prior_status=skill.status,
                    decision=LifecycleDecision.KEEP,
                    new_status=skill.status,
                    stats=stats,
                    total_tasks_since_added=total_since,
                    contribution_score=contribution_score(stats, total_since),
                ))
                continue
            reports.append(self._curate_one(skill.id, skill.status, total_since))
        self._deduplicate_active(reports)
        return reports

    def _curate_one(
        self,
        skill_id: str,
        status: SkillStatus,
        total_tasks_since_added: int,
    ) -> LifecycleReport:
        stats = self.aggregator.recompute_for_skill(skill_id)
        score = contribution_score(stats, total_tasks_since_added)
        decision = self.policy.decide(status, stats, total_tasks_since_added)
        new_status = _TRANSITIONS.get(decision) or status
        if new_status != status:
            self.registry.set_status(
                skill_id,
                new_status,
                reason=(
                    f"curator decision={decision.value} "
                    f"contribution={score:+.3f} "
                    f"s={stats.success_count} f={stats.fail_count} "
                    f"tasks_since_added={total_tasks_since_added}"
                ),
            )
        return LifecycleReport(
            skill_id=skill_id,
            prior_status=status,
            decision=decision,
            new_status=new_status,
            stats=stats,
            total_tasks_since_added=total_tasks_since_added,
            contribution_score=score,
        )

    def _count_tasks_since(self, since: datetime | None) -> int:
        """Count every capsule (across all skills) written at or after
        ``since``. Treats None as "all of history"."""
        capsules = self.storage.query_capsules(since=since, limit=10_000_000)
        return len(capsules)

    def _deduplicate_active(self, reports: list[LifecycleReport]) -> None:
        score_by_id = {r.skill_id: r.contribution_score for r in reports}
        active = [
            s
            for s in self.storage.list_skills()
            if s.status == SkillStatus.ACTIVE
        ]
        if len(active) < 2:
            return
        conflicts = self.conflicts.find_skill_conflicts(active)
        seen: set[str] = set()
        for c in conflicts:
            loser = (
                c.a
                if score_by_id.get(c.a, 0) < score_by_id.get(c.b, 0)
                else c.b
            )
            if loser in seen:
                continue
            seen.add(loser)
            self.registry.set_status(
                loser,
                SkillStatus.DEPRECATED,
                reason=(
                    f"dedup conflict with {c.b if loser == c.a else c.a} "
                    f"({c.reason}); kept higher-contribution sibling"
                ),
            )
            for r in reports:
                if r.skill_id == loser:
                    r.decision = LifecycleDecision.DEPRECATE
                    r.new_status = SkillStatus.DEPRECATED
