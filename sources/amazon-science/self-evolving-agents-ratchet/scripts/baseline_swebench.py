#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""SWE-Bench Verified direct-LLM baseline over the full dataset.

For every SWE-Bench Verified instance (500 by default), calls the LLM
5 times with NO skills injected, grades each call with the official
Docker harness (``swebench.harness.run_evaluation``), and records one
JSONL row per ``(instance_id, run_id)`` pair.

This is the ground-truth "LLM alone" baseline for the swebench
suite — the pass@1 floor any skill bank has to beat. 5 runs per
instance captures LLM variance; pass@5 is also recoverable.

Resumable: if ``--out`` already exists, finished ``(instance_id,
run_id)`` pairs are skipped.

Concurrency notes: Docker is the bottleneck, not Bedrock. Each eval
launches a container per instance. ``--concurrency`` caps parallel
harness invocations; start with 2-4 on a laptop, higher on a box
with plenty of CPU + disk. The LLM calls also run at this
concurrency since we pay Docker per eval regardless.

Output format (one JSON per line at ``--out``):
    {
      "instance_id": "django__django-15741",
      "run_id": 0,
      "dataset": "princeton-nlp/SWE-bench_Verified",
      "repo": "django/django",
      "base_commit": "8c0886b068ba4e224dd78104c95ad6c554b43ee9",
      "passed": true,
      "patch": "<unified diff>",
      "patch_bytes": 646,
      "error": null,
      "report": {...},                    # Docker harness summary
      "model_id": "global.anthropic.claude-opus-4-7",
      "used_fallback": false,
      "wall_time_s": 87.3,
      "timestamp": "2026-04-30T08:30:00Z"
    }

Run:
    python scripts/baseline_swebench.py                          # full suite × 5
    python scripts/baseline_swebench.py --limit 20 --runs 3      # quick
    python scripts/baseline_swebench.py --work-dir ~/.cache/swe  # cache clones
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from threading import Lock


def _load_env() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from skillevo.core.env import load_dotenv

    load_dotenv()


def _preflight() -> list[str]:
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
        problems.append(
            "swebench harness not installed; pip install 'skillevo[swebench]'"
        )
    try:
        import datasets  # noqa: F401
    except ImportError:
        problems.append("datasets not installed; pip install 'skillevo[swebench]'")
    return problems


