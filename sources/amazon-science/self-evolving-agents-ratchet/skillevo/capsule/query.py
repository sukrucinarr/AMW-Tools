# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Read-path for capsules. Thin wrapper with convenient filters."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from skillevo.core.types import Capsule, Outcome
from skillevo.storage.sqlite_store import SQLiteStorage


class CapsuleQuery:
    def __init__(self, storage: SQLiteStorage):
        self.storage = storage

    def for_skill(
        self,
        skill_id: str,
        *,
        since: datetime | None = None,
        outcome: Outcome | None = None,
        limit: int = 500,
    ) -> list[Capsule]:
        return self.storage.query_capsules(
            skill_id=skill_id,
            outcome=outcome.value if outcome else None,
            since=since,
            limit=limit,
        )

    def recent(self, days: int = 7, limit: int = 500) -> list[Capsule]:
        since = datetime.now(timezone.utc) - timedelta(days=days)
        return self.storage.query_capsules(since=since, limit=limit)

    def failures_for_skill(
        self, skill_id: str, *, days: int | None = None, limit: int = 200
    ) -> list[Capsule]:
        since = (
            datetime.now(timezone.utc) - timedelta(days=days) if days else None
        )
        return self.storage.query_capsules(
            skill_id=skill_id, outcome=Outcome.FAIL.value, since=since, limit=limit
        )

    def hard_cases(
        self,
        *,
        since: datetime | None = None,
        min_round_idx: int | None = None,
        limit: int = 5000,
        known_error_heads: set[str] | None = None,
    ) -> list[Capsule]:
        """Return failure capsules that are likely to teach the synthesiser
        something new.

        Two signals of "hardness":
          * **contradiction** — this task has both a FAIL and a SUCCESS
            capsule somewhere in the window. Something *can* solve it,
            so a new skill has a concrete model to beat.
          * **novelty** — the capsule's first-line-of-error doesn't
            appear in ``known_error_heads`` (the set of heads that the
            last synth round already clustered on). Prevents us from
            re-synthesising the same pattern twice.

        Both signals are OR-ed: a capsule qualifies if it is a FAIL and
        satisfies either. Returns up to ``limit`` capsules, newest first.
        ``min_round_idx`` is the primary window filter (rounds-based);
        ``since`` is a legacy secondary floor kept for callers that
        can't produce a round index.
        """
        capsules = self.storage.query_capsules(
            since=since, min_round_idx=min_round_idx, limit=limit
        )
        # Build the contradiction set: task_ids that have both outcomes.
        by_task: dict[str, set[Outcome]] = {}
        for c in capsules:
            if c.task_id is None:
                continue
            by_task.setdefault(c.task_id, set()).add(c.outcome)
        contradiction_tasks = {
            tid
            for tid, outs in by_task.items()
            if Outcome.FAIL in outs and Outcome.SUCCESS in outs
        }
        out: list[Capsule] = []
        for c in capsules:
            if c.outcome != Outcome.FAIL:
                continue
            head = _error_head(c.error)
            is_novel = known_error_heads is not None and head not in known_error_heads
            is_contradiction = c.task_id in contradiction_tasks
            if is_novel or is_contradiction:
                out.append(c)
        return out


_TRACEBACK_HEADERS = (
    "Traceback (most recent call last):",
    "Traceback (most recent call last): ",
)


def _error_head(err: str | None) -> str:
    """Extract a cluster-key signature from a captured error string.

    Shared by hard-case filtering (this module) and synth clustering
    (``synthesizer.skill_synth``) so both agree on what counts as
    "the same error".

    Python tracebacks all start with ``Traceback (most recent call
    last):`` — using the first line buckets every traceback into one
    cluster. Walk bottom-up for the last exception-looking line
    (``ExceptionName: <msg>``); fall back to the first non-header
    line if nothing matches. Capped at 120 chars.
    """
    if not err:
        return ""
    lines = [ln.rstrip() for ln in err.splitlines() if ln.strip()]
    if not lines:
        return ""
    for line in reversed(lines):
        stripped = line.lstrip()
        if stripped.startswith(_TRACEBACK_HEADERS):
            continue
        if stripped.startswith(("File ", "  File ")):
            continue
        first_word = stripped.split(":", 1)[0].split()[0] if stripped else ""
        if first_word and first_word[0].isupper() and first_word.isidentifier():
            return stripped[:120]
    for line in lines:
        if not line.lstrip().startswith(_TRACEBACK_HEADERS):
            return line.lstrip()[:120]
    return lines[0][:120]
