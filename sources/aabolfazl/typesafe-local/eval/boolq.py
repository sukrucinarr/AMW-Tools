"""BoolQ: an external, gold-labelled test of the `noul` primitive.

The 96-example set in `eval/noul_dev.json` is mine — I wrote the documents, the
questions and the answers. It is enough to show the calibration machinery works,
and worth nothing as evidence about the world, because I chose the distribution.

BoolQ is someone else's: naturally occurring yes/no questions paired with a
Wikipedia passage, 3,270 held-out examples, 62% yes. It maps onto `noul` exactly
— passage is the state, question is the instruction, the gold answer is the
label — so there is no room to make it easy by construction.

Three conditions, because the interesting question is not "what is the accuracy"
but "does a calibration fitted somewhere else survive contact with real data":

  raw        no correction at all
  transfer   the correction fitted on my toy set, applied here unchanged
  in-domain  fitted on half of BoolQ, scored on the other half

`transfer` is the honest test of the README's calibration section. If it helps,
the correction captured something about the model. If it hurts, it captured
something about my toy set.

Run:
    .venv/bin/python eval/boolq.py --limit 400      # ~30 s, for a quick look
    .venv/bin/python eval/boolq.py                  # all 3,270, ~4 min
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ots.calibration import _sigmoid, accuracy, auc, brier, ece, fit_platt, reliability_table
from ots.engine import Calibration, Noul, SystemOneEngine

CACHE = Path(__file__).parent / "boolq_gaps.json"


def collect(engine: SystemOneEngine, limit: int | None, batch: int) -> tuple[np.ndarray, np.ndarray]:
    """Score every example and keep the raw (yes - no) log-mass gap.

    Questions are batched per passage only when several share one — BoolQ gives
    each question its own passage, so this is one request per example and the
    shared-state trick buys nothing here. That is a property of the dataset, not
    of the engine.
    """
    from datasets import load_dataset

    rows = load_dataset("google/boolq", split="validation")
    if limit:
        rows = rows.select(range(min(limit, len(rows))))

    gaps, labels = [], []
    started = time.perf_counter()
    for i in range(0, len(rows), batch):
        chunk = rows[i : i + batch]
        for passage, question, answer in zip(
            chunk["passage"], chunk["question"], chunk["answer"], strict=True
        ):
            result = engine.evaluate(
                passage,
                {"q": Noul(instructions=f"Answer this question about the passage: {question}?")},
            )["answers"]["q"]
            log_mass = result["debug"]["log_mass"]
            gaps.append(log_mass[1] - log_mass[0])
            labels.append(float(answer))
        done = min(i + batch, len(rows))
        rate = done / (time.perf_counter() - started)
        print(f"    {done}/{len(rows)}  ({rate:.1f}/s)", end="\r", flush=True)
    print(f"    {len(rows)} examples in {time.perf_counter() - started:.0f}s" + " " * 20)
    return np.array(gaps), np.array(labels)


def bootstrap(fn, probs: np.ndarray, labels: np.ndarray, n: int = 2000, seed: int = 0) -> tuple[float, float]:
    """Percentile interval. Resampling examples, so it reflects sampling error
    in this test set, not run-to-run noise in the model."""
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(probs), size=(n, len(probs)))
    draws = np.array([fn(probs[i], labels[i]) for i in idx])
    return tuple(np.percentile(draws, [2.5, 97.5]))


def report(name: str, probs: np.ndarray, labels: np.ndarray, show_table: bool = False) -> dict:
    acc, e, b = accuracy(probs, labels), ece(probs, labels), brier(probs, labels)
    acc_lo, acc_hi = bootstrap(accuracy, probs, labels)
    ece_lo, ece_hi = bootstrap(ece, probs, labels)
    print(f"\n  {name}")
    print(f"    accuracy : {acc:.3f}  [{acc_lo:.3f}, {acc_hi:.3f}]")
    print(f"    ECE      : {e:.3f}  [{ece_lo:.3f}, {ece_hi:.3f}]")
    print(f"    Brier    : {b:.3f}")
    print(f"    mean p   : {probs.mean():.3f}   (base rate {labels.mean():.3f})")
    if show_table:
        print(reliability_table(probs, labels))
    return {"accuracy": acc, "ece": e, "brier": b}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=None, help="use only the first N examples")
    parser.add_argument("--model", default=None)
    parser.add_argument("--batch", type=int, default=25, help="progress reporting granularity")
    parser.add_argument("--refresh", action="store_true", help="ignore the cached gaps")
    args = parser.parse_args()

    engine = SystemOneEngine(args.model) if args.model else SystemOneEngine()
    key = f"{engine.model_id}:{args.limit}"

    cached = json.loads(CACHE.read_text()) if CACHE.exists() and not args.refresh else {}
    if cached.get("key") == key:
        gaps, labels = np.array(cached["gaps"]), np.array(cached["labels"])
        print(f"model: {engine.model_id}\nusing {len(gaps)} cached scores ({CACHE.name})")
    else:
        print(f"model: {engine.model_id}\nscoring BoolQ validation ...")
        gaps, labels = collect(engine, args.limit, args.batch)
        CACHE.write_text(json.dumps({"key": key, "gaps": gaps.tolist(), "labels": labels.tolist()}))

    majority = max(labels.mean(), 1 - labels.mean())
    signal = auc(gaps, labels)
    print("\n" + "=" * 68)
    print(f"BoolQ validation · {len(gaps)} examples · {labels.mean():.1%} yes")
    print("=" * 68)
    print(f"\n  AUC {signal:.3f}   (unchanged by any calibration below)")
    print(f"  always-guess-the-majority accuracy: {majority:.3f}")

    # 1. raw
    report("raw — no correction", _sigmoid(gaps), labels)

    # 2. transfer: the correction fitted on the synthetic set.
    toy = Calibration.load(Path(__file__).parent.parent / "calibration.json")
    if toy == Calibration():
        print("\n  transfer — skipped, no calibration.json present (run ots-calibrate first)")
    elif toy.model == engine.model_id:
        report(
            f"transfer — fitted on my toy set, same model (a={toy.noul_a:.2f}, b={toy.noul_b:.2f})",
            _sigmoid(toy.noul_a * gaps + toy.noul_b),
            labels,
        )
    else:
        # The engine refuses this pairing at construction. Showing it anyway,
        # clearly labelled, because it is the evidence for that guard.
        report(
            f"cross-model — fitted on {toy.model.split('/')[-1]}, applied to this model "
            f"(a={toy.noul_a:.2f}, b={toy.noul_b:.2f}) — the engine REFUSES this pairing",
            _sigmoid(toy.noul_a * gaps + toy.noul_b),
            labels,
        )

    # 3. in-domain, fitted and scored on disjoint halves
    rng = np.random.default_rng(0)
    order = rng.permutation(len(gaps))
    train, test = order[: len(order) // 2], order[len(order) // 2 :]
    a, b = fit_platt(gaps[train], labels[train])
    report(f"in-domain — fitted on the other half (a={a:.2f}, b={b:.2f})",
           _sigmoid(a * gaps[test] + b), labels[test], show_table=True)

    print("\n" + "=" * 68)
    print("READING")
    print("=" * 68)
    print(f"\n  AUC {signal:.3f} is the ceiling: calibration only rescales, so no")
    print(f"  correction below can move it. Accuracy above the {majority:.3f} majority")
    print("  baseline is what separates a real signal from a base-rate guess.")
    print("\n  Compare `transfer` with `in-domain`. If the toy correction lands close")
    print("  to the in-domain one, it captured a property of the model. If it lands")
    print("  far off — or worse than raw — it captured a property of my toy set, and")
    print("  the README's calibration numbers describe that set rather than the model.")


if __name__ == "__main__":
    main()
