#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""MBPP+ direct-LLM baseline over the full dataset.

For every MBPP+ task (378 by default), calls the LLM 5 times with NO
skills injected, grades each call with the real subprocess grader,
and records one JSONL row per ``(task_id, run_id)`` pair.

The output is the ground-truth "LLM alone" baseline for Ratchet:
the pass@1 floor any skill bank has to beat. Running the same task
5 times captures LLM variance so you can compute pass@5 / pass@1
estimates with confidence intervals.

Resumable: if ``--out`` already exists, finished ``(task_id, run_id)``
pairs are skipped so interrupting mid-run is safe.

Output format (one JSON object per line at ``--out``):
    {
      "task_id": "749",
      "run_id": 0,
      "dataset": "evalplus/mbppplus",
      "passed": true,
      "code": "<emitted python>",
      "code_chars": 72,
      "error": null,
      "n_tests": 1,
      "model_id": "global.anthropic.claude-opus-4-7",
      "used_fallback": false,
      "solver_attempts": 1,
      "wall_time_s": 4.8,
      "timestamp": "2026-04-30T08:30:00Z"
    }

Run:
    python scripts/baseline_mbpp.py                        # full dataset × 5 runs
    python scripts/baseline_mbpp.py --limit 50 --runs 3    # quick
    python scripts/baseline_mbpp.py --concurrency 16       # faster
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from threading import Lock


def _load_env() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from skillevo.core.env import load_dotenv

    load_dotenv()


def _read_done(out_path: Path) -> set[tuple[str, int]]:
    """Return set of (task_id, run_id) tuples already recorded."""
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
        tid = row.get("task_id")
        rid = row.get("run_id")
        if tid is not None and rid is not None:
            done.add((str(tid), int(rid)))
    return done


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="baseline_mbpp")
    p.add_argument(
        "--out",
        type=Path,
        default=Path("results/baselines/mbpp.jsonl"),
        help="JSONL output path. Default results/baselines/mbpp.jsonl.",
    )
    p.add_argument(
        "--runs",
        type=int,
        default=5,
        help="LLM calls per task (default 5 — captures LLM variance).",
    )
    p.add_argument(
        "--limit",
        type=int,
        default=None,
        help="max tasks to baseline; default is the whole 378-task suite.",
    )
    p.add_argument("--seed", type=int, default=42)
    p.add_argument(
        "--timeout",
        type=int,
        default=10,
        help="per-task grader wall-clock seconds (default 10).",
    )
    p.add_argument(
        "--concurrency",
        type=int,
        default=16,
        help=(
            "total threads across tasks × runs. MBPP+ is IO-bound on "
            "Bedrock so higher is fine up to Bedrock rate limits."
        ),
    )
    p.add_argument(
        "--dataset",
        default="evalplus/mbppplus",
        help="HuggingFace dataset id (default evalplus/mbppplus).",
    )
    args = p.parse_args(argv)

    _load_env()

    # Imports live after _load_env so HF_TOKEN is populated before
    # `datasets` is first imported.
    from skillevo.engine.solver import TaskSolver
    from skillevo.evaluator.datasets.mbpp import (
        evaluate_code,
        load_mbpp_dataset,
        select_tasks,
    )
    from skillevo.llm.client import get_llm_client

    args.out.parent.mkdir(parents=True, exist_ok=True)

    print(f"loading {args.dataset} from HuggingFace...")
    all_tasks = load_mbpp_dataset(args.dataset)
    tasks = (
        select_tasks(all_tasks, n=args.limit, seed=args.seed)
        if args.limit
        else list(all_tasks)
    )
    print(
        f"  {len(tasks)} tasks × {args.runs} runs = "
        f"{len(tasks) * args.runs} LLM calls planned"
    )

    done = _read_done(args.out)
    if done:
        print(f"  resuming: {len(done)} (task_id, run_id) pairs already complete")

    # Build the work list of (task, run_id) pairs skipping what's done.
    work: list[tuple] = []
    for task in tasks:
        for run_id in range(args.runs):
            if (str(task.task_id), run_id) in done:
                continue
            work.append((task, run_id))
    if not work:
        print("nothing to do — every pair is already in the output file.")
        return 0
    print(f"  {len(work)} pairs remaining, concurrency={args.concurrency}")

    # Single shared solver — Bedrock client is thread-safe (boto3).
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
                # Direct-LLM baseline: no skill, no engine, no router.
                exec_result = solver.run(agent_task, skill=None)
                out = exec_result.output or {}
                code = out.get("code") or ""
                model_id = out.get("model_id")
                used_fallback = bool(out.get("used_fallback", False))
                solver_err = exec_result.error
            except Exception as exc:  # noqa: BLE001 — solver boundary
                code = ""
                model_id = None
                used_fallback = False
                solver_err = f"solver raised: {exc}"

            if code.strip():
                eval_result = evaluate_code(
                    task, code, timeout=args.timeout
                )
                passed_ = bool(eval_result.get("passed"))
                err = eval_result.get("error")
                n_tests = eval_result.get("n_tests", 0)
            else:
                passed_ = False
                err = solver_err or "empty candidate code"
                n_tests = 0

            row = {
                "task_id": str(task.task_id),
                "run_id": run_id,
                "dataset": args.dataset,
                "passed": passed_,
                "code": code,
                "code_chars": len(code),
                "error": err,
                "n_tests": n_tests,
                "model_id": model_id,
                "used_fallback": used_fallback,
                "wall_time_s": round(time.perf_counter() - t0, 3),
                "timestamp": dt.datetime.now(dt.timezone.utc)
                .replace(microsecond=0)
                .isoformat()
                .replace("+00:00", "Z"),
            }
            return row

        with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
            futures = [pool.submit(_do_one, task, rid) for (task, rid) in work]
            for fut in as_completed(futures):
                try:
                    row = fut.result()
                except Exception as exc:  # noqa: BLE001 — belt-and-braces
                    # Shouldn't reach here since _do_one catches, but if
                    # it does we still want to see it without killing
                    # the batch.
                    print(f"  [!] future crashed: {exc}", file=sys.stderr)
                    continue
                with write_lock:
                    out_f.write(json.dumps(row) + "\n")
                    out_f.flush()
                    completed += 1
                    if row["passed"]:
                        passed += 1
                    if completed % 25 == 0 or completed == len(work):
                        elapsed = time.perf_counter() - started
                        rate = completed / max(1e-6, elapsed)
                        eta = (len(work) - completed) / max(1e-6, rate)
                        print(
                            f"  [{completed}/{len(work)}] "
                            f"passed={passed} ({passed / completed:.2%})  "
                            f"rate={rate:.1f}/s  eta={eta:.0f}s",
                            flush=True,
                        )
    finally:
        out_f.close()

    print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
