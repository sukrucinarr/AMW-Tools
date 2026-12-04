# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Sequential A1–A8 ablation runner for MBPP+.

Each ablation zeroes-out ONE mechanism of the full v6 system so we
can attribute the learning-curve gain to individual components:

    A1  NO-SKILLS         Router always returns no skill. Measures
                          the ceiling without learned skills.
    A2  RETRIEVAL-ONLY    Router picks rank-0 of the tf-idf ∪ embed
                          union; no select_skill LLM gate.
    A3  NO-META           Synthesizer runs with empty authoring
                          guidance (active meta-skill not injected).
    A4  HARSH-RETIRE      Retirement min_tasks=20, threshold=0.0
                          (v5-pre-tuning). Kills marginal skills early.
    A5  NO-CANONICALIZATION  Pattern-canon threshold=1.0; near-
                          duplicate critic labels no longer collapse.
    A6  NO-GUARD          Already-covered threshold=1.0; synth may
                          produce near-duplicates of ACTIVE skills.
    A7  BANK-CAP=100      Restore cfg default 100 (v6 used 50) to
                          isolate whether the tighter cap helps.
    A8  FULL+META-SYNTH   Full system + MetaSynthesizer refreshes
                          the active meta-skill every 10 rounds.

Everything else matches v6: 100 rounds × 60 train × 40 eval on the
hard-subset file, 3 independent seeds (42, 7, 13) per ablation, so
we get 3 runs × 8 ablations = 24 MBPP+ runs.

Runs are launched SEQUENTIALLY via subprocess — 21 × ~30-40 min ≈ 10-14 h
— so Bedrock rate limits don't bunch up and each run's logs stream
clearly. The script is idempotent: if a run_dir already exists with
a ``loop.json``, that ablation+seed is skipped. ``--only`` and
``--seeds`` let you resume partial state without re-editing.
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
RESULTS_MBPP = REPO_ROOT / "results" / "mbpp"
DEFAULT_SUBSET = (
    REPO_ROOT / "results" / "subsets" / "mbpp_hard100_t60_e40_seed42.json"
)
DEFAULT_SEEDS = (42, 7, 13)


@dataclass
class Ablation:
    """One ablation × flag-set. ``tag_slug`` becomes part of the run
    dir name so you can pick it out of ``ls results/mbpp/``."""

    key: str
    tag_slug: str
    description: str
    extra_flags: list[str] = field(default_factory=list)


ABLATIONS: list[Ablation] = [
    Ablation(
        key="A1",
        tag_slug="a1_no_skills",
        description="NO-SKILLS: Router returns no skill for every task",
        extra_flags=["--force-no-skill"],
    ),
    Ablation(
        key="A2",
        tag_slug="a2_retrieval_only",
        description="RETRIEVAL-ONLY: top-1 retrieval, no LLM gate",
        extra_flags=["--retrieval-only"],
    ),
    Ablation(
        key="A3",
        tag_slug="a3_no_meta",
        description="NO-META: synthesizer sees empty authoring_guidance",
        extra_flags=["--no-meta-injection"],
    ),
    Ablation(
        key="A4",
        tag_slug="a4_harsh_retire",
        description="HARSH-RETIRE: min_tasks=20, threshold=0.0",
        extra_flags=[
            "--skill-retire-min-tasks", "20",
            "--skill-retire-contribution-threshold", "0.0",
        ],
    ),
    Ablation(
        key="A5",
        tag_slug="a5_no_canon",
        description="NO-CANONICALIZATION: pattern-canon threshold=1.0",
        extra_flags=["--pattern-canon-threshold", "1.0"],
    ),
    Ablation(
        key="A6",
        tag_slug="a6_no_guard",
        description=(
            "NO-GUARD: already-covered threshold=1.0 (no dup-skill skip)"
        ),
        extra_flags=["--pattern-canon-already-covered-threshold", "1.0"],
    ),
    Ablation(
        key="A7",
        tag_slug="a7_bank100",
        description="BANK-CAP=100: restore cfg default (v6 used 50)",
        extra_flags=["--skill-bank-max", "100"],
    ),
    Ablation(
        key="A8",
        tag_slug="a8_metasynth",
        description="FULL+META-SYNTH: refresh meta-skill every 10 rounds",
        extra_flags=["--meta-every", "10"],
    ),
]


class _TeeLog:
    """Mirror orchestrator prints into an ``orchestrator.log`` file so
    the top-level sweep has its own audit trail, independent of each
    child run's ``run.log``. Writes immediately so a kill -9 still
    leaves the log usable."""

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


