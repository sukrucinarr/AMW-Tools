"""What is running, how far along, and what it has cost so far.

Long runs are launched detached (`nohup ... &`) so they survive a disconnected shell or a
tool timeout. The cost of that is invisibility: nothing shows up as a live process in an
IDE or agent UI, and the only evidence a sweep is alive is its record file growing.

This makes that visible in one command.

    python -m ledger.status
    watch -n 60 'python -m ledger.status'
"""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

from .config import RUNS_DIR, TOTAL_BUDGET_USD
from .costs import collect, summarise


def running_jobs() -> list[tuple[str, str, str]]:
    """(pid, elapsed, run_id) for each live audit process."""
    try:
        out = subprocess.run(
            ["ps", "-eo", "pid,etime,args"], capture_output=True, text=True, timeout=15
        ).stdout
    except Exception:
        return []

    jobs = []
    for line in out.splitlines():
        if "ledger.methods" not in line and "ledger.controls" not in line:
            continue
        if "ps -eo" in line or "grep" in line:
            continue
        parts = line.split()
        if len(parts) < 3:
            continue
        pid, elapsed = parts[0], parts[1]
        run_id = ""
        if "--run-id" in parts:
            run_id = parts[parts.index("--run-id") + 1]
        elif "--source-run" in parts:
            run_id = f"collateral-{parts[parts.index('--source-run') + 1]}"
        jobs.append((pid, elapsed, run_id or "?"))
    return jobs


def progress(run_id: str) -> tuple[int, float, float]:
    """(records, USD, minutes since last write) for a run directory."""
    path = RUNS_DIR / run_id / "records.jsonl"
    if not path.exists():
        return 0, 0.0, 0.0
    from .evaluate import actual_cost

    cost = actual_cost(path)
    stale = (time.time() - path.stat().st_mtime) / 60
    return cost["n_samples"], cost["usd"], stale


def main() -> None:
    jobs = running_jobs()
    print(f"\n{'=' * 72}")
    if not jobs:
        print("No audit processes running.")
    else:
        print(f"{len(jobs)} audit process(es) running")
        print(f"{'=' * 72}")
        print(f"  {'run':<20}{'pid':>8}{'elapsed':>10}{'samples':>10}{'USD':>9}{'last write':>12}")
        for pid, elapsed, run_id in jobs:
            n, usd, stale = progress(run_id)
            # A run whose records have not grown in a long time is either inside a very
            # large chunk or wedged; either way it is worth knowing.
            flag = "  <- stalled?" if stale > 25 and n else ""
            print(
                f"  {run_id:<20}{pid:>8}{elapsed:>10}{n:>10,}{usd:>9.2f}"
                f"{stale:>10.0f}m{flag}"
            )
    print(f"{'=' * 72}")

    s = summarise(collect())
    print(
        f"  spend ${s['total_usd']:,.2f} of ${TOTAL_BUDGET_USD:,.0f} "
        f"({s['pct_of_budget']:.1f}%) — ${s['remaining_usd']:,.2f} remaining\n"
    )


if __name__ == "__main__":
    main()
