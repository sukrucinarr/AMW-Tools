"""Measure how Tinker throughput scales with concurrency.

Needed to answer a specific question: if we ran Project E's pass@k sweeps locally on the
4090 instead of paying Tinker, how much wall-clock would that cost us? Answering it
honestly needs Tinker's *real* throughput at the concurrency we would actually use, not
an extrapolation from two runs that differed in shape.

Working rule 4 reports ~300 concurrent workers as tested. Scaling is sublinear —
early observations were 11.8 samples/s at 32-way and 17.8 at 64-way — so the useful
output here is the curve, and the concurrency beyond which more workers stop helping.

Deliberately cheap: a few hundred samples per level, well under a dollar in total.

Usage:
    python -m ledger.bench_tinker --levels 16,64,200 --samples 400
"""

from __future__ import annotations

import argparse
import time

from .config import DOCS_DIR, WORKHORSE_MODEL
from .data.math500 import load_subset
from .evaluate import build_prompt
from .records import write_json_atomic


def bench_concurrency(
    model: str = WORKHORSE_MODEL,
    *,
    levels: tuple[int, ...] = (16, 64, 200),
    total_samples: int = 400,
    k: int = 8,
    max_tokens: int = 1_500,
) -> dict:
    from .backends.tinker_backend import TinkerGenerator

    n_problems = max(1, total_samples // k)
    problems = load_subset(n=n_problems)
    prompts = [build_prompt(p) for p in problems]

    results = {"model": model, "k": k, "n_problems": n_problems, "levels": {}}
    for level in levels:
        generator = TinkerGenerator(model, max_inflight=level)
        started = time.time()
        batches = generator.generate(
            prompts, n=k, temperature=0.8, max_tokens=max_tokens, top_p=0.95
        )
        elapsed = time.time() - started

        samples = sum(len(b) for b in batches)
        tokens = sum(g.completion_tokens for b in batches for g in b)
        cost = sum(g.cost_usd for b in batches for g in b)
        results["levels"][level] = {
            "seconds": round(elapsed, 1),
            "samples": samples,
            "samples_per_s": round(samples / elapsed, 2),
            "tokens_per_s": round(tokens / elapsed),
            "cost_usd": round(cost, 4),
        }
        print(
            f"  inflight {level:>4}: {samples / elapsed:6.2f} samples/s  "
            f"{tokens / elapsed:7.0f} tok/s  {elapsed:5.1f}s  ${cost:.3f}",
            flush=True,
        )

    write_json_atomic(DOCS_DIR / "tinker_concurrency.json", results)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=WORKHORSE_MODEL)
    parser.add_argument("--levels", default="16,64,200")
    parser.add_argument("--samples", type=int, default=400)
    parser.add_argument("--k", type=int, default=8)
    args = parser.parse_args()

    levels = tuple(int(x) for x in args.levels.split(","))
    print(f"Tinker concurrency scaling — {args.model}, ~{args.samples} samples per level")
    results = bench_concurrency(args.model, levels=levels, total_samples=args.samples, k=args.k)

    best = max(results["levels"].items(), key=lambda kv: kv[1]["samples_per_s"])
    print(f"\nbest: {best[0]}-way at {best[1]['samples_per_s']} samples/s")
    print(f"total spend: ${sum(v['cost_usd'] for v in results['levels'].values()):.3f}")


if __name__ == "__main__":
    main()
