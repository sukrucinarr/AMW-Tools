# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Suite / language identifiers are stripped from the retrieval query
and from the skill's describe surface.

The 2026-04-28 MBPP+ run produced a synthesised skill with
``signals_match=["mbpp", "codegen", "python", "function", "assert", "def "]``.
Because every MBPP task's query text contains the literal word "mbpp"
(from its ``tags``/``triggers``), the skill retrieved on **every**
task — turning scheduling into default dispatch. The TF-IDF filter
now ignores benchmark + language tokens on both sides of the cosine.
"""

from __future__ import annotations

from skillevo.core.types import Skill, SkillStatus
from skillevo.router.router import _filter_suite_tags, _task_to_query
from skillevo.router.retriever import SkillRetriever, _describe


def _active(sid: str, **kwargs) -> Skill:
    return Skill(
        id=sid,
        name=kwargs.pop("name", sid),
        version="0.1.0",
        description=kwargs.pop("description", ""),
        status=SkillStatus.ACTIVE,
        **kwargs,
    )


def test_filter_suite_tags_drops_benchmark_names():
    inp = ["mbpp", "sort", "python", "reverse_list", "swebench"]
    assert _filter_suite_tags(inp) == ["sort", "reverse_list"]


def test_filter_suite_tags_case_insensitive():
    assert _filter_suite_tags(["MBPP", "Python", "Sort"]) == ["Sort"]


def test_filter_handles_non_string_entries():
    # Mixed-type list should just drop non-strings, not crash.
    assert _filter_suite_tags(["mbpp", 42, None, "sort"]) == ["sort"]


def test_task_to_query_excludes_suite_tags():
    task = {
        "description": "Sort a list",
        "tags": ["mbpp"],
        "triggers": ["mbpp", "python_code"],
    }
    q = _task_to_query(task)
    assert "Sort a list" in q
    assert "mbpp" not in q.lower()
    assert "python" not in q.lower()


def test_task_to_query_keeps_real_content_tokens():
    """The filter must not strip legitimate task-shape words just
    because they happened to appear in the stopword list."""
    task = {
        "description": "Write a function that reverses a list",
        "tags": ["list_reversal", "mbpp"],  # benchmark token filtered, shape kept
        "triggers": [],
    }
    q = _task_to_query(task)
    assert "reverses" in q
    assert "list_reversal" in q
    assert "mbpp" not in q.lower()


def test_describe_strips_suite_tokens_from_signals_and_tags():
    s = _active(
        "sort_skill",
        intent="Sort a list of integers",
        signals_match=["mbpp", "sort", "python"],
        tags=["mbpp", "list_sorting"],
        description="Generic code",
    )
    desc = _describe(s).lower()
    assert "sort" in desc
    assert "list_sorting" in desc
    # "mbpp" tokens were filtered out of signals AND tags.
    # They may still appear in description/name prose — those are
    # author-written free text, not the scheduling surface. We only
    # filter the controlled fields.
    # But importantly the signals_match repeats (weight 3x) should
    # NOT keep amplifying "mbpp".
    assert desc.count("mbpp") == 0


def test_retriever_no_longer_matches_every_mbpp_task():
    """A skill with signals_match=["mbpp"] alone used to win retrieval
    for every MBPP task because _task_to_query also emitted "mbpp" as a
    query token. Post-filter, both sides drop it, so the skill has
    zero content overlap with task prompts and retrieves nothing."""
    universal = _active(
        "universal_mbpp",
        intent="",
        signals_match=["mbpp"],
        tags=["mbpp"],
        name="generic",
        description="",
    )
    specific = _active(
        "list_reverser",
        intent="Reverse a list",
        signals_match=["reverse", "list"],
        tags=[],
        name="list reverser",
        description="reverses a list in place",
    )
    tasks = [
        {
            "description": "Sort a list of integers",
            "tags": ["mbpp"],
            "triggers": ["mbpp"],
        },
        {
            "description": "Reverse a given list",
            "tags": ["mbpp"],
            "triggers": ["mbpp"],
        },
        {
            "description": "Find fibonacci number",
            "tags": ["mbpp"],
            "triggers": ["mbpp"],
        },
    ]
    r = SkillRetriever(top_k=5)
    for task in tasks:
        q = _task_to_query(task)
        hits = r.retrieve(q, [universal, specific])
        if hits:
            # If anything matched, it must be the legitimate one — the
            # universal skill never wins on benchmark-name alone.
            assert all(h.skill.id != "universal_mbpp" for h in hits), task
