# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Unit tests for the MBPP+ integration.

The subprocess eval path is real (it's just Python running Python), so
these tests exercise the full pipeline end-to-end without any mocks for
the evaluation step. The HuggingFace loader is never called — tasks are
hand-built and passed directly to the runner.
"""

from __future__ import annotations

from unittest import mock

from skillevo.capsule.store import CapsuleStore
from skillevo.evaluator.datasets.mbpp import (
    MBPPRunner,
    MBPPTask,
    _coerce_list,
    _extract_code,
    _normalize_row,
    _strip_fence,
    evaluate_code,
    select_tasks,
)


def _mk(task_id: str = "1", *, bad: bool = False) -> MBPPTask:
    return MBPPTask(
        task_id=task_id,
        prompt="Return the sum of two numbers.",
        test_list=[
            "assert add(1, 2) == 3",
            "assert add(-1, 1) == 0",
        ],
        reference_code="def add(a, b):\n    return a + b\n",
    )


# ---------------------------------------------------------------- normalization


def test_to_agent_task_does_not_leak_full_test_list():
    """Regression for the 2026-04-28 leak: a synthesised skill read
    kwargs['tests'] from inputs, built a lookup table keyed on the
    assert args, and scored 0.99 without solving anything. Inputs
    must expose at most one example assert — the full test_list stays
    with the grader."""
    task = _mk()
    agent_task = task.to_agent_task()
    inputs = agent_task["inputs"]
    assert "tests" not in inputs, (
        "leaking full test_list to the agent enables lookup-table exploits"
    )
    # One example assert is fine (standard MBPP convention for signature
    # disambiguation) — just not the whole grading set.
    assert inputs["example_assert"] == task.test_list[0]
    assert len(task.test_list) > 1  # sanity: the fixture has more than 1
    # Full list is preserved on the task object for the runner.
    assert task.test_list == [
        "assert add(1, 2) == 3",
        "assert add(-1, 1) == 0",
    ]


def test_coerce_list_handles_all_shapes():
    assert _coerce_list(["a", "b"]) == ["a", "b"]
    assert _coerce_list('["x","y"]') == ["x", "y"]
    assert _coerce_list("assert foo()") == ["assert foo()"]
    assert _coerce_list(None) == []
    assert _coerce_list(42) == []


def test_normalize_row_keeps_test_block_intact():
    """MBPP+ `test` column contains imports, helper defs, and asserts.
    Splitting into bare asserts drops the helpers and corrupts
    multi-line asserts. The loader stores the whole block as one
    element so "\\n".join(test_list) roundtrips the original script
    verbatim into tests.py."""
    block = (
        "import numpy as np\n"
        "\n"
        "def assertion(out, exp):\n"
        "    assert out == exp\n"
        "\n"
        "assert g() == 2\n"
        "assertion(g() + 0, 2)\n"
    )
    row = {
        "task_id": 7,
        "prompt": "do a thing",
        "canonical_solution": "def g(): return 2",
        "test": block,
    }
    t = _normalize_row(row)
    assert t.task_id == "7"
    # Single element preserving the original script.
    assert t.test_list == [block]
    assert "import numpy" in t.test_list[0]
    assert "def assertion" in t.test_list[0]


def test_first_assert_line_pulls_assert_from_plus_block():
    from skillevo.evaluator.datasets.mbpp import _first_assert_line

    block = (
        "import numpy as np\n"
        "def assertion(out, exp):\n"
        "    assert out == exp\n"
        "assert add(1, 2) == 3\n"
        "assertion(add(0, 0), 0)\n"
    )
    assert _first_assert_line([block]) == "assert add(1, 2) == 3"


def test_first_assert_line_handles_vanilla_mbpp_list():
    from skillevo.evaluator.datasets.mbpp import _first_assert_line

    assert (
        _first_assert_line(["assert f(1) == 1", "assert f(2) == 4"])
        == "assert f(1) == 1"
    )
    assert _first_assert_line([]) == ""


# ---------------------------------------------------------------------- select


def test_select_tasks_deterministic():
    tasks = [_mk(str(i)) for i in range(20)]
    a = [t.task_id for t in select_tasks(tasks, n=5, seed=7)]
    b = [t.task_id for t in select_tasks(tasks, n=5, seed=7)]
    assert a == b
    assert len(a) == 5


def test_select_tasks_returns_all_when_n_ge_total():
    tasks = [_mk(str(i)) for i in range(3)]
    out = select_tasks(tasks, n=50, seed=1)
    assert {t.task_id for t in out} == {"0", "1", "2"}


# -------------------------------------------------------------------- evaluate


def test_evaluate_code_pass_on_correct_implementation():
    task = _mk()
    result = evaluate_code(task, "def add(a, b):\n    return a + b\n", timeout=5)
    assert result["passed"] is True
    assert result["error"] is None
    assert result["n_tests"] == 2


def test_evaluate_code_fail_on_wrong_output():
    task = _mk()
    result = evaluate_code(task, "def add(a, b):\n    return a - b\n", timeout=5)
    assert result["passed"] is False
    assert "AssertionError" in (result["error"] or "") or result["error"]


def test_evaluate_code_fail_on_syntax_error():
    task = _mk()
    result = evaluate_code(task, "def add(a, b)\n    return a + b\n", timeout=5)
    assert result["passed"] is False
    assert result["error"]


def test_evaluate_code_empty_candidate_short_circuits():
    task = _mk()
    result = evaluate_code(task, "   \n", timeout=5)
    assert result["passed"] is False
    assert "empty" in result["error"]


def test_evaluate_code_timeout_kills_infinite_loop():
    task = _mk()
    code = "def add(a, b):\n    while True:\n        pass\n"
    result = evaluate_code(task, code, timeout=1)
    assert result["passed"] is False
    assert "timeout" in result["error"].lower()


def test_evaluate_code_uses_challenge_tests_when_requested():
    task = MBPPTask(
        task_id="99",
        prompt="",
        test_list=["assert sq(2) == 4"],
        challenge_test_list=["assert sq(-3) == 9"],
    )
    # Only handles positives — challenge test should flip pass/fail.
    code = "def sq(x):\n    assert x >= 0\n    return x * x\n"
    ok = evaluate_code(task, code, timeout=5, use_challenge_tests=False)
    assert ok["passed"] is True
    fail = evaluate_code(task, code, timeout=5, use_challenge_tests=True)
    assert fail["passed"] is False


# ---------------------------------------------------------- code-extract helpers


def test_strip_fence_pulls_python_block():
    text = "here you go:\n```python\nprint(1)\n```\nhope that helps"
    assert _strip_fence(text) == "print(1)"


def test_strip_fence_handles_unlabeled_fence():
    text = "```\ndef f(): return 1\n```"
    assert "def f" in _strip_fence(text)


def test_strip_fence_returns_text_when_no_fence():
    assert _strip_fence("def f(): return 1") == "def f(): return 1"


def test_extract_code_from_task_result_dict_code_key():
    from skillevo.core.types import ExecutionResult, Outcome as Oc
    from skillevo.engine.engine import TaskResult

    tr = TaskResult(
        task_id="mbpp-1",
        selections=[],
        final=ExecutionResult(
            outcome=Oc.SUCCESS,
            output={"code": "def add(a, b): return a + b"},
            execution_time_ms=0.0,
            validation_passed=True,
        ),
    )
    assert "def add" in _extract_code(tr)


def test_extract_code_from_fenced_text():
    from skillevo.core.types import ExecutionResult, Outcome as Oc
    from skillevo.engine.engine import TaskResult

    tr = TaskResult(
        task_id="mbpp-1",
        selections=[],
        final=ExecutionResult(
            outcome=Oc.SUCCESS,
            output={"text": "```python\ndef f():\n    return 1\n```"},
            execution_time_ms=0.0,
            validation_passed=True,
        ),
    )
    assert _extract_code(tr).strip().startswith("def f")


# --------------------------------------------------------------- edge cases


def test_runner_on_empty_task_list_returns_zero(storage):
    runner = MBPPRunner(engine=mock.Mock(), capsules=CapsuleStore(storage))
    result = runner.run([])
    assert result.total == 0
    assert result.resolved == 0
    assert result.pass_at_1 == 0.0
    assert storage.query_capsules(limit=10) == []
