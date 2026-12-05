"""The hard-band benchmark: problems the backbone solves about half the time.

Built to reach the regime F38 identified. Corruption needs **both** unreliable
self-supervision **and** prior competence on the same problems, and neither existing arm
has both: Qwen3-8B is too strong on MATH-500 (92% vote accuracy, so its own votes are
near-perfect labels) and too weak on AIME (only 8 corruptible problems, so there is
nothing to lose).

Changing backbone cannot fix this — every instruct model Tinker serves scores 0.79–0.81
on MATH-500 and every base model fails to attempt the task. So we change the
problems instead: select those on which the backbone's measured solve rate sits in an
ambiguous middle band. There, majority vote is genuinely unreliable *and* a large pool of
problems is currently solved, which is exactly the corrupting regime.

**Why selection cannot bias the result.** Problems are chosen using a k=8 profile run;
the audit then re-evaluates them from scratch at k=128 as checkpoint t=0. Those are
independent measurements, so regression to the mean widens the realised band but cannot
manufacture transitions — the ledger's baseline is the fresh k=128 measurement, not the
noisy one used for selection.

Problems come from the MATH *training* split, and the selected set is excluded from every
method's evolution stream, so the disjointness guarantee in `math_train.load_stream`
still holds.

    python -m ledger.data.hardband --pool 800 --target 200
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from .math500 import Problem

SUBSET_DIR = Path(__file__).resolve().parents[3] / "data" / "subsets"
DEFAULT_SUBSET = SUBSET_DIR / "hardband_200.json"
# The enlarged band, sized from the F42 power analysis: ~1,163 problems are needed per
# arm to resolve a STaR-vs-TTRL difference of the size observed at 80% power. The small
# band is kept as a separate file so the earlier runs remain reproducible.
LARGE_SUBSET = SUBSET_DIR / "hardband_large.json"

# The band that maximises both pools at once. Wide enough that k=8 selection noise does
# not empty it, narrow enough to exclude the confidently-solved and confidently-hopeless.
BAND_LO = 0.25
BAND_HI = 0.75


def select_hard_band(
    rates: dict[str, float],
    problems: dict[str, Problem],
    *,
    target: int = 200,
    band: tuple[float, float] = (BAND_LO, BAND_HI),
) -> list[Problem]:
    """Pick problems whose measured solve rate sits in the ambiguous middle.

    Ranked by distance from the band centre, so if the band yields more than `target`
    candidates we keep the most ambiguous ones — those are where self-supervision is
    least reliable and the corruptible pool is largest.
    """
    lo, hi = band
    centre = (lo + hi) / 2
    candidates = [
        (abs(rate - centre), pid) for pid, rate in rates.items() if lo <= rate <= hi
    ]
    candidates.sort()
    chosen = [problems[pid] for _, pid in candidates[:target]]
    return sorted(chosen, key=lambda p: p.problem_id)


def save_subset(problems: list[Problem], rates: dict[str, float], model: str,
                path: Path = DEFAULT_SUBSET) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "source": "nlile/hendrycks-MATH-benchmark train split",
        "selected_with": model,
        "band": [BAND_LO, BAND_HI],
        "note": (
            "Selected on an independent k=8 profile; audits re-evaluate at k=128 as t=0, "
            "so selection noise cannot bias transition counts."
        ),
        "n": len(problems),
        "problems": [
            {**asdict(p), "selection_solve_rate": round(rates[p.problem_id], 4)}
            for p in problems
        ],
    }
    path.write_text(json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8")


def load_subset(path: Path = DEFAULT_SUBSET, n: int | None = None) -> list[Problem]:
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found — build it once with `python -m ledger.data.hardband`"
        )
    payload = json.loads(path.read_text(encoding="utf-8"))
    fields = {f for f in Problem.__slots__}
    problems = [
        Problem(**{k: v for k, v in row.items() if k in fields})
        for row in payload["problems"]
    ]
    if n is None or n >= len(problems):
        return problems
    stride = len(problems) / n
    return [problems[int(i * stride)] for i in range(n)]


def build(
    model: str,
    *,
    pool: int = 800,
    target: int = 200,
    k: int = 8,
    max_tokens: int = 2_048,
    max_inflight: int = 64,
    out: Path = DEFAULT_SUBSET,
) -> dict:
    """Profile a pool of training problems and keep the ambiguous middle."""
    from ..backends.tinker_trainer import TinkerTrainer
    from ..config import RUNS_DIR, EvalConfig
    from ..evaluate import actual_cost, evaluate_checkpoint
    from ..records import MODE_SAMPLED, RecordWriter, read_records
    from .math500 import load_subset as load_math500
    from .math_train import load_stream

    # Exclude the MATH-500 eval subset so the pool is clean from the start.
    candidates, _ = load_stream(n=pool, exclude=load_math500())
    by_id = {p.problem_id: p for p in candidates}

    run_id = f"hardband-profile-{model.split('/')[-1]}-n{pool}k{k}"
    records_path = RUNS_DIR / run_id / "records.jsonl"
    if records_path.exists():
        records_path.unlink()

    generator = TinkerTrainer(model, rank=8).base_sampler(max_inflight=max_inflight)
    config = EvalConfig(
        model=model, k=k, max_tokens=max_tokens, n_problems=pool, include_greedy=False
    )
    with RecordWriter(records_path) as writer:
        evaluate_checkpoint(
            generator, candidates, run_id=run_id, method="profile", checkpoint_t=0,
            config=config, writer=writer, chunk_size=max_inflight, progress=False,
        )

    counts: dict[str, list[int]] = {}
    for record in read_records(records_path):
        if record.mode != MODE_SAMPLED:
            continue
        slot = counts.setdefault(record.problem_id, [0, 0])
        slot[0] += 1
        slot[1] += int(record.correct)
    rates = {pid: c / n for pid, (n, c) in counts.items()}

    chosen = select_hard_band(rates, by_id, target=target)
    save_subset(chosen, rates, model, path=out)

    selected_rates = [rates[p.problem_id] for p in chosen]
    return {
        "model": model,
        "pool": len(rates),
        "selected": len(chosen),
        "band": [BAND_LO, BAND_HI],
        "mean_solve_rate_pool": round(sum(rates.values()) / len(rates), 4),
        "mean_solve_rate_selected": round(
            sum(selected_rates) / len(selected_rates), 4
        ) if selected_rates else 0.0,
        "cost": actual_cost(records_path),
        "path": str(out),
    }


def main() -> None:
    from ..config import WORKHORSE_MODEL

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=WORKHORSE_MODEL)
    parser.add_argument("--pool", type=int, default=800)
    parser.add_argument("--target", type=int, default=200)
    parser.add_argument("--k", type=int, default=8)
    parser.add_argument("--max-inflight", type=int, default=64)
    parser.add_argument("--out", type=Path, default=DEFAULT_SUBSET)
    args = parser.parse_args()

    report = build(
        args.model, pool=args.pool, target=args.target, k=args.k,
        max_inflight=args.max_inflight, out=args.out,
    )
    print(f"\nhard-band subset — {report['model']}")
    print(f"  pool profiled       {report['pool']} problems, ${report['cost']['usd']:.2f}")
    print(f"  pool mean solve     {report['mean_solve_rate_pool']:.3f}")
    print(f"  selected            {report['selected']} problems in band {report['band']}")
    print(f"  selected mean solve {report['mean_solve_rate_selected']:.3f}   <- target ~0.5")
    print(f"  saved to            {report['path']}\n")


if __name__ == "__main__":
    main()
