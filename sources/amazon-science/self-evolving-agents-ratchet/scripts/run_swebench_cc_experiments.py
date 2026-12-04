# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""SWE-bench Claude Code experiments: full system + A1 no-injection ablation.

Runs two conditions × 3 seeds (6 runs total) on the SWE-bench hard-150
subset (90 train / 60 eval).  Seeds within each condition run in parallel;
conditions run sequentially to avoid overloading the machine.

Results go to results/swebench_cc/<run_id>/.

Usage:
    python scripts/run_swebench_cc_experiments.py
    python scripts/run_swebench_cc_experiments.py --only FULL --seeds 42
    python scripts/run_swebench_cc_experiments.py --dry-run
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = REPO_ROOT / "results" / "swebench_cc"
DEFAULT_SUBSET = (
    REPO_ROOT / "results" / "subsets" / "swebench_hard150_t90_e60_seed42.json"
)
DEFAULT_SEEDS = (42, 7, 13)
DEFAULT_ROUNDS = 100
DEFAULT_PARALLEL = 8
DEFAULT_TIMEOUT = 600


@dataclass
class Condition:
    key: str
    tag_slug: str
    description: str
    extra_flags: list[str] = field(default_factory=list)


CONDITIONS: list[Condition] = [
    Condition(
        key="FULL",
        tag_slug="full_s",
        description="Full system (critic + synthesizer + skill injection)",
        extra_flags=["--condition", "full"],
    ),
    Condition(
        key="A1",
        tag_slug="a1_no_injection_s",
        description="NO-INJECTION: Claude Code without skill guidance",
        extra_flags=["--condition", "a1_no_injection"],
    ),
]


class _TeeLog:
    def __init__(self, path: Path | None):
        self._fh = None
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            self._fh = open(path, "a", encoding="utf-8")

    def write(self, msg: str) -> None:
        print(msg, flush=True)
        if self._fh is not None:
            self._fh.write(msg + "\n")
            self._fh.flush()

    def close(self) -> None:
        if self._fh is not None:
            self._fh.close()


def _run_exists(tag: str) -> Path | None:
    if not RESULTS_DIR.exists():
        return None
    for d in sorted(RESULTS_DIR.iterdir()):
        if not d.is_dir() or not d.name.endswith(f"_{tag}"):
            continue
        loop = d / "loop.json"
        cfg = d / "config.json"
        if not loop.exists():
            continue
        try:
            data = json.loads(loop.read_text())
        except Exception:
            continue
        if data.get("early_stopped"):
            return d
        rounds_expected = None
        if cfg.exists():
            try:
                rounds_expected = json.loads(cfg.read_text()).get("rounds")
            except Exception:
                pass
        rounds_completed = len(data.get("rounds") or [])
        if rounds_expected is None or rounds_completed >= rounds_expected:
            return d
    return None


def _find_partial_run(tag: str) -> Path | None:
    """Return the run_dir for a partial (incomplete) run matching ``tag``."""
    if not RESULTS_DIR.exists():
        return None
    for d in sorted(RESULTS_DIR.iterdir()):
        if not d.is_dir() or not d.name.endswith(f"_{tag}"):
            continue
        loop = d / "loop.json"
        cfg = d / "config.json"
        if not loop.exists():
            continue
        try:
            data = json.loads(loop.read_text())
        except Exception:
            continue
        if data.get("early_stopped"):
            continue
        rounds_expected = None
        if cfg.exists():
            try:
                rounds_expected = json.loads(cfg.read_text()).get("rounds")
            except Exception:
                pass
        rounds_completed = len(data.get("rounds") or [])
        if rounds_expected and 0 < rounds_completed < rounds_expected:
            return d
    return None


