# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Benchmark-task memorisation defence: task_id redaction in synth.

The 2026-04-28 run leaked real MBPP task IDs into the synth prompt;
Bedrock recognised them and wrote task-specific lookup tables. Post-
guidance-rewrite there are no lookup tables to detect (skills are
guidance text, not Python), but task_id redaction is still the right
thing to do — the LLM shouldn't be able to pattern-match to specific
public benchmark tasks in the trace.
"""

from __future__ import annotations

from datetime import datetime, timezone

from skillevo.core.types import Capsule, Outcome
from skillevo.synthesizer.skill_synth import _summarise_capsules


def _cap(tid: str, skill: str = "(none)") -> Capsule:
    return Capsule(
        id=f"c-{tid}",
        skill_id=skill,
        task_id=tid,
        context={"tags": ["mbpp"]},
        timestamp=datetime.now(timezone.utc),
        outcome=Outcome.FAIL,
    )


def test_summarise_capsules_redacts_real_task_ids():
    caps = [_cap("mbpp-77"), _cap("mbpp-155"), _cap("mbpp-362")]
    summary = _summarise_capsules(caps)
    assert "mbpp-77" not in summary
    assert "mbpp-155" not in summary
    assert "mbpp-362" not in summary
    assert "task=t0" in summary
    assert "task=t1" in summary
    assert "task=t2" in summary


def test_summarise_capsules_stable_token_for_same_task():
    caps = [_cap("mbpp-77"), _cap("mbpp-155"), _cap("mbpp-77")]
    summary = _summarise_capsules(caps)
    assert summary.count("task=t0") == 2
    assert summary.count("task=t1") == 1


def test_summarise_capsules_handles_missing_task_id():
    c = Capsule(
        id="x",
        skill_id="(none)",
        task_id=None,
        context={"tags": []},
        timestamp=datetime.now(timezone.utc),
    )
    summary = _summarise_capsules([c])
    assert "task=t?" in summary
