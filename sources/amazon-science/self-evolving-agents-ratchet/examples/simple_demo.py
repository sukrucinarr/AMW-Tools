# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""End-to-end demo against AWS Bedrock.

Run:
    export AWS_REGION=us-east-1   # or whatever region you have access to
    python examples/simple_demo.py

Requires:
    pip install -e '.[bedrock]'   # brings in boto3
    valid AWS credentials (via AWS_PROFILE / env vars / IMDS)

This loads the shipped seed skills + meta-skills, runs three toy
tasks through the real Router → Solver → Capsule → Critic path on
Bedrock, then runs the curator and one synth pass.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from skillevo.capsule.query import CapsuleQuery
from skillevo.core.config import Config, set_config
from skillevo.curator.lifecycle import LifecycleCurator
from skillevo.engine.engine import Engine
from skillevo.metaskill.registry import MetaSkillRegistry
from skillevo.skill.registry import SkillRegistry
from skillevo.storage.sqlite_store import SQLiteStorage
from skillevo.synthesizer.metaskill_synth import MetaSynthesizer
from skillevo.synthesizer.skill_synth import Synthesizer


def _bootstrap_scratch_repo() -> Config:
    tmp = Path(tempfile.mkdtemp(prefix="skillevo_demo_"))
    examples_dir = Path(__file__).resolve().parent
    cfg = Config(
        repo_root=tmp,
        skills_dir=examples_dir / "skills",
        meta_skills_dir=examples_dir / "meta_skills",
        db_path=tmp / "skillevo.db",
    )
    set_config(cfg)
    return cfg


def main() -> int:
    cfg = _bootstrap_scratch_repo()
    storage = SQLiteStorage(cfg.db_path)

    # 1. load seeds
    reg = SkillRegistry(storage, cfg)
    meta_reg = MetaSkillRegistry(storage, cfg)
    skills = reg.load_from_disk()
    metas = meta_reg.load_from_disk()
    print(f"loaded {len(skills)} skills, {len(metas)} meta-skills")

    # 2. run the agent on three toy tasks
    engine = Engine(storage, cfg)
    tasks = [
        {
            "id": "t1",
            "description": "fetch user by id with defensive null check",
            "tags": ["mbpp"],
            "triggers": ["mbpp"],
            "inputs": {
                "prompt": "Write a function that fetches a user by id, returning None if the id is missing.",
                "example_assert": "assert fetch_user(None) is None",
            },
        },
        {
            "id": "t2",
            "description": "parse a csv row into fields",
            "tags": ["mbpp"],
            "triggers": ["mbpp"],
            "inputs": {
                "prompt": "Write a function that splits a comma-separated row into trimmed fields.",
                "example_assert": "assert parse_row('a, b, c') == ['a', 'b', 'c']",
            },
        },
        {
            "id": "t3",
            "description": "sum a list of numbers",
            "tags": ["mbpp"],
            "triggers": ["mbpp"],
            "inputs": {
                "prompt": "Write a function that sums a list of numbers.",
                "example_assert": "assert sum_list([1,2,3]) == 6",
            },
        },
    ]
    for t in tasks:
        r = engine.run(t)
        names = [s.skill.id for s in r.selections]
        snippet = (r.final.output or {}).get("code", "") if r.final and isinstance(r.final.output, dict) else ""
        print(
            f"{t['id']}: selected={names} outcome="
            f"{r.final.outcome.value if r.final else 'none'} "
            f"code_chars={len(snippet)}"
        )

    # 3. curator
    curator = LifecycleCurator(storage, reg, cfg)
    for rep in curator.curate_all():
        print(
            f"curate {rep.skill_id}: {rep.decision.value} "
            f"contribution={rep.contribution_score:+.3f} "
            f"tasks_since_added={rep.total_tasks_since_added}"
        )

    # 4. synth (reads recent capsules + the active meta-skill)
    query = CapsuleQuery(storage)
    skill_report = Synthesizer(
        reg, query, meta_registry=meta_reg, min_cluster_size=1, lookback_days=30
    ).run()
    print(
        f"skill-synth created={skill_report.created} "
        f"evicted={skill_report.evicted} skipped={skill_report.skipped}"
    )
    meta_report = MetaSynthesizer(
        meta_reg, reg, min_verdicts=1
    ).run()
    print(
        f"metaskill-synth created={meta_report.created} "
        f"retired={meta_report.retired} "
        f"skipped={meta_report.skipped_reasons}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
