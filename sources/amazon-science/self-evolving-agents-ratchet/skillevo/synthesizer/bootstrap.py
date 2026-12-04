# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Inline skill bootstrap for online cold-misses.

When the router returns no skills for a task, batch synthesis (``skillevo
synth skills``) is too slow: it waits for ``min_cluster_size`` failure
capsules before acting. In online use that means the first N users on a
novel task all get a ``FallbackPolicy`` no-op.

``SkillBootstrapper`` fills the gap. Given a task dict, it asks the LLM
for a YAML skill, validates it through ``SkillLoader`` (same path seed
YAMLs take), and registers it as ``status=CANDIDATE``. The agent then
re-routes and executes. Validation tests + Wilson-LB still gate
promotion to ``ACTIVE``, so inline bootstrap only changes *availability*,
not the blessing criterion.

Design choice: we do **not** share code with ``SkillSynthesizer`` because
the inputs differ. ``SkillSynthesizer`` consumes a cluster of failure
capsules (what keeps breaking?); ``SkillBootstrapper`` consumes a single
task spec (what is this task asking for?). They share the ``_parse_skill_yaml``
helper to keep YAML hygiene consistent.
"""

from __future__ import annotations

from dataclasses import dataclass

from skillevo.core.config import Config, get_config
from skillevo.core.exceptions import SkillValidationError
from skillevo.core.types import Skill
from skillevo.llm.client import LLMClient, get_llm_client
from skillevo.llm.prompts import PROMPTS
from skillevo.observability.logger import get_logger
from skillevo.skill.registry import SkillRegistry
from skillevo.synthesizer.skill_synth import _parse_skill_yaml

logger = get_logger("synthesizer.bootstrap")


@dataclass
class BootstrapResult:
    skill: Skill | None
    error: str | None = None


class SkillBootstrapper:
    """Create a single CANDIDATE skill from a task spec (inline path)."""

    def __init__(
        self,
        registry: SkillRegistry,
        llm: LLMClient | None = None,
        cfg: Config | None = None,
    ):
        self.registry = registry
        self.llm = llm or get_llm_client()
        self.cfg = cfg or get_config()

    def bootstrap(self, task: dict) -> BootstrapResult:
        description = task.get("description", "")
        inputs = task.get("inputs", {}) or {}
        triggers = task.get("triggers", []) or []
        tags = task.get("tags", []) or []
        if not description and not inputs:
            return BootstrapResult(skill=None, error="task has no description or inputs")

        tpl = PROMPTS["bootstrap_skill"]
        user = tpl["user"].format(
            description=description or "(no description)",
            input_keys=", ".join(sorted(inputs.keys())) or "(no inputs)",
            triggers=", ".join(sorted(set(triggers) | set(tags))) or "(none)",
        )
        try:
            response = self.llm.complete(
                user, system=tpl["system"], temperature=self.cfg.temp_bootstrap
            )
        except Exception as exc:
            logger.warning("bootstrap LLM call failed: %s", exc)
            return BootstrapResult(skill=None, error=f"llm: {exc}")

        try:
            skill = _parse_skill_yaml(
                response.text, signature=f"bootstrap::{task.get('id', '?')}"
            )
        except SkillValidationError as exc:
            logger.warning("bootstrap rejected malformed YAML: %s", exc)
            return BootstrapResult(skill=None, error=str(exc))

        try:
            self.registry.add_skill(skill, persist_to_disk=False)
        except SkillValidationError as exc:
            logger.warning("bootstrap skill failed registry validation: %s", exc)
            return BootstrapResult(skill=None, error=str(exc))

        self.registry.storage.append_audit(
            "skill_bootstrapped",
            {"skill_id": skill.id, "task_id": task.get("id")},
        )
        logger.info("bootstrapped skill %s for task %s", skill.id, task.get("id"))
        return BootstrapResult(skill=skill, error=None)
