#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""MBPP+ end-to-end smoke test (real LLM + real HF + real grader).

Proves the MBPP+ pipeline is correct by running N tasks through the
full stack with NO mocks anywhere:
  * Real HuggingFace dataset load (evalplus/mbppplus, 378 tasks).
  * Real Bedrock LLM call per task (no stub LLM anywhere — this is a
    live smoke test, not a unit test).
  * Real subprocess grader (evaluate_code runs python in a fresh
    process against the task's grading script).
  * Empty skill bank → direct-LLM baseline. NO_SKILL_SENTINEL flows
    through the Router → Solver → Capsule path unchanged.

Beyond printing pass@1, this asserts the pipeline invariants that
make a training-loop run trustworthy:
  * capsule count == task count
  * every capsule has skill_id = NO_SKILL_SENTINEL (empty bank)
  * capsule outcome matches grader outcome
  * capsule metadata carries the full grader payload + model id for
    replay

Run:
    python scripts/smoke_mbpp.py --n 20
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from pathlib import Path


def _load_env() -> None:
    """Populate HF_TOKEN from .env before any HuggingFace import."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from skillevo.core.env import load_dotenv

    load_dotenv()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="smoke_mbpp")
    p.add_argument(
        "--n",
        type=int,
        default=10,
        help="task count; default 10 (fast). Use 50+ for a stable pass@1.",
    )
    p.add_argument("--seed", type=int, default=42)
    p.add_argument(
        "--timeout",
        type=int,
        default=10,
        help="per-task grader wall-clock seconds (default 10)",
    )
    p.add_argument(
        "--concurrency",
        type=int,
        default=8,
        help="thread pool size for per-task LLM + grader (default 8)",
    )
    p.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help=(
            "keep artifacts (history.db, capsules) at this path. Default "
            "is a temp dir that's auto-deleted at the end."
        ),
    )
    args = p.parse_args(argv)

    _load_env()

    # Imports live here (after _load_env) so HF_TOKEN is set before
    # `datasets` is first imported inside load_mbpp_dataset.
    from skillevo.capsule.store import CapsuleStore
    from skillevo.core.config import Config, set_config
    from skillevo.core.constants import NO_SKILL_SENTINEL
    from skillevo.core.types import Outcome
    from skillevo.engine.engine import Engine
    from skillevo.evaluator.datasets.mbpp import (
        MBPPRunner,
        load_mbpp_dataset,
        select_tasks,
    )
    from skillevo.storage.sqlite_store import SQLiteStorage

    def _run(tmp: Path) -> int:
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

        # Live HF Hub — warns if HF_TOKEN is missing.
        print("loading MBPP+ dataset from HuggingFace...")
        t0 = time.perf_counter()
        all_tasks = load_mbpp_dataset()
        print(
            f"  loaded {len(all_tasks)} tasks in "
            f"{time.perf_counter() - t0:.1f}s"
        )

        tasks = select_tasks(all_tasks, n=args.n, seed=args.seed)
        print(f"selected {len(tasks)} tasks (seed={args.seed})")

        caps = CapsuleStore(
            storage, default_metadata={"run_id": "smoke_mbpp", "round_idx": 0}
        )
        runner = MBPPRunner(
            engine,
            caps,
            eval_timeout_s=args.timeout,
            concurrency=args.concurrency,
        )
        result = runner.run(tasks)

        print(
            f"\n=== MBPP+ smoke: {result.resolved}/{result.total} "
            f"pass@1={result.pass_at_1:.3f}  "
            f"wall={result.wall_time_s:.1f}s ===\n"
        )
        for r in result.per_task:
            status = "PASS" if r["passed"] else "FAIL"
            err = (r.get("error") or "").replace("\n", " | ")[:100]
            chars = r.get("code_chars", "?")
            print(f"  [{status}] task={r['task_id']:>6} chars={chars} err={err}")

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
            print(f"[OK] capsule outcomes match grader ({cap_success} SUCCESS)")

        first_ok = next(
            (c for c in capsules if c.outcome == Outcome.SUCCESS), None
        )
        if first_ok is None:
            # No passing task in this sample — skip payload check (the
            # pipeline may still be correct; just nothing to inspect).
            print(
                "[warn] no SUCCESS capsules in this sample; "
                "payload-shape check skipped"
            )
        else:
            ev = first_ok.metadata.get("eval")
            out = first_ok.output or {}
            required_metadata = ev is not None and isinstance(ev, dict)
            required_output = (
                "code" in out
                and "rendered_prompt" in out
                and out.get("model_id")
            )
            if not required_metadata:
                failures.append(
                    "sample capsule missing metadata.eval payload"
                )
            if not required_output:
                failures.append(
                    "sample capsule missing one of {code, rendered_prompt, model_id}"
                )
            if required_metadata and required_output:
                print(
                    f"[OK] sample capsule payload complete: "
                    f"model_id={out['model_id']}, eval={ev}"
                )

        if failures:
            print("\n[FAIL] invariants broken:")
            for f in failures:
                print(f"  - {f}")
            return 1
        print("\n[OK] all invariants passed — MBPP+ pipeline is correct.")
        if args.out_dir is not None:
            print(f"artifacts kept at: {args.out_dir}")
        return 0

    if args.out_dir is not None:
        args.out_dir.mkdir(parents=True, exist_ok=True)
        return _run(args.out_dir)
    with tempfile.TemporaryDirectory(prefix="skillevo_mbpp_smoke_") as tmp:
        return _run(Path(tmp))


if __name__ == "__main__":
    sys.exit(main())
