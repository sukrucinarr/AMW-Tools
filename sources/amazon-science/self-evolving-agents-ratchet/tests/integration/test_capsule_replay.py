# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Task → capsule → replay contract, for both MBPP+ and SWE-bench.

(1) Running a task through the runner persists a well-formed capsule.
(2) Given only the capsule, we can reconstruct the full run log:
    the task inputs, the exact LLM user prompt, the parsed LLM output,
    and the model id that answered.

The Engine is mocked (it would otherwise hit Bedrock) so the test
pins the runner → capsule contract, not the LLM path. Both suites
must satisfy the same invariant — that's why they share this file.
"""

from __future__ import annotations

from pathlib import Path
from unittest import mock

from skillevo.capsule.store import CapsuleStore
from skillevo.core.constants import NO_SKILL_SENTINEL
from skillevo.core.types import (
    ExecutionResult,
    Outcome,
    Skill,
)
from skillevo.engine.engine import TaskResult
from skillevo.evaluator.datasets.mbpp import MBPPRunner, MBPPTask
from skillevo.evaluator.datasets.swebench import SWEBenchRunner, SWEBenchTask
from skillevo.llm.prompts import PROMPTS
from skillevo.router.selector import Selection


def _mbpp_task() -> MBPPTask:
    return MBPPTask(
        task_id="42",
        prompt="Write a function add(a, b) that returns a + b.",
        test_list=["assert add(1, 2) == 3", "assert add(-1, 1) == 0"],
        reference_code="def add(a, b):\n    return a + b\n",
    )


def _fake_task_result(task: MBPPTask, *, code: str, skill: Skill) -> TaskResult:
    """Simulate the Engine.run output for one MBPP+ task. The solver
    builds ``rendered_prompt`` as system + '\\n\\n' + user; the
    runner propagates that plus model_id / used_fallback into the
    capsule."""
    sys_prompt = PROMPTS["solve_code"]["system"]
    user_prompt = PROMPTS["solve_code"]["user"].format(
        prompt=task.prompt,
        example_assert=task.test_list[0],
        guidance="(none)",
    )
    rendered_prompt = sys_prompt + "\n\n" + user_prompt
    return TaskResult(
        task_id=f"mbpp-{task.task_id}",
        selections=[
            Selection(
                skill=skill,
                final_score=1.0,
                retrieval_score=0.9,
                skill_score=0.9,
            )
        ],
        final=ExecutionResult(
            outcome=Outcome.SUCCESS,
            output={
                "code": code,
                "rendered_prompt": rendered_prompt,
                "model_id": "global.anthropic.claude-opus-4-7",
                "used_fallback": False,
            },
            execution_time_ms=0.0,
            validation_passed=True,
        ),
    )


# ---------------------------------------------------------------- (1) store


def test_run_stores_full_capsule(storage):
    """Running one task through MBPPRunner produces exactly one row in
    SQLite carrying the task ids, the emitted code, and the replay IDs."""
    task = _mbpp_task()
    skill = Skill(
        id="mbpp_add",
        name="mbpp_add",
        version="0.1.0",
        description="adder",
    )
    engine = mock.Mock()
    engine.run.return_value = _fake_task_result(
        task, code="def add(a, b):\n    return a + b\n", skill=skill
    )

    runner = MBPPRunner(engine=engine, capsules=CapsuleStore(storage))
    result = runner.run([task])

    assert result.total == 1 and result.resolved == 1
    caps = storage.query_capsules(limit=10)
    assert len(caps) == 1

    c = caps[0]
    # identity
    assert c.task_id == "mbpp-42"
    assert c.skill_id == "mbpp_add" and c.skill_version == "0.1.0"
    assert c.outcome == Outcome.SUCCESS
    # task inputs preserved for grading replay
    assert c.inputs["prompt"] == task.prompt
    assert c.inputs["test_list"] == task.test_list
    assert c.inputs["example_assert"] == "assert add(1, 2) == 3"
    # parsed LLM output + replay-relevant ids
    assert c.output["code"] == "def add(a, b):\n    return a + b\n"
    assert c.output["model_id"] == "global.anthropic.claude-opus-4-7"
    assert c.output["used_fallback"] is False
    assert "Write a function add" in c.output["rendered_prompt"]


# ----------------------------------------------------- (2) reconstruct


def test_capsule_is_sufficient_to_reconstruct_run_log(storage):
    """Write a capsule, then pretend the rest of the world is gone.
    From the capsule row + the prompt library + the skills table, we
    can rebuild the complete run log: task, LLM system+user prompts,
    the parsed code, grading inputs, and which Bedrock model answered.
    """
    task = _mbpp_task()
    skill = Skill(
        id="mbpp_add",
        name="mbpp_add",
        version="0.1.0",
        description="adder",
    )
    storage.save_skill(skill)

    engine = mock.Mock()
    engine.run.return_value = _fake_task_result(
        task, code="def add(a, b):\n    return a + b\n", skill=skill
    )
    MBPPRunner(engine=engine, capsules=CapsuleStore(storage)).run([task])

    # --- replay path starts here: nothing in memory except the DB. ---
    c = storage.query_capsules(limit=10)[0]

    # Task
    replay_task = MBPPTask(
        task_id=c.inputs["task_id"],
        prompt=c.inputs["prompt"],
        test_list=c.inputs["test_list"],
        test_setup_code=c.inputs.get("setup", ""),
    )
    assert replay_task.prompt == task.prompt
    assert replay_task.test_list == task.test_list

    # Rebuild the exact system + user prompts from the prompt library
    # + the capsule's recorded inputs. These must be byte-identical to
    # what the capsule saved.
    sys_prompt = PROMPTS["solve_code"]["system"]
    user_prompt = PROMPTS["solve_code"]["user"].format(
        prompt=c.inputs["prompt"],
        example_assert=c.inputs["example_assert"],
        guidance="(none)",
    )
    assert c.output["rendered_prompt"] == sys_prompt + "\n\n" + user_prompt

    # Skill metadata: look up the row by (id, version) to recover the
    # full skill that was injected.
    stored_skill = storage.get_skill(c.skill_id)
    assert stored_skill is not None
    assert stored_skill.version == c.skill_version

    # Parsed LLM output — no Bedrock-internal exec info, just the code.
    assert c.output["code"] == "def add(a, b):\n    return a + b\n"

    # Model identity — the only fact not reconstructible from prompts +
    # skills + inputs, so it MUST be on the capsule.
    assert c.output["model_id"] == "global.anthropic.claude-opus-4-7"
    assert c.output["used_fallback"] is False


def test_capsule_without_skill_still_replays(storage):
    """A task run with no skill applied stores NO_SKILL_SENTINEL and
    still has every field needed to replay — the guidance slot is
    just empty."""
    task = _mbpp_task()
    sys_prompt = PROMPTS["solve_code"]["system"]
    user_prompt = PROMPTS["solve_code"]["user"].format(
        prompt=task.prompt,
        example_assert=task.test_list[0],
        guidance="(none)",
    )
    rendered_prompt = sys_prompt + "\n\n" + user_prompt
    tr = TaskResult(
        task_id=f"mbpp-{task.task_id}",
        selections=[],
        final=ExecutionResult(
            outcome=Outcome.SUCCESS,
            output={
                "code": "def add(a, b): return a + b",
                "rendered_prompt": rendered_prompt,
                "model_id": "global.anthropic.claude-opus-4-7",
                "used_fallback": False,
            },
            execution_time_ms=0.0,
            validation_passed=True,
        ),
    )
    engine = mock.Mock()
    engine.run.return_value = tr
    MBPPRunner(engine=engine, capsules=CapsuleStore(storage)).run([task])

    c = storage.query_capsules(limit=10)[0]
    assert c.skill_id == NO_SKILL_SENTINEL
    assert c.output["code"].startswith("def add")
    assert c.output["model_id"] == "global.anthropic.claude-opus-4-7"
    # The replay prompt is still complete — guidance was "(none)".
    assert "(none)" in c.output["rendered_prompt"]


# =============================================================
# Same contract, SWE-bench side.
# =============================================================


def _swe_task() -> SWEBenchTask:
    return SWEBenchTask(
        instance_id="django__django-42",
        repo="django/django",
        base_commit="abc123",
        problem_statement="Fix the off-by-one in foo.bar().",
        hints_text="look at utils/bar.py",
    )


_PATCH = (
    "--- a/utils/bar.py\n"
    "+++ b/utils/bar.py\n"
    "@@ -1,2 +1,2 @@\n"
    "-    return i + 2\n"
    "+    return i + 1\n"
)


def _fake_swe_task_result(
    task: SWEBenchTask, *, patch: str, skill: Skill
) -> TaskResult:
    sys_prompt = PROMPTS["solve_patch"]["system"]
    user_prompt = PROMPTS["solve_patch"]["user"].format(
        repo=task.repo,
        instance_id=task.instance_id,
        problem_statement=task.problem_statement,
        hints=task.hints_text or "(none)",
        guidance="(none)",
    )
    rendered_prompt = sys_prompt + "\n\n" + user_prompt
    return TaskResult(
        task_id=task.instance_id,
        selections=[
            Selection(
                skill=skill,
                final_score=1.0,
                retrieval_score=0.9,
                skill_score=0.9,
            )
        ],
        final=ExecutionResult(
            outcome=Outcome.SUCCESS,
            output={
                "patch": patch,
                "rendered_prompt": rendered_prompt,
                "model_id": "global.anthropic.claude-opus-4-7",
                "used_fallback": False,
            },
            execution_time_ms=0.0,
            validation_passed=True,
        ),
    )


def _patched_swe_runner(tmp_path: Path, storage, harness_passes: bool = True):
    """SWE-bench's runner calls checkout_repo + evaluate_patch_docker;
    both hit the outside world. Patch them to no-ops so the test stays
    hermetic — the point is the capsule write, not the harness."""
    task = _swe_task()
    runner = SWEBenchRunner(
        engine=mock.Mock(),
        capsules=CapsuleStore(storage),
        work_dir=tmp_path,
    )
    checkout_ctx = mock.patch(
        "skillevo.evaluator.datasets.swebench.checkout_repo",
        return_value=tmp_path,
    )
    eval_ctx = mock.patch(
        "skillevo.evaluator.datasets.swebench.evaluate_patch_docker",
        return_value={
            "instance_id": task.instance_id,
            "passed": harness_passes,
            "error": None,
        },
    )
    return task, runner, checkout_ctx, eval_ctx


def test_swe_run_stores_full_capsule(tmp_path: Path, storage):
    task, runner, checkout_ctx, eval_ctx = _patched_swe_runner(tmp_path, storage)
    skill = Skill(
        id="minimal_patch",
        name="minimal_patch",
        version="0.2.0",
        description="keep patches tight",
    )
    runner.engine.run.return_value = _fake_swe_task_result(
        task, patch=_PATCH, skill=skill
    )

    with checkout_ctx, eval_ctx:
        result = runner.run([task])

    assert result.total == 1 and result.resolved == 1
    caps = storage.query_capsules(limit=10)
    assert len(caps) == 1

    c = caps[0]
    # identity
    assert c.task_id == task.instance_id
    assert c.skill_id == "minimal_patch" and c.skill_version == "0.2.0"
    assert c.context["repo"] == "django/django"
    assert c.outcome == Outcome.SUCCESS
    # task inputs preserved for grading replay (repo + base_commit +
    # problem statement, so the harness can be re-run offline).
    assert c.inputs["repo"] == "django/django"
    assert c.inputs["base_commit"] == "abc123"
    assert c.inputs["problem_statement"] == task.problem_statement
    # parsed LLM output + replay-relevant ids
    assert c.output["patch"] == _PATCH
    assert c.output["patch_bytes"] == len(_PATCH)
    assert c.output["model_id"] == "global.anthropic.claude-opus-4-7"
    assert c.output["used_fallback"] is False
    assert "Fix the off-by-one" in c.output["rendered_prompt"]


def test_swe_capsule_is_sufficient_to_reconstruct_run_log(
    tmp_path: Path, storage
):
    task, runner, checkout_ctx, eval_ctx = _patched_swe_runner(tmp_path, storage)
    skill = Skill(
        id="minimal_patch",
        name="minimal_patch",
        version="0.2.0",
        description="keep patches tight",
    )
    storage.save_skill(skill)
    runner.engine.run.return_value = _fake_swe_task_result(
        task, patch=_PATCH, skill=skill
    )
    with checkout_ctx, eval_ctx:
        runner.run([task])

    # --- replay path: DB + prompt library only ---
    c = storage.query_capsules(limit=10)[0]

    # Task rebuilt from the capsule's inputs.
    replay_task = SWEBenchTask(
        instance_id=c.inputs["instance_id"],
        repo=c.inputs["repo"],
        base_commit=c.inputs["base_commit"],
        problem_statement=c.inputs["problem_statement"],
        hints_text=c.inputs.get("hints", ""),
    )
    assert replay_task.problem_statement == task.problem_statement

    # Rebuild the exact system + user prompts from the prompt library
    # + the capsule's recorded inputs.
    sys_prompt = PROMPTS["solve_patch"]["system"]
    user_prompt = PROMPTS["solve_patch"]["user"].format(
        repo=c.inputs["repo"],
        instance_id=c.inputs["instance_id"],
        problem_statement=c.inputs["problem_statement"],
        hints=c.inputs.get("hints") or "(none)",
        guidance="(none)",
    )
    assert c.output["rendered_prompt"] == sys_prompt + "\n\n" + user_prompt

    # Skill round-trip.
    stored_skill = storage.get_skill(c.skill_id)
    assert stored_skill is not None
    assert stored_skill.version == c.skill_version

    # Parsed LLM output (the diff, not prose / exec info).
    assert c.output["patch"] == _PATCH

    # Model identity — not recoverable elsewhere.
    assert c.output["model_id"] == "global.anthropic.claude-opus-4-7"
    assert c.output["used_fallback"] is False


def test_swe_capsule_without_skill_still_replays(tmp_path: Path, storage):
    task, runner, checkout_ctx, eval_ctx = _patched_swe_runner(tmp_path, storage)
    sys_prompt = PROMPTS["solve_patch"]["system"]
    user_prompt = PROMPTS["solve_patch"]["user"].format(
        repo=task.repo,
        instance_id=task.instance_id,
        problem_statement=task.problem_statement,
        hints=task.hints_text,
        guidance="(none)",
    )
    rendered_prompt = sys_prompt + "\n\n" + user_prompt
    runner.engine.run.return_value = TaskResult(
        task_id=task.instance_id,
        selections=[],
        final=ExecutionResult(
            outcome=Outcome.SUCCESS,
            output={
                "patch": _PATCH,
                "rendered_prompt": rendered_prompt,
                "model_id": "global.anthropic.claude-opus-4-7",
                "used_fallback": False,
            },
            execution_time_ms=0.0,
            validation_passed=True,
        ),
    )
    with checkout_ctx, eval_ctx:
        runner.run([task])

    c = storage.query_capsules(limit=10)[0]
    assert c.skill_id == NO_SKILL_SENTINEL
    assert c.output["patch"] == _PATCH
    assert c.output["model_id"] == "global.anthropic.claude-opus-4-7"
    assert "(none)" in c.output["rendered_prompt"]