def _read_done(out_path: Path) -> set[tuple[str, int]]:
    if not out_path.exists():
        return set()
    done: set[tuple[str, int]] = set()
    for line in out_path.read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        iid = row.get("instance_id")
        rid = row.get("run_id")
        if iid is not None and rid is not None:
            done.add((str(iid), int(rid)))
    return done


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="baseline_swebench")
    p.add_argument(
        "--out",
        type=Path,
        default=Path("results/baselines/swebench.jsonl"),
        help="JSONL output path. Default results/baselines/swebench.jsonl.",
    )
    p.add_argument(
        "--runs",
        type=int,
        default=5,
        help="LLM calls per instance (default 5).",
    )
    p.add_argument(
        "--limit",
        type=int,
        default=None,
        help="max instances; default is all 500.",
    )
    p.add_argument("--seed", type=int, default=42)
    p.add_argument(
        "--timeout",
        type=int,
        default=600,
        help="per-instance Docker harness wall-clock seconds (default 600).",
    )
    p.add_argument(
        "--concurrency",
        type=int,
        default=8,
        help=(
            "parallel eval workers. Docker is the bottleneck — each "
            "worker runs one harness container at a time. 8 is a safe "
            "default on a workstation; raise it on a machine with "
            "spare CPU + disk, lower on a small VM."
        ),
    )
    p.add_argument(
        "--work-dir",
        type=Path,
        default=None,
        help=(
            "repo checkout root (cached across instances). Default "
            "creates a tmp dir per run; pass a stable path to skip "
            "re-cloning between baseline re-runs."
        ),
    )
    p.add_argument(
        "--dataset",
        default="princeton-nlp/SWE-bench_Verified",
    )
    args = p.parse_args(argv)

    _load_env()
    missing = _preflight()
    if missing:
        print("[FAIL] preflight checks failed:")
        for m in missing:
            print(f"  - {m}")
        return 2

    # Imports live after preflight.
    from skillevo.engine.solver import TaskSolver
    from skillevo.evaluator.datasets.swebench import (
        checkout_repo,
        evaluate_patch_docker,
        get_agent_patch,
        load_swebench_dataset,
        select_tasks,
    )
    from skillevo.llm.client import get_llm_client

    args.out.parent.mkdir(parents=True, exist_ok=True)

    if args.work_dir is None:
        # We keep the working dir across the run regardless; the user
        # just chose not to name it. Persist it under results/ so
        # subsequent runs can re-use clones when they name the dir.
        args.work_dir = Path("results/baselines/swebench_workdir")
    args.work_dir.mkdir(parents=True, exist_ok=True)

    print(f"loading {args.dataset} from HuggingFace...")
    all_tasks = load_swebench_dataset(args.dataset)
    tasks = (
        select_tasks(all_tasks, n=args.limit, seed=args.seed)
        if args.limit
        else list(all_tasks)
    )
    print(
        f"  {len(tasks)} instances × {args.runs} runs = "
        f"{len(tasks) * args.runs} Docker evals planned"
    )

    done = _read_done(args.out)
    if done:
        print(f"  resuming: {len(done)} (instance_id, run_id) pairs already complete")

    work: list[tuple] = []
    for task in tasks:
        for run_id in range(args.runs):
            if (task.instance_id, run_id) in done:
                continue
            work.append((task, run_id))
    if not work:
        print("nothing to do — every pair is already in the output file.")
        return 0
    print(f"  {len(work)} pairs remaining, concurrency={args.concurrency}")

    # Per-task checkout lock: 5 runs of the same instance must NOT
    # race on the same repo directory. Lock at repo granularity so
    # different repos still go in parallel.
    repo_locks: dict[str, Lock] = {}
    repo_locks_guard = Lock()

    def _repo_lock(repo: str) -> Lock:
        with repo_locks_guard:
            lock = repo_locks.get(repo)
            if lock is None:
                lock = Lock()
                repo_locks[repo] = lock
            return lock

    llm = get_llm_client()
    solver = TaskSolver(llm=llm)
    write_lock = Lock()
    out_f = open(args.out, "a", encoding="utf-8")
    try:
        started = time.perf_counter()
        completed = 0
        passed = 0

        def _do_one(task, run_id: int) -> dict:
            t0 = time.perf_counter()
            agent_task = task.to_agent_task()
            try:
                exec_result = solver.run(agent_task, skill=None)
                out = exec_result.output or {}
                patch = out.get("patch") or ""
                model_id = out.get("model_id")
                used_fallback = bool(out.get("used_fallback", False))
                solver_err = exec_result.error
            except Exception as exc:  # noqa: BLE001 — solver boundary
                patch = ""
                model_id = None
                used_fallback = False
                solver_err = f"solver raised: {exc}"

            # If the solver emitted an empty patch, skip Docker entirely.
            if not patch.strip():
                return {
                    "instance_id": task.instance_id,
                    "run_id": run_id,
                    "dataset": args.dataset,
                    "repo": task.repo,
                    "base_commit": task.base_commit,
                    "passed": False,
                    "patch": "",
                    "patch_bytes": 0,
                    "error": solver_err or "empty patch",
                    "report": None,
                    "model_id": model_id,
                    "used_fallback": used_fallback,
                    "wall_time_s": round(time.perf_counter() - t0, 3),
                    "timestamp": _ts(),
                }

            # SWE-Bench eval doesn't actually need the repo checked
            # out — the harness resolves the base_commit inside Docker
            # from the instance metadata. We still checkout per repo
            # the first time so ``get_agent_patch`` has a working
            # tree if a future solver path leaves the diff on disk.
            try:
                with _repo_lock(task.repo):
                    checkout_repo(task, args.work_dir)
            except subprocess.CalledProcessError as exc:
                return {
                    "instance_id": task.instance_id,
                    "run_id": run_id,
                    "dataset": args.dataset,
                    "repo": task.repo,
                    "base_commit": task.base_commit,
                    "passed": False,
                    "patch": patch,
                    "patch_bytes": len(patch),
                    "error": f"checkout failed: {exc}",
                    "report": None,
                    "model_id": model_id,
                    "used_fallback": used_fallback,
                    "wall_time_s": round(time.perf_counter() - t0, 3),
                    "timestamp": _ts(),
                }

            # Run the official Docker harness. run_id makes the
            # harness's per-instance workspace unique so parallel
            # evals of the same instance don't collide.
            run_label = f"baseline_{task.instance_id}_r{run_id}".replace("/", "_")
            eval_result = evaluate_patch_docker(
                task.instance_id,
                patch,
                run_id=run_label,
                timeout=args.timeout,
                dataset_name=args.dataset,
            )

            # Silence the unused-import check on get_agent_patch while
            # keeping the symbol available for callers that read the
            # working tree.
            _ = get_agent_patch

            return {
                "instance_id": task.instance_id,
                "run_id": run_id,
                "dataset": args.dataset,
                "repo": task.repo,
                "base_commit": task.base_commit,
                "passed": bool(eval_result.get("passed")),
                "patch": patch,
                "patch_bytes": len(patch),
                "error": eval_result.get("error"),
                "report": eval_result.get("report"),
                "model_id": model_id,
                "used_fallback": used_fallback,
                "wall_time_s": round(time.perf_counter() - t0, 3),
                "timestamp": _ts(),
            }

        with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
            futures = [pool.submit(_do_one, t, rid) for (t, rid) in work]
            for fut in as_completed(futures):
                try:
                    row = fut.result()
                except Exception as exc:  # noqa: BLE001
                    print(f"  [!] future crashed: {exc}", file=sys.stderr)
                    continue
                with write_lock:
                    out_f.write(json.dumps(row) + "\n")
                    out_f.flush()
                    completed += 1
                    if row["passed"]:
                        passed += 1
                    elapsed = time.perf_counter() - started
                    rate = completed / max(1e-6, elapsed)
                    eta = (len(work) - completed) / max(1e-6, rate)
                    print(
                        f"  [{completed}/{len(work)}] "
                        f"passed={passed} ({passed / completed:.2%})  "
                        f"rate={rate:.2f}/min  eta={eta / 60:.0f}min  "
                        f"last: {row['instance_id']} run={row['run_id']} "
                        f"{'PASS' if row['passed'] else 'FAIL'}",
                        flush=True,
                    )
    finally:
        out_f.close()

    print(f"\nwrote {args.out}")
    return 0


def _ts() -> str:
    return (
        dt.datetime.now(dt.timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


if __name__ == "__main__":
    sys.exit(main())
