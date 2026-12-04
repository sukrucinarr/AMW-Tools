#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""SWE-Bench Verified end-to-end smoke test (real LLM + real HF + Docker harness).

Proves the SWE-Bench Verified pipeline is correct by running N tasks
through the full stack with NO mocks:
  * Real HuggingFace dataset load (princeton-nlp/SWE-bench_Verified,
    500 tasks).
  * Real ``git clone`` + ``git checkout <base_commit>`` per task.
  * Real Bedrock LLM call per task — no stub LLM anywhere.
  * Real **Docker harness** evaluation: ``python -m
    swebench.harness.run_evaluation`` launches a per-repo container,
    applies the candidate patch, runs the FAIL_TO_PASS +
    PASS_TO_PASS tests, and returns pass/fail. Same ground truth as
    the public SWE-Bench leaderboard.
  * Empty skill bank → direct-LLM baseline. NO_SKILL_SENTINEL flows
    through Router → Solver → Capsule unchanged.

Requirements:
  * ``pip install 'skillevo[swebench]'``  (adds datasets + swebench harness)
  * Docker daemon running locally (``docker ps`` must succeed)
  * Network access to HuggingFace + GitHub (first-time checkouts + image pulls)
  * HF_TOKEN in ``.env`` to silence the HuggingFace anon-request warning
  * AWS credentials with Bedrock Converse access

Beyond printing pass@1, this asserts pipeline invariants that make a
training-loop run trustworthy:
  * capsule count == task count
  * every capsule has skill_id = NO_SKILL_SENTINEL (empty bank)
  * capsule outcome matches the Docker harness verdict
  * capsule metadata carries the full harness report + repo + base_commit