def _baseline_flags(subset: Path, bank_cap: int) -> list[str]:
    """Flags shared by every ablation (match v6 except for the
    mechanism under test)."""
    return [
        "mbpp",
        "--subset", str(subset),
        "--rounds", "100",
        "--min-rounds", "100",
        "--min-delta", "0.0",
        "--skill-bank-max", str(bank_cap),
        "--db-mode", "per-run",
    ]


def _find_partial_run(tag: str) -> Path | None:
    """Return the run_dir for a partial (incomplete) run matching ``tag``.

    Used for resuming killed runs: if a dir exists with a valid
    loop.json but fewer rounds than expected, return it so the
    orchestrator can pass --out to resume.
    """
    if not RESULTS_MBPP.exists():
        return None
    for d in sorted(RESULTS_MBPP.iterdir()):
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


def _run_exists(tag: str) -> Path | None:
    """Return the completed run_dir for ``tag`` if one exists.

    ``run_skill_loop.py`` names runs
    ``mbpp_r<R>_t<T>_e<E>_<UTCts>_<tag>``, so we match the suffix.
    A run is 'completed' iff:
      * ``loop.json`` exists and parses, AND
      * it ran to ``rounds`` completion (``len(loop.rounds) >= rounds``
        from config.json, OR the run early-stopped).

    The completion check matters because a killed mid-sweep run
    leaves a partial ``loop.json`` behind; without this guard the
    orchestrator would skip the ablation on restart and record an
    incomplete result as "already done".
    """
    if not RESULTS_MBPP.exists():
        return None
    for d in sorted(RESULTS_MBPP.iterdir()):
        if not d.is_dir() or not d.name.endswith(f"_{tag}"):
            continue
        loop = d / "loop.json"
        cfg = d / "config.json"
        if not loop.exists():
            continue
        try:
            data = json.loads(loop.read_text())
        except Exception:  # noqa: BLE001 — partial write
            continue
        if data.get("early_stopped"):
            return d
        rounds_expected = None
        if cfg.exists():
            try:
                rounds_expected = json.loads(cfg.read_text()).get("rounds")
            except Exception:  # noqa: BLE001
                rounds_expected = None
        rounds_completed = len(data.get("rounds") or [])
        if rounds_expected is None or rounds_completed >= rounds_expected:
            return d
    return None


