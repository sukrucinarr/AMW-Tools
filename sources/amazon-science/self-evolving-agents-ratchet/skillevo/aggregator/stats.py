# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Turn capsules into per-skill SkillStats rows."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from skillevo.aggregator.scoring import (
    combined_score,
    recency_weight,
    wilson_lower_bound,
)
from skillevo.core.config import Config, get_config
from skillevo.core.types import Capsule, Outcome, SkillStats
from skillevo.storage.sqlite_store import SQLiteStorage

_MAX_CONTEXTS = 10


class StatsAggregator:
    def __init__(self, storage: SQLiteStorage, cfg: Config | None = None):
        self.storage = storage
        self.cfg = cfg or get_config()

    def recompute_all(self) -> dict[str, SkillStats]:
        out: dict[str, SkillStats] = {}
        for skill in self.storage.list_skills():
            out[skill.id] = self.recompute_for_skill(skill.id)
        return out

    def recompute_for_skill(self, skill_id: str) -> SkillStats:
        capsules = self.storage.query_capsules(skill_id=skill_id, limit=10_000)
        stats = _from_capsules(skill_id, capsules, self.cfg)
        self.storage.save_stats(stats)
        return stats


def _from_capsules(
    skill_id: str, capsules: list[Capsule], cfg: Config
) -> SkillStats:
    now = datetime.now(timezone.utc)
    cutoff_30 = now - timedelta(days=30)
    cutoff_7 = now - timedelta(days=7)

    total = len(capsules)
    success = sum(1 for c in capsules if c.outcome == Outcome.SUCCESS)
    fail = sum(1 for c in capsules if c.outcome == Outcome.FAIL)
    skip = sum(1 for c in capsules if c.outcome == Outcome.SKIPPED)

    rate_30 = _rate(capsules, cutoff_30)
    rate_7 = _rate(capsules, cutoff_7)

    avg_ms = (
        sum(c.execution_time_ms for c in capsules) / total if total else 0.0
    )

    last_used = max((c.timestamp for c in capsules), default=None)
    last_success = max(
        (c.timestamp for c in capsules if c.outcome == Outcome.SUCCESS),
        default=None,
    )
    last_used_round = max(
        (
            int(c.metadata.get("round_idx"))
            for c in capsules
            if isinstance(c.metadata, dict)
            and isinstance(c.metadata.get("round_idx"), int)
        ),
        default=-1,
    )

    wilson = wilson_lower_bound(success, success + fail)
    rec = recency_weight(
        last_success,
        half_life_days=cfg.recency_half_life_days,
        now=now,
    )
    score = combined_score(
        wilson,
        rec,
        wilson_weight=cfg.score_wilson_weight,
        recency_weight=cfg.score_recency_weight,
    )

    contexts_success = _top_contexts(
        [c for c in capsules if c.outcome == Outcome.SUCCESS]
    )
    contexts_fail = _top_contexts(
        [c for c in capsules if c.outcome == Outcome.FAIL]
    )

    return SkillStats(
        skill_id=skill_id,
        total_applications=total,
        success_count=success,
        fail_count=fail,
        skip_count=skip,
        recent_30d_success_rate=rate_30,
        recent_7d_success_rate=rate_7,
        avg_execution_time_ms=avg_ms,
        last_used=last_used,
        last_success=last_success,
        last_used_round=last_used_round,
        score=score,
        contexts_success=contexts_success,
        contexts_fail=contexts_fail,
    )


def _rate(capsules: list[Capsule], cutoff: datetime) -> float:
    window = [c for c in capsules if c.timestamp >= cutoff]
    window = [c for c in window if c.outcome in (Outcome.SUCCESS, Outcome.FAIL)]
    if not window:
        return 0.0
    return sum(1 for c in window if c.outcome == Outcome.SUCCESS) / len(window)


def _top_contexts(capsules: list[Capsule]) -> list[str]:
    counts: dict[str, int] = {}
    for c in capsules:
        for tok in _context_tokens(c.context):
            counts[tok] = counts.get(tok, 0) + 1
    return [
        tok
        for tok, _ in sorted(counts.items(), key=lambda kv: -kv[1])[:_MAX_CONTEXTS]
    ]


def _context_tokens(context: dict) -> list[str]:
    tokens: list[str] = []
    for k, v in context.items():
        if isinstance(v, str):
            tokens.append(f"{k}:{v[:40]}")
        elif isinstance(v, (list, tuple)):
            tokens.extend(f"{k}:{x}" for x in v if isinstance(x, str))
    return tokens