Run:
    python scripts/smoke_swebench.py --n 2           # 2-task smoke
    python scripts/smoke_swebench.py --n 5 --timeout 600
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def _load_env() -> None:
    """Populate HF_TOKEN from .env before any HuggingFace import."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from skillevo.core.env import load_dotenv

    load_dotenv()


def _preflight() -> list[str]:
    """Return the list of unmet prerequisites (empty list = ready)."""
    problems: list[str] = []
    if shutil.which("docker") is None:
        problems.append("docker CLI not found on PATH")
    else:
        try:
            subprocess.run(
                ["docker", "info"],
                capture_output=True,
                check=True,
                timeout=10,
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            problems.append("`docker info` failed — daemon not running?")
    try:
        import swebench  # noqa: F401
    except ImportError:
        problems.append("swebench harness not installed; pip install 'skillevo[swebench]'")
    try:
        import datasets  # noqa: F401
    except ImportError:
        problems.append("datasets not installed; pip install 'skillevo[swebench]'")
    return problems


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="smoke_swebench")
    p.add_argument(
        "--n",
        type=int,
        default=2,
        help=(
            "task count; default 2. Each task pulls a Docker image + runs "
            "a container, so wall time is dominated by eval not LLM. "
            "Keep small for smoke; grow for stable pass@1."
        ),
    )
    p.add_argument("--seed", type=int, default=42)
    p.add_argument(
        "--timeout",
        type=int,
        default=600,
        help="per-instance Docker harness wall-clock seconds (default 600)",
    )
    p.add_argument(
        "--work-dir",
        type=Path,
        default=None,
        help=(
            "repo checkout root. Default is a temp dir auto-deleted at "
            "the end; pass a path to keep clones + speed up reruns."
        ),
    )
    p.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help=(
            "keep run artifacts (history.db) here. Default is a temp dir "
            "auto-deleted at the end."
        ),
    )
    args = p.parse_args(argv)

    _load_env()

    missing = _preflight()
    if missing:
        print("[FAIL] preflight checks failed:")
        for m in missing:
            print(f"  - {m}")
        return 2

    # Imports live here (after _load_env + _preflight) so HF_TOKEN is
    # set before `datasets` is first imported.
    from skillevo.capsule.store import CapsuleStore
    from skillevo.core.config import Config, set_config
    from skillevo.core.constants import NO_SKILL_SENTINEL
    from skillevo.core.types import Outcome
    from skillevo.engine.engine import Engine
    from skillevo.evaluator.datasets.swebench import (
        SWEBenchRunner,
        load_swebench_dataset,
        select_tasks,
    )
    from skillevo.storage.sqlite_store import SQLiteStorage

    def _run(tmp: Path, work_dir: Path) -> int:
        cfg = Config(
            repo_root=tmp,
            skills_dir=tmp / "skills",
            meta_skills_dir=tmp / "meta-skills",
            db_path=tmp / "history.db",
            results_dir=tmp / "results",
        )
        set_config(cfg)
        storage = SQLiteStorage(cfg.db_path)
        engine = Engine(storage, cfg)

        print("loading SWE-Bench Verified dataset from HuggingFace...")
        t0 = time.perf_counter()
        all_tasks = load_swebench_dataset()
        print(
            f"  loaded {len(all_tasks)} tasks in "
            f"{time.perf_counter() - t0:.1f}s"
        )

        tasks = select_tasks(all_tasks, n=args.n, seed=args.seed)
        print(f"selected {len(tasks)} tasks (seed={args.seed}, round-robin by repo)")
        for t in tasks:
            print(f"  {t.instance_id}  repo={t.repo}  base={t.base_commit[:10]}")

        caps = CapsuleStore(
            storage,
            default_metadata={"run_id": "smoke_swebench", "round_idx": 0},
        )
        runner = SWEBenchRunner(
            engine,
            caps,
            work_dir=work_dir,
            eval_timeout_s=args.timeout,
        )
        result = runner.run(tasks)

        print(
            f"\n=== SWE-Bench Verified smoke: {result.resolved}/{result.total} "
            f"pass@1={result.pass_at_1:.3f}  wall={result.wall_time_s:.1f}s ===\n"
        )
        for r in result.per_task:
            status = "PASS" if r["passed"] else "FAIL"
            err = (r.get("error") or "").replace("\n", " | ")[:120]
            bytes_ = r.get("patch_bytes", "?")
            print(
                f"  [{status}] {r['instance_id']:<30} patch={bytes_}B  err={err}"
            )

        # ------------------------------------------------- invariant checks
        print("\n--- invariants ---")
        failures: list[str] = []

        capsules = storage.query_capsules(limit=max(100, args.n * 2))
        if len(capsules) != result.total:
            failures.append(
                f"capsule count {len(capsules)} != tasks {result.total}"
            )
        else:
            print(f"[OK] capsule count == task count ({len(capsules)})")

        non_sentinel = [c for c in capsules if c.skill_id != NO_SKILL_SENTINEL]
        if non_sentinel:
            failures.append(
                f"{len(non_sentinel)} capsules have non-sentinel skill_id "
                "(expected empty bank → all NO_SKILL_SENTINEL)"
            )
        else:
            print("[OK] every capsule has skill_id = NO_SKILL_SENTINEL")

        cap_success = sum(1 for c in capsules if c.outcome == Outcome.SUCCESS)
        if cap_success != result.resolved:
            failures.append(
                f"capsule SUCCESS={cap_success} != result.resolved={result.resolved}"
            )
        else:
            print(f"[OK] capsule outcomes match harness ({cap_success} SUCCESS)")

        # Forensic payload: every capsule should carry repo + base_commit
        # so you can reproduce offline, and the eval dict for audit.
        for c in capsules:
            md = c.metadata or {}
            if "repo" not in md or "base_commit" not in md:
                failures.append(
                    f"capsule {c.id[:8]} missing repo / base_commit in metadata"
                )
                break
            if "eval" not in md:
                failures.append(f"capsule {c.id[:8]} missing eval payload")
                break
        else:
            print("[OK] every capsule has repo + base_commit + eval payload")

        if failures:
            print("\n[FAIL] invariants broken:")
            for f in failures:
                print(f"  - {f}")
            return 1
        print("\n[OK] all invariants passed — SWE-Bench pipeline is correct.")
        if args.out_dir is not None:
            print(f"artifacts kept at: {args.out_dir}")
        if args.work_dir is not None:
            print(f"repo checkouts kept at: {args.work_dir}")
        return 0

    # The runner needs a work_dir for repo checkouts, and our Config
    # needs a tmp for the DB + scope root. Use the provided paths or
    # spin up temp dirs per-run.
    out_cm: tempfile.TemporaryDirectory | None = None
    work_cm: tempfile.TemporaryDirectory | None = None
    try:
        out_dir = args.out_dir
        if out_dir is None:
            out_cm = tempfile.TemporaryDirectory(prefix="skillevo_swe_out_")
            out_dir = Path(out_cm.name)
        else:
            out_dir.mkdir(parents=True, exist_ok=True)

        work_dir = args.work_dir
        if work_dir is None:
            work_cm = tempfile.TemporaryDirectory(prefix="skillevo_swe_work_")
            work_dir = Path(work_cm.name)
        else:
            work_dir.mkdir(parents=True, exist_ok=True)

        return _run(out_dir, work_dir)
    finally:
        if out_cm is not None:
            out_cm.cleanup()
        if work_cm is not None:
            work_cm.cleanup()


if __name__ == "__main__":
    sys.exit(main())
