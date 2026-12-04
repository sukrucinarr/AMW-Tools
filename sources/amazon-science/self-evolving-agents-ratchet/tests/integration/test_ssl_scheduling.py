# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""SSL Scheduling-layer adoption (intent + io_schema).

Covers:
  * round-trip through YAML loader (unchanged for skills without intent),
  * retriever weights intent + signals_match higher than description,
  * _parse_skill_yaml sanitises intent/io_schema LLM emits.
"""

from __future__ import annotations

from pathlib import Path

from skillevo.core.types import Skill, SkillStatus
from skillevo.router.retriever import SkillRetriever
from skillevo.skill.loader import SkillLoader
from skillevo.synthesizer.skill_synth import _parse_skill_yaml


def _active(sid: str, **kwargs) -> Skill:
    return Skill(
        id=sid,
        name=kwargs.pop("name", sid),
        version="0.1.0",
        description=kwargs.pop("description", ""),
        status=SkillStatus.ACTIVE,
        **kwargs,
    )


def test_skill_roundtrips_without_intent(tmp_path: Path):
    """Legacy skills without intent load unchanged."""
    path = tmp_path / "legacy.yaml"
    path.write_text(
        "id: legacy\n"
        "name: legacy\n"
        "version: 0.1.0\n"
        "description: desc\n"
        "code: |\n"
        "  def apply(**k):\n"
        "      return {}\n"
        "status: candidate\n"
    )
    s = SkillLoader().load_from_file(path)
    assert s.intent == ""
    assert s.io_schema == {}


def test_skill_roundtrips_with_intent(tmp_path: Path):
    path = tmp_path / "new.yaml"
    path.write_text(
        "id: new\n"
        "name: new\n"
        "version: 0.1.0\n"
        "intent: Generate python source for an MBPP prompt\n"
        "io_schema:\n"
        "  inputs:\n"
        "    prompt: str\n"
        "  outputs:\n"
        "    code: str\n"
        "code: |\n"
        "  def apply(**k):\n"
        "      return {}\n"
        "status: candidate\n"
    )
    s = SkillLoader().load_from_file(path)
    assert "MBPP" in s.intent
    assert s.io_schema == {"inputs": {"prompt": "str"}, "outputs": {"code": "str"}}


def test_retriever_weights_intent_over_description():
    """A skill whose intent matches the query outranks one whose
    description merely contains the same words at bag-of-words level."""
    matching = _active(
        "match",
        name="generic",
        description="helper",
        intent="generate python source for mbpp prompt",
    )
    distractor = _active(
        "distract",
        name="generic",
        description=(
            "this skill is primarily about python source generation for "
            "prompt-style tasks like mbpp and other code benches; useful "
            "for python source prompt mbpp generation"
        ),
        # intentionally has the same tokens in description so un-weighted
        # TF-IDF would rank it similarly.
        intent="",
    )
    hits = SkillRetriever(top_k=2).retrieve(
        "generate python source for mbpp prompt",
        [matching, distractor],
    )
    assert hits, "retriever returned no hits"
    assert hits[0].skill.id == "match"


def test_parse_skill_yaml_sanitises_intent_shapes():
    yaml_text = (
        "id: s1\n"
        "name: s1\n"
        "version: 0.1.0\n"
        "intent:\n"
        "  - solve\n"
        "  - mbpp prompts\n"
        "io_schema: not a dict\n"
        "guidance:\n"
        "  applies_when: test fixture\n"
        "  key_insight: has content\n"
    )
    skill = _parse_skill_yaml(yaml_text, "sig")
    assert skill.intent == "solve mbpp prompts"
    assert skill.io_schema == {}  # dropped because not a dict
