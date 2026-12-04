# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""TaskSolver: the single LLM call that writes code or patch.

Every task goes through the solver. If the router matched a skill,
that skill's guidance is rendered into the user prompt before the
LLM call. If no skill matched, the solver runs on the raw task —
which IS the empty-bank baseline.

  * ``TaskSolver`` — canonical path.
  * ``CachedTaskSolver`` — read-through disk cache. Cache key
    includes skill id + guidance hash so swapping in a new skill
    correctly invalidates.
"""

from __future__ import annotations

import hashlib
import re

from skillevo.core.types import ExecutionResult, Outcome, Skill
from skillevo.llm.client import LLMClient, get_llm_client
from skillevo.llm.prompts import PROMPTS
from skillevo.observability.logger import get_logger

logger = get_logger("engine.solver")


class TaskSolver:
    def __init__(self, llm: LLMClient | None = None):
        self.llm = llm or get_llm_client()

    def cache_key(
        self, task: dict, *, skill: Skill | None = None
    ) -> tuple[str, str, str, str, str]:
        """Return cache key components without calling the LLM. When a
        skill is passed, its id + guidance hash participate in the key
        so different skills produce different cache entries."""
        suite = _infer_suite(task)
        if suite == "swebench":
            prompt_text, input_text = self._swebench_texts(task, skill)
        else:
            prompt_text, input_text = self._code_texts(task, skill)
        task_id = str(task.get("id") or "(none)")
        model_id = getattr(self.llm, "model_id", None) or getattr(
            self.llm, "backend", "?"
        )
        return task_id, suite, model_id, prompt_text, input_text

    def run(
        self,
        task: dict,
        *,
        skill: Skill | None = None,
        temperature: float | None = None,
    ) -> ExecutionResult:
        """Solve a task. ``temperature`` is plumbed through to the LLM
        call; None falls back to the Bedrock default (1.0). The Engine
        picks a low temp for eval and a higher temp for train."""
        suite = _infer_suite(task)
        try:
            if suite == "swebench":
                return self._run_swebench(task, skill, temperature=temperature)
            return self._run_code(task, skill, temperature=temperature)
        except Exception as exc:  # noqa: BLE001 — LLM boundary
            logger.warning("solver LLM failed: %s", exc)
            return ExecutionResult(
                outcome=Outcome.FAIL,
                output=None,
                error=f"solver error: {exc}",
                execution_time_ms=0.0,
            )

    # -- code-gen (MBPP / MBPP+) ----------------------------------------

    def _code_texts(
        self, task: dict, skill: Skill | None
    ) -> tuple[str, str]:
        inputs = task.get("inputs") or {}
        task_id = str(task.get("id") or "(none)")
        prompt = inputs.get("prompt") or task.get("description", "")
        example_assert = inputs.get("example_assert") or ""
        guidance = _render_guidance(skill)
        tpl = PROMPTS["solve_code"]
        user = tpl["user"].format(
            prompt=prompt or "(no prompt provided)",
            example_assert=example_assert or "(none)",
            guidance=guidance or "(none)",
        )
        prompt_text = tpl["system"] + "\n\n" + user
        skill_key = skill.id + "|" + _guidance_hash(skill) if skill else ""
        input_text = f"{task_id}||{prompt}||{example_assert}||{skill_key}"
        return prompt_text, input_text

    def _run_code(
        self,
        task: dict,
        skill: Skill | None,
        *,
        temperature: float | None = None,
    ) -> ExecutionResult:
        prompt_text, _ = self._code_texts(task, skill)
        tpl = PROMPTS["solve_code"]
        system = tpl["system"]
        user = prompt_text[len(system) + 2 :]
        kw = {"temperature": temperature} if temperature is not None else {}
        resp = self.llm.complete(user, system=system, **kw)
        code = _strip_fence(resp.text)
        # model_id / used_fallback are the only facts not recoverable
        # from (PROMPTS + task_id + skill_id,version). Worth storing.
        replay = {"model_id": resp.model_id, "used_fallback": resp.used_fallback}
        if not code.strip():
            return ExecutionResult(
                outcome=Outcome.FAIL,
                output={"code": "", "rendered_prompt": prompt_text, **replay},
                error="solver returned empty code",
                execution_time_ms=0.0,
            )
        return ExecutionResult(
            outcome=Outcome.SUCCESS,
            output={"code": code, "rendered_prompt": prompt_text, **replay},
            execution_time_ms=0.0,
            validation_passed=None,
        )

    # -- patch (SWE-Bench) ----------------------------------------------

    def _swebench_texts(
        self, task: dict, skill: Skill | None
    ) -> tuple[str, str]:
        inputs = task.get("inputs") or {}
        task_id = str(task.get("id") or "(none)")
        tpl = PROMPTS["solve_patch"]
        repo = inputs.get("repo", "?")
        instance_id = inputs.get("instance_id", task.get("id", "?"))
        problem = inputs.get(
            "problem_statement", task.get("description", "")
        ) or "(no problem statement provided)"
        hints = inputs.get("hints") or "(none)"
        guidance = _render_guidance(skill)
        user = tpl["user"].format(
            repo=repo,
            instance_id=instance_id,
            problem_statement=problem,
            hints=hints,
            guidance=guidance or "(none)",
        )
        prompt_text = tpl["system"] + "\n\n" + user
        skill_key = skill.id + "|" + _guidance_hash(skill) if skill else ""
        input_text = (
            f"{task_id}||{repo}||{instance_id}||{problem}||{hints}||{skill_key}"
        )
        return prompt_text, input_text

    def _run_swebench(
        self,
        task: dict,
        skill: Skill | None,
        *,
        temperature: float | None = None,
    ) -> ExecutionResult:
        prompt_text, _ = self._swebench_texts(task, skill)
        tpl = PROMPTS["solve_patch"]
        system = tpl["system"]
        user = prompt_text[len(system) + 2 :]
        kw = {"temperature": temperature} if temperature is not None else {}
        resp = self.llm.complete(user, system=system, **kw)
        patch = _strip_fence(resp.text)
        replay = {"model_id": resp.model_id, "used_fallback": resp.used_fallback}
        if not patch.strip():
            return ExecutionResult(
                outcome=Outcome.FAIL,
                output={"patch": "", "rendered_prompt": prompt_text, **replay},
                error="solver returned empty patch",
                execution_time_ms=0.0,
            )
        return ExecutionResult(
            outcome=Outcome.SUCCESS,
            output={"patch": patch, "rendered_prompt": prompt_text, **replay},
            execution_time_ms=0.0,
            validation_passed=None,
        )


class CachedTaskSolver:
    """Read-through disk cache for (task, skill?) → response.

    Skill id + guidance hash participate in the cache key, so picking a
    different skill (or editing an existing skill's guidance) correctly
    invalidates. Loop uses this for the eval pass only; training pass
    goes through the uncached policy so synth sees fresh variance.
    """

    def __init__(self, inner, cache, *, dataset_key: str | None = None):
        self.inner = inner
        self.cache = cache
        self.dataset_key = dataset_key

    def cache_key(self, task, *, skill: Skill | None = None):
        return self.inner.cache_key(task, skill=skill)

    def run(
        self,
        task,
        *,
        skill: Skill | None = None,
        temperature: float | None = None,
    ):
        task_id, inferred_ds, model_id, prompt_text, input_text = (
            self.inner.cache_key(task, skill=skill)
        )
        dataset_key = self.dataset_key or inferred_ds
        hit = self.cache.get(
            task_id=task_id,
            dataset_key=dataset_key,
            model_id=model_id,
            prompt_text=prompt_text,
            input_text=input_text,
        )
        if hit is not None:
            return hit
        result = self.inner.run(task, skill=skill, temperature=temperature)
        self.cache.put(
            task_id=task_id,
            dataset_key=dataset_key,
            model_id=model_id,
            prompt_text=prompt_text,
            input_text=input_text,
            result=result,
        )
        return result


# ---------------------------------------------------------------- helpers


def _render_guidance(skill: Skill | None) -> str:
    """Render a Skill's Guidance into a markdown prose block for
    injection into the LLM user prompt. Empty sub-fields are skipped.
    Returns empty string if ``skill`` is None or has no guidance."""
    if skill is None:
        return ""
    g = skill.guidance
    parts: list[str] = []
    header = f"Skill `{skill.id}` (version {skill.version}):"
    if g.applies_when:
        parts.append(f"Applies when: {g.applies_when}")
    if g.key_insight:
        parts.append(f"Key insight: {g.key_insight}")
    if g.common_pitfalls:
        bullets = "\n".join(f"  - {p}" for p in g.common_pitfalls)
        parts.append(f"Common pitfalls:\n{bullets}")
    if g.verify_before_returning:
        parts.append(f"Verify before returning: {g.verify_before_returning}")
    if not parts:
        return ""
    return header + "\n" + "\n".join(parts)


def _guidance_hash(skill: Skill | None) -> str:
    """Stable short hash of a skill's guidance content — for cache keys."""
    if skill is None:
        return ""
    g = skill.guidance
    blob = "\n".join(
        [g.applies_when, g.key_insight, *g.common_pitfalls, g.verify_before_returning]
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:12]


def _infer_suite(task: dict) -> str:
    tokens = set()
    for f in ("tags", "triggers"):
        v = task.get(f)
        if isinstance(v, list):
            tokens.update(t for t in v if isinstance(t, str))
    if "swebench" in tokens:
        return "swebench"
    return "code"


_FENCE_RE = re.compile(
    r"```(?:python|py|diff|patch)?\s*\n(.*?)```",
    flags=re.DOTALL | re.IGNORECASE,
)


def _strip_fence(text: str) -> str:
    if not text:
        return ""
    m = _FENCE_RE.search(text)
    if m:
        return m.group(1).strip()
    return text.strip()
