# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Agent loop: route → render skill guidance → LLM → capsule.

Unified path: every task goes through a TaskSolver (which writes code
for MBPP / patches for SWE-Bench). When a skill matches, its guidance
is rendered into the prompt before the LLM call. No skill match → the
solver runs with just the task prompt, which IS the empty-bank
baseline by construction. Same code path either way.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from skillevo.capsule.store import CapsuleStore
from skillevo.core.config import Config, get_config
from skillevo.core.constants import NO_SKILL_SENTINEL
from skillevo.core.types import Capsule, ExecutionResult, Outcome
from skillevo.engine.solver import TaskSolver
from skillevo.observability.logger import get_logger
from skillevo.router.router import Router
from skillevo.router.selector import Selection
from skillevo.skill.registry import SkillRegistry
from skillevo.storage.sqlite_store import SQLiteStorage
from skillevo.synthesizer.bootstrap import SkillBootstrapper

logger = get_logger("engine")


@dataclass
class TaskResult:
    task_id: str | None
    selections: list[Selection]
    attempts: list[Capsule] = field(default_factory=list)
    final: ExecutionResult | None = None
    bootstrapped_skill_id: str | None = None

    @property
    def success(self) -> bool:
        return self.final is not None and self.final.outcome == Outcome.SUCCESS


class Engine:
    def __init__(
        self,
        storage: SQLiteStorage,
        cfg: Config | None = None,
        router: Router | None = None,
        capsules: CapsuleStore | None = None,
        solver: TaskSolver | None = None,
        bootstrapper: SkillBootstrapper | None = None,
    ):
        self.storage = storage
        self.cfg = cfg or get_config()
        self.router = router or Router(storage, self.cfg)
        self.capsules = capsules or CapsuleStore(storage)
        self.solver = solver or TaskSolver()
        self.bootstrapper = bootstrapper or (
            SkillBootstrapper(SkillRegistry(storage, self.cfg))
            if self.cfg.inline_bootstrap
            else None
        )
        # Training pass widens to include CANDIDATEs so synthesised
        # skills accumulate real applications; eval stays ACTIVE-only.
        self.include_candidates: bool = False
        # Benchmark runners write the authoritative capsule themselves.
        self.record_capsules: bool = True

    def run(self, task: dict) -> TaskResult:
        task_id = task.get("id")
        selections = self.router.route(
            task, include_candidates=self.include_candidates
        )
        result = TaskResult(task_id=task_id, selections=selections)
        if not selections and self.bootstrapper is not None:
            boot = self.bootstrapper.bootstrap(task)
            if boot.skill is not None:
                selections = self.router.route(task, include_candidates=True)
                result.selections = selections
                result.bootstrapped_skill_id = boot.skill.id

        # Unified path: the solver always writes the code/patch; top-1
        # selection's guidance (if any) augments the prompt.
        #
        # include_candidates is True during the loop's train pass and
        # False during eval. We reuse it as the eval/train discriminator
        # for solver temperature: low for eval (measurement stability),
        # higher for train (variance drives synth signal).
        top_skill = selections[0].skill if selections else None
        solver_temp = (
            self.cfg.temp_solver_train
            if self.include_candidates
            else self.cfg.temp_solver_eval
        )
        exec_result = self.solver.run(
            task, skill=top_skill, temperature=solver_temp
        )
        result.final = exec_result

        # Record an engine-level capsule attributed to the skill (or
        # the sentinel when no skill matched) unless the runner will
        # write the authoritative one.
        if self.record_capsules:
            skill_id = top_skill.id if top_skill else NO_SKILL_SENTINEL
            skill_version = top_skill.version if top_skill else ""
            capsule = self.capsules.record(
                skill_id=skill_id,
                skill_version=skill_version,
                task_id=task_id,
                context={
                    "tags": task.get("tags", []),
                    "triggers": task.get("triggers", []),
                },
                inputs=task.get("inputs", {}),
                result=exec_result,
            )
            result.attempts.append(capsule)
        return result
