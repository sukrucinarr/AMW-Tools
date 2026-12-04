# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
from pathlib import Path

from skillevo.skill.loader import SkillLoader


def test_load_guidance_skill(tmp_path: Path):
    (tmp_path / "s.yaml").write_text(
        "id: demo\n"
        "name: demo\n"
        "version: 0.1.0\n"
        "intent: Solve demo tasks\n"
        "signals_match: [demo]\n"
        "guidance:\n"
        "  applies_when: For demo-shaped problems\n"
        "  common_pitfalls:\n"
        "    - forgetting the edge case\n"
    )
    s = SkillLoader().load_from_file(tmp_path / "s.yaml")
    assert s.id == "demo"
    assert s.guidance.applies_when == "For demo-shaped problems"
    assert s.guidance.common_pitfalls == ["forgetting the edge case"]


def test_load_minimal_skill(tmp_path: Path):
    (tmp_path / "s.yaml").write_text(
        "id: minimal\nname: minimal\nversion: 0.1.0\n"
    )
    s = SkillLoader().load_from_file(tmp_path / "s.yaml")
    assert s.guidance.applies_when == ""
    assert s.guidance.common_pitfalls == []