def _loop_metrics(run_dir: Path | None) -> dict:
    """Extract post-hoc summary stats from a run's ``loop.json``. Used
    so the top-level summary is analysable without re-reading 21 files.
    Returns an empty dict if the run failed before producing loop.json.
    """
    if run_dir is None:
        return {}
    loop_path = run_dir / "loop.json"
    if not loop_path.exists():
        return {}
    try:
        data = json.loads(loop_path.read_text())
    except Exception:  # noqa: BLE001 — partial write
        return {}
    rounds = data.get("rounds") or []
    if not rounds:
        return {"rounds_completed": 0}
    evals = [r["eval_pass_at_1"] for r in rounds]
    # Rolling-mean gain: mean(last 10) - mean(first 10). Smooths out
    # the single-round noise that raw (final - baseline) picks up.
    window = min(10, len(evals) // 2 or 1)
    early = sum(evals[:window]) / window
    late = sum(evals[-window:]) / window
    rollbacks = [r for r in rounds if r.get("rolled_back")]
    return {
        "rounds_completed": len(rounds),
        "baseline_eval_pass_at_1": evals[0],
        "final_eval_pass_at_1": evals[-1],
        "peak_eval_pass_at_1": max(evals),
        "peak_round_idx": evals.index(max(evals)),
        "rolling_mean_window": window,
        "rolling_mean_early": early,
        "rolling_mean_late": late,
        "rolling_mean_gain": late - early,
        "rollbacks": len(rollbacks),
        "early_stopped": data.get("early_stopped", False),
        "early_stop_reason": data.get("early_stop_reason"),
    }


@dataclass
class _InFlight:
    """Bookkeeping for one spawned seed-run — held until wait() fires.

    Child stdout/stderr is piped into ``stdout_path`` (a sibling file
    next to the child's future run_dir) so three parallel seeds don't
    interleave their prints on the orchestrator's terminal. The child's
    own ``run.log`` is still the authoritative per-run log; this file
    is just the raw stream.
    """

    ablation: Ablation
    seed: int
    tag: str
    cmd: list[str]
    proc: subprocess.Popen
    pid: int
    started_at: str
    t0: float
    stdout_path: Path
    stdout_fh: object


def _row_for_existing(
    ablation: Ablation, seed: int, tag: str, existing: Path
) -> dict:
    return {
        "ablation": ablation.key,
        "description": ablation.description,
        "seed": seed,
        "tag": tag,
        "status": "skipped_existing",
        "run_dir": str(existing),
        "run_log": str(existing / "run.log"),
        "metrics": _loop_metrics(existing),
    }


def _row_for_dry_run(
    ablation: Ablation, seed: int, tag: str, cmd: list[str]
) -> dict:
    return {
        "ablation": ablation.key,
        "description": ablation.description,
        "seed": seed,
        "tag": tag,
        "status": "dry_run",
        "command": cmd,
    }


def _build_cmd(
    ablation: Ablation, seed: int, subset: Path, bank_cap: int
) -> tuple[str, list[str]]:
    tag = f"{ablation.tag_slug}_s{seed}"
    # A7 overrides --skill-bank-max via extra_flags. argparse resolves
    # duplicate flags by last-wins, so appending the ablation's flags
    # after the baseline is enough.
    base = _baseline_flags(subset, bank_cap)
    cmd = [
        sys.executable,
        str(REPO_ROOT / "scripts" / "run_skill_loop.py"),
        *base,
        "--seed", str(seed),
        "--tag", tag,
        *ablation.extra_flags,
    ]
    return tag, cmd


def _spawn(
    ablation: Ablation, seed: int, tag: str, cmd: list[str], log: "_TeeLog"
) -> _InFlight:
    """Fire the child subprocess and return its bookkeeping record.
    Does NOT wait — caller batches waits across a seed-group so all
    seeds of an ablation run concurrently."""
    started_at = datetime.now(timezone.utc).isoformat()
    # Pipe child output to a file next to the run_dir's eventual home
    # so three parallel seeds don't interleave on the orchestrator's
    # terminal. The file lives in results/mbpp/ because the exact
    # run_dir name isn't known until the child creates it.
    stdout_path = RESULTS_MBPP / f"_orchestrator_stdout_{tag}.log"
    stdout_path.parent.mkdir(parents=True, exist_ok=True)
    stdout_fh = open(stdout_path, "w", encoding="utf-8")
    proc = subprocess.Popen(
        cmd, cwd=REPO_ROOT, stdout=stdout_fh, stderr=subprocess.STDOUT
    )
    log.write(
        f"  [spawn] {tag} pid={proc.pid} stdout={stdout_path.name} "
        f"started={started_at}"
    )
    return _InFlight(
        ablation=ablation,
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


def _finalize(
    inflight: _InFlight, returncode: int, log: "_TeeLog"
) -> dict:
    """Close the child's stdout handle, look up its run_dir, extract
    metrics, and write the one-line result banner. Returns the
    summary row for this run."""
    inflight.stdout_fh.close()
    dt = time.monotonic() - inflight.t0
    ended_at = datetime.now(timezone.utc).isoformat()
    run_dir = _run_exists(inflight.tag)
    status = "ok" if returncode == 0 and run_dir is not None else "failed"
    metrics = _loop_metrics(run_dir)
    metric_str = ""
    if metrics:
        metric_str = (
            f" baseline={metrics.get('baseline_eval_pass_at_1'):.3f} "
            f"final={metrics.get('final_eval_pass_at_1'):.3f} "
            f"peak={metrics.get('peak_eval_pass_at_1'):.3f} "
            f"gain={metrics.get('rolling_mean_gain'):+.3f}"
        )
    log.write(
        f"  [{status}] {inflight.tag} in {dt / 60:.1f} min, "
        f"exit={returncode}, "
        f"run_dir={run_dir.name if run_dir else '<missing>'}{metric_str}"
    )
    return {
        "ablation": inflight.ablation.key,
        "description": inflight.ablation.description,
        "seed": inflight.seed,
        "tag": inflight.tag,
        "status": status,
        "pid": inflight.pid,
        "command": inflight.cmd,
        "orchestrator_stdout_log": str(inflight.stdout_path),
        "started_at": inflight.started_at,
        "ended_at": ended_at,
        "wall_time_s": dt,
        "exit_code": returncode,
        "run_dir": str(run_dir) if run_dir else None,
        "run_log": str(run_dir / "run.log") if run_dir else None,
        "metrics": metrics,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="run_ablations")
    parser.add_argument(
        "--subset",
        type=Path,
        default=DEFAULT_SUBSET,
        help=(
            "path to MBPP+ hard-subset JSON. Defaults to the same file "
            "v6's 3 seeds used."
        ),
    )
    parser.add_argument(
        "--baseline-bank-cap",
        type=int,
        default=50,
        help=(
            "value of ``--skill-bank-max`` for A1–A6 (matches v6). A7 "
            "ignores this and uses 100 unconditionally."
        ),
    )
    parser.add_argument(
        "--seeds",
        type=int,
        nargs="+",
        default=list(DEFAULT_SEEDS),
        help="one run per seed per ablation; default 42 7 13 (matches v6).",
    )
    parser.add_argument(
        "--only",
        nargs="+",
        default=None,
        metavar="KEY",
        help=(
            "restrict to these ablation keys (A1 .. A7). Useful for "
            "resuming / re-running a specific ablation after a failure."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print the commands that would run without launching them.",
    )
    args = parser.parse_args(argv)

    if not args.subset.exists():
        raise SystemExit(f"--subset file not found: {args.subset}")

    selected = ABLATIONS
    if args.only:
        only = {k.upper() for k in args.only}
        selected = [a for a in ABLATIONS if a.key in only]
        missing = only - {a.key for a in selected}
        if missing:
            raise SystemExit(f"unknown ablation keys: {sorted(missing)}")

    started = datetime.now(timezone.utc).isoformat()
    # Orchestrator-level log. ``run.log`` is per-child-run; this one
    # logs the sweep itself (which PIDs, which wall times, which
    # failures), so post-hoc you can answer "was A3 seed 13 the one
    # that crashed?" without diffing child logs.
    log_path = (
        None if args.dry_run else RESULTS_MBPP / "ablations_orchestrator.log"
    )
    log = _TeeLog(log_path)
    orchestrator_pid = os.getpid()
    log.write(f"ablation runner starting at {started}")
    log.write(f"  orchestrator pid: {orchestrator_pid}")
    log.write(
        f"  ablations: {[a.key for a in selected]}   seeds: {args.seeds}"
    )
    log.write(f"  subset: {args.subset}")
    log.write(f"  baseline bank cap (A1-A6): {args.baseline_bank_cap}")
    log.write(
        f"  total runs: {len(selected) * len(args.seeds)} "
        f"({len(selected)} ablation groups × {len(args.seeds)} seeds, "
        f"seeds spawn in parallel within each group)"
    )
    if log_path is not None:
        log.write(f"  orchestrator log: {log_path}")
        log.write(
            f"  summary json: "
            f"{RESULTS_MBPP / 'ablations_summary.json'}"
        )

    summary: list[dict] = []

    def _flush_summary() -> None:
        """Write the current summary to disk. Called after every
        seed-group finishes so a crash still leaves a usable record."""
        if args.dry_run:
            return
        out_path = RESULTS_MBPP / "ablations_summary.json"
        out_path.write_text(
            json.dumps(
                {
                    "started_at": started,
                    "orchestrator_pid": orchestrator_pid,
                    "orchestrator_log": (
                        str(log_path) if log_path else None
                    ),
                    "subset": str(args.subset),
                    "baseline_bank_cap": args.baseline_bank_cap,
                    "seeds": args.seeds,
                    "runs": summary,
                },
                indent=2,
            )
        )

    t_all_0 = time.monotonic()
    try:
        for ablation in selected:
            log.write(
                f"\n=== {ablation.key} — {ablation.description} "
                f"(seeds {args.seeds} in parallel) ==="
            )
            # Pre-pass: separate seeds that are already done (skip) /
            # dry-run (print cmd) from those that need a live spawn.
            inflights: list[_InFlight] = []
            for seed in args.seeds:
                tag, cmd = _build_cmd(
                    ablation, seed, args.subset, args.baseline_bank_cap
                )
                existing = _run_exists(tag)
                if existing is not None:
                    log.write(
                        f"  [skip] {tag} already completed at "
                        f"{existing.name}"
                    )
                    summary.append(_row_for_existing(
                        ablation, seed, tag, existing
                    ))
                    continue
                partial = _find_partial_run(tag)
                if partial is not None:
                    cmd.extend(["--out", str(partial)])
                    log.write(
                        f"  [resume] {tag} from {partial.name}"
                    )
                log.write(f"  [plan] {tag}  cmd: {' '.join(cmd)}")
                if args.dry_run:
                    summary.append(_row_for_dry_run(
                        ablation, seed, tag, cmd
                    ))
                    continue
                inflights.append(_spawn(ablation, seed, tag, cmd, log))

            # Wait for all parallel spawns of this ablation before
            # moving to the next ablation. Ablations themselves stay
            # sequential — parallelizing ALL 21 would mean ~168
            # concurrent Bedrock calls which hits rate limits.
            for inflight in inflights:
                returncode = inflight.proc.wait()
                summary.append(_finalize(inflight, returncode, log))
            _flush_summary()

        elapsed = time.monotonic() - t_all_0
        log.write(
            f"\nablation sweep finished in {elapsed / 60:.1f} min "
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
