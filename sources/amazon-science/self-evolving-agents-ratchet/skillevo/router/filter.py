# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Filter retrieval hits by preconditions and hard constraints."""

from __future__ import annotations

from skillevo.core.types import Skill
from skillevo.router.retriever import RetrievalHit


class SkillFilter:
    def filter(
        self, hits: list[RetrievalHit], context: dict
    ) -> list[RetrievalHit]:
        return [h for h in hits if self._precondition_ok(h.skill, context)]

    def _precondition_ok(self, skill: Skill, context: dict) -> bool:
        for pre in skill.preconditions:
            if not _evaluate_precondition(pre, context):
                return False
        return True


def _evaluate_precondition(expr: str, context: dict) -> bool:
    """Tiny precondition DSL: ``key`` / ``key=value`` / ``has:key``.

    Looks up keys in the top-level context dict AND in ``context["inputs"]``
    when present, so skills can declare input-level requirements naturally.
    """
    expr = expr.strip()
    if not expr:
        return True
    inputs = context.get("inputs") if isinstance(context, dict) else None
    merged = {**(inputs or {}), **{k: v for k, v in context.items() if k != "inputs"}}
    if expr.startswith("has:"):
        return expr[4:].strip() in merged
    if "=" in expr:
        key, val = expr.split("=", 1)
        return str(merged.get(key.strip())) == val.strip()
    return bool(merged.get(expr))