def _loop_metrics(run_dir: Path | None) -> dict:
    if run_dir is None:
        return {}
    loop_path = run_dir / "loop.json"
    if not loop_path.exists():
        return {}
    try:
        data = json.loads(loop_path.read_text())
    except Exception:
        return {}
    rounds = data.get("rounds") or []
    if not rounds:
        return {"rounds_completed": 0}
    evals = [r["eval_pass_at_1"] for r in rounds]
    window = min(10, len(evals) // 2 or 1)
    early = sum(evals[:window]) / window
    late = sum(evals[-window:]) / window
    return {
        "rounds_completed": len(rounds),
        "baseline_eval_pass_at_1": evals[0],
        "final_eval_pass_at_1": evals[-1],
        "peak_eval_pass_at_1": max(evals),
        "peak_round_idx": evals.index(max(evals)),
        "rolling_mean_gain": late - early,
    }


@dataclass
class _InFlight:
    condition: Condition
    seed: int
    tag: str
    cmd: list[str]
    proc: subprocess.Popen
    pid: int
    started_at: str
    t0: float
    stdout_path: Path
    stdout_fh: object


def _build_cmd(
    condition: Condition,
    seed: int,
    subset: Path,
    rounds: int,
    parallel: int,
    timeout: int,
    bank_cap: int,
) -> tuple[str, list[str]]:
    tag = f"{condition.tag_slug}{seed}"
    cmd = [
        sys.executable,
        str(REPO_ROOT / "scripts" / "run_swebench_claude_code.py"),
        "--rounds", str(rounds),
        "--seed", str(seed),
        "--timeout", str(timeout),
        "--parallel", str(parallel),
        "--subset", str(subset),
        "--skill-bank-max", str(bank_cap),
        "--tag", tag,
        *condition.extra_flags,
    ]
    return tag, cmd


def _spawn(
    condition: Condition, seed: int, tag: str, cmd: list[str], log: _TeeLog
) -> _InFlight:
    started_at = datetime.now(timezone.utc).isoformat()
    stdout_path = RESULTS_DIR / f"_orchestrator_stdout_{tag}.log"
    stdout_path.parent.mkdir(parents=True, exist_ok=True)
    stdout_fh = open(stdout_path, "w", encoding="utf-8")
    proc = subprocess.Popen(
        cmd, cwd=REPO_ROOT, stdout=stdout_fh, stderr=subprocess.STDOUT,
    )
    log.write(
        f"  [spawn] {tag} pid={proc.pid} stdout={stdout_path.name} "
        f"started={started_at}"
    )
    return _InFlight(
        condition=condition,
        seed=seed,
        tag=tag,
        cmd=cmd,
        proc=proc,
        pid=proc.pid,
        started_at=started_at,
        t0=time.monotonic(),
        stdout_path=stdout_path,
        stdout_fh=stdout_fh,
    )


def _finalize(inflight: _InFlight, returncode: int, log: _TeeLog) -> dict:
    inflight.stdout_fh.close()
    dt = time.monotonic() - inflight.t0
    ended_at = datetime.now(timezone.utc).isoformat()
    run_dir = _run_exists(inflight.tag)
    status = "ok" if returncode == 0 and run_dir is not None else "failed"
    metrics = _loop_metrics(run_dir)
    metric_str = ""
    if metrics:
        metric_str = (
            f" baseline={metrics.get('baseline_eval_pass_at_1', 0):.3f}"
            f" final={metrics.get('final_eval_pass_at_1', 0):.3f}"
            f" peak={metrics.get('peak_eval_pass_at_1', 0):.3f}"
            f" gain={metrics.get('rolling_mean_gain', 0):+.3f}"
        )
    log.write(
        f"  [{status}] {inflight.tag} in {dt / 3600:.1f} h, "
        f"exit={returncode}, "
        f"run_dir={run_dir.name if run_dir else '<missing>'}{metric_str}"
    )
    return {
        "condition": inflight.condition.key,
        "description": inflight.condition.description,
        "seed": inflight.seed,
        "tag": inflight.tag,
        "status": status,
        "pid": inflight.pid,
        "command": inflight.cmd,
        "orchestrator_stdout_log": str(inflight.stdout_path),
        "started_at": inflight.started_at,
        "ended_at": ended_at,
        "wall_time_h": dt / 3600,
        "exit_code": returncode,
        "run_dir": str(run_dir) if run_dir else None,
        "metrics": metrics,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="run_swebench_cc_experiments",
        description="SWE-bench Claude Code experiment sweep",
    )
    parser.add_argument(
        "--subset", type=Path, default=DEFAULT_SUBSET,
        help="path to SWE-bench hard-subset JSON",
    )
    parser.add_argument("--rounds", type=int, default=DEFAULT_ROUNDS)
    parser.add_argument("--parallel", type=int, default=DEFAULT_PARALLEL)
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    parser.add_argument("--skill-bank-max", type=int, default=50)
    parser.add_argument(
        "--seeds", type=int, nargs="+", default=list(DEFAULT_SEEDS),
    )
    parser.add_argument(
        "--only", nargs="+", default=None, metavar="KEY",
        help="restrict to these condition keys (FULL, A1)",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    if not args.subset.exists():
        raise SystemExit(f"--subset file not found: {args.subset}")

    selected = CONDITIONS
    if args.only:
        only = {k.upper() for k in args.only}
        selected = [c for c in CONDITIONS if c.key in only]
        missing = only - {c.key for c in selected}
        if missing:
            raise SystemExit(f"unknown condition keys: {sorted(missing)}")

    started = datetime.now(timezone.utc).isoformat()
    orchestrator_pid = os.getpid()
    log_path = None if args.dry_run else RESULTS_DIR / "cc_orchestrator.log"
    log = _TeeLog(log_path)
    log.write(f"SWE-bench Claude Code experiments starting at {started}")
    log.write(f"  orchestrator pid: {orchestrator_pid}")
    log.write(f"  solver: Claude Code CLI (parallel={args.parallel})")
    log.write(f"  conditions: {[c.key for c in selected]}  seeds: {args.seeds}")
    log.write(f"  subset: {args.subset}")
    log.write(f"  rounds: {args.rounds}  timeout: {args.timeout}s  bank_cap: {args.skill_bank_max}")
    log.write(
        f"  total runs: {len(selected) * len(args.seeds)} "
        f"({len(selected)} conditions × {len(args.seeds)} seeds)"
    )
    if log_path is not None:
        log.write(f"  orchestrator log: {log_path}")
        log.write(f"  summary json: {RESULTS_DIR / 'cc_summary.json'}")

    summary: list[dict] = []

    def _flush_summary() -> None:
        if args.dry_run:
            return
        out_path = RESULTS_DIR / "cc_summary.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps({
            "started_at": started,
            "orchestrator_pid": orchestrator_pid,
            "orchestrator_log": str(log_path) if log_path else None,
            "solver": "claude-code-cli",
            "subset": str(args.subset),
            "rounds": args.rounds,
            "parallel": args.parallel,
            "timeout": args.timeout,
            "bank_cap": args.skill_bank_max,
            "seeds": args.seeds,
            "runs": summary,
        }, indent=2))

    t_all_0 = time.monotonic()
    try:
        for condition in selected:
            log.write(
                f"\n=== {condition.key} — {condition.description} "
                f"(seeds {args.seeds} in parallel) ==="
            )
            inflights: list[_InFlight] = []
            for seed in args.seeds:
                tag, cmd = _build_cmd(
                    condition, seed, args.subset,
                    args.rounds, args.parallel, args.timeout,
                    args.skill_bank_max,
                )
                existing = _run_exists(tag)
                if existing is not None:
                    log.write(f"  [skip] {tag} already completed at {existing.name}")
                    summary.append({
                        "condition": condition.key,
                        "seed": seed, "tag": tag,
                        "status": "skipped_existing",
                        "metrics": _loop_metrics(existing),
                    })
                    continue
                partial = _find_partial_run(tag)
                if partial is not None:
                    cmd.extend(["--out", str(partial)])
                    log.write(f"  [resume] {tag} from {partial.name}")
                log.write(f"  [plan] {tag}  cmd: {' '.join(cmd)}")
                if args.dry_run:
                    summary.append({
                        "condition": condition.key,
                        "seed": seed, "tag": tag,
                        "status": "dry_run", "command": cmd,
                    })
                    continue
                inflights.append(_spawn(condition, seed, tag, cmd, log))

            for inflight in inflights:
                returncode = inflight.proc.wait()
                summary.append(_finalize(inflight, returncode, log))
            _flush_summary()

        elapsed = time.monotonic() - t_all_0
        log.write(
            f"\nSWE-bench CC sweep finished in {elapsed / 3600:.1f} h "
            f"({len(summary)} runs)"
        )
        failed = [r for r in summary if r.get("status") == "failed"]
        if failed:
            log.write(f"  {len(failed)} runs failed:")
            for r in failed:
                log.write(f"    - {r['tag']} (exit {r.get('exit_code')})")
            return 1
        return 0
    finally:
        log.close()


if __name__ == "__main__":
    sys.exit(main())
