"""Measuring and fixing the probabilities.

A model is *calibrated* when its confidence matches reality: of all the answers
it gave 0.8 to, about 80% should be right. This almost never happens by
accident, and a model that is confidently wrong is worse than useless for
automation - the whole point of a System One model is that your code can trust
the number.

This module does three things:

1. Measures calibration (ECE, Brier, a reliability table you can read).
2. Fits a correction on labelled data (Platt scaling for noul,
   temperature for choice/score).
3. Reports before/after on a held-out split, so you can see whether the
   correction actually helped rather than just memorised the data.

Run it:  .venv/bin/python -m ots.calibration
"""

from __future__ import annotations

import itertools
import json

import numpy as np

from ots import PROJECT_ROOT
from ots.engine import Calibration, Noul, SystemOneEngine

CALIBRATION_PATH = PROJECT_ROOT / "calibration.json"
DATASET_PATH = PROJECT_ROOT / "eval" / "noul_dev.json"


# --------------------------------------------------------------------------
# Metrics
# --------------------------------------------------------------------------

def brier(probs: np.ndarray, labels: np.ndarray) -> float:
    """Mean squared error of the probabilities. Lower is better; 0.25 is what
    you get by always saying 0.5."""
    return float(np.mean((probs - labels) ** 2))


def accuracy(probs: np.ndarray, labels: np.ndarray, threshold: float = 0.5) -> float:
    return float(np.mean((probs >= threshold) == (labels >= 0.5)))


def _bins(probs: np.ndarray, labels: np.ndarray, n_bins: int, *, keep_empty: bool = False):
    """Bucket predictions by confidence.

    Yields (lo, hi, n, share_of_all, mean_confidence, observed_accuracy). One
    definition of the bucket boundaries, used by both `ece` and
    `reliability_table`; the first bucket is closed at 0.5 because confidence,
    being max(p, 1-p), cannot fall below it.
    """
    conf = np.where(probs >= 0.5, probs, 1 - probs)
    correct = ((probs >= 0.5) == (labels >= 0.5)).astype(float)
    edges = np.linspace(0.5, 1.0, n_bins + 1)

    for lo, hi in itertools.pairwise(edges):
        in_bin = (conf > lo) & (conf <= hi) if lo > 0.5 else (conf >= lo) & (conf <= hi)
        n = int(in_bin.sum())
        if n == 0:
            if keep_empty:
                yield float(lo), float(hi), 0, 0.0, 0.0, 0.0
            continue
        yield (
            float(lo), float(hi), n, float(in_bin.mean()),
            float(conf[in_bin].mean()), float(correct[in_bin].mean()),
        )


def ece(probs: np.ndarray, labels: np.ndarray, n_bins: int = 10) -> float:
    """Expected Calibration Error.

    Bucket the predictions by confidence, and in each bucket compare the
    average confidence against how often it was actually right. ECE is the
    weighted average of those gaps. 0.0 is perfect; 0.3 means your stated
    probabilities are off by 30 points on average.
    """
    return float(sum(
        share * abs(actual - said) for _, _, _, share, said, actual in _bins(probs, labels, n_bins)
    ))


def reliability_table(probs: np.ndarray, labels: np.ndarray, n_bins: int = 5) -> str:
    """A text reliability diagram. `said` should track `actual`.

    Shares `_bins` with `ece` so the table is always a decomposition of the
    number printed beside it, rather than a second copy of the bucketing rule
    that can drift away from it.
    """
    lines = [f"  {'confidence bucket':>20}  {'n':>4}  {'said':>6}  {'actual':>7}  gap"]
    for lo, hi, n, _share, said, actual in _bins(probs, labels, n_bins, keep_empty=True):
        label = f"{lo:.2f} - {hi:.2f}"
        if n == 0:
            lines.append(f"  {label:>20}  {n:>4}       -        -    -")
            continue
        bar = "#" * round(abs(said - actual) * 40)
        lines.append(f"  {label:>20}  {n:>4}  {said:>6.3f}  {actual:>7.3f}  {said - actual:+.3f} {bar}")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Fitting
# --------------------------------------------------------------------------

def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(x, -60, 60)))


def _softmax_pair(two: np.ndarray) -> float:
    """p(yes) from a [no, yes] pair, matching what the engine's softmax does."""
    shifted = two - two.max()
    weights = np.exp(shifted)
    return float(weights[1] / weights.sum())


def fit_platt(gaps: np.ndarray, labels: np.ndarray, iters: int = 100) -> tuple[float, float]:
    """Fit p(yes) = sigmoid(a * gap + b): one-feature logistic regression.

    `b` is what fixes a model that says yes to everything; `a` is what fixes
    over/under-confidence.

    Two details make this the Platt (1999) / Lin-Lin-Weng (2007) version
    rather than naive Newton, and both matter - without them the fit diverges
    to enormous coefficients and turns every probability into a hard 0 or 1:

    * Smoothed targets instead of hard 0/1 labels. When the data is close to
      separable, hard targets push the optimum to infinite coefficients.
    * A backtracking line search. A full Newton step can overshoot into the
      saturated region where the curvature is ~0 and the next step explodes.
    """
    n_pos, n_neg = float((labels >= 0.5).sum()), float((labels < 0.5).sum())
    hi, lo = (n_pos + 1) / (n_pos + 2), 1 / (n_neg + 2)
    targets = np.where(labels >= 0.5, hi, lo)

    x = np.column_stack([gaps, np.ones_like(gaps)])
    w = np.array([0.0, np.log((n_neg + 1) / (n_pos + 1)) * -1.0])

    def nll(v: np.ndarray) -> float:
        z = x @ v
        # log(1+exp(z)) computed without overflow.
        return float(np.sum(targets * np.logaddexp(0, -z) + (1 - targets) * np.logaddexp(0, z)))

    current = nll(w)
    for _ in range(iters):
        p = _sigmoid(x @ w)
        grad = x.T @ (p - targets)
        if np.abs(grad).max() < 1e-7:
            break
        curvature = np.clip(p * (1 - p), 1e-12, None)
        hess = x.T @ (x * curvature[:, None]) + 1e-10 * np.eye(2)
        step = np.linalg.solve(hess, grad)

        scale = 1.0
        for _ in range(50):                      # backtracking line search
            candidate = w - scale * step
            value = nll(candidate)
            if value < current:
                w, current = candidate, value
                break
            scale *= 0.5
        else:
            break                                # no downhill step exists; done

    return float(w[0]), float(w[1])


def auc(scores: np.ndarray, labels: np.ndarray) -> float:
    """Area under the ROC curve: how well `scores` RANK positives above
    negatives, ignoring scale entirely.

    This is the diagnostic that decides whether calibration is worth doing.
    AUC near 0.5 means the model has no signal and no amount of rescaling will
    help. A high AUC with a bad ECE means the model knows the answer and is
    merely stating it on the wrong scale - which is exactly what Platt scaling
    repairs.
    """
    # Tied scores must share the AVERAGE of the ranks they span. Handing them
    # sequential ranks makes a model with no signal at all look decisive: four
    # identical scores return AUC 0.0, 1.0 or 0.25 purely from label order,
    # where the answer is 0.5. Saturated gaps (the 1e-300 clip floor) tie
    # exactly, so this is reachable, and it misreads "no signal" as "strong
    # inverted signal" in the one number that decides whether to calibrate.
    scores = np.asarray(scores, dtype=float)
    order = np.argsort(scores, kind="mergesort")
    ranks = np.empty(len(scores), dtype=float)
    ranks[order] = np.arange(1, len(scores) + 1)
    sorted_scores = scores[order]
    start = 0
    for i in range(1, len(sorted_scores) + 1):
        if i == len(sorted_scores) or sorted_scores[i] != sorted_scores[start]:
            if i - start > 1:
                ranks[order[start:i]] = ranks[order[start:i]].mean()
            start = i
    positive = labels >= 0.5
    n_pos, n_neg = float(positive.sum()), float((~positive).sum())
    if n_pos == 0 or n_neg == 0:
        return float("nan")
    return float((ranks[positive].sum() - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg))


# --------------------------------------------------------------------------
# Harness
# --------------------------------------------------------------------------

def collect_noul_gaps(engine: SystemOneEngine, dataset: list[dict]) -> tuple[np.ndarray, np.ndarray]:
    """Score every example and keep the raw (yes - no) log-mass gap.

    The gap is what calibration is fitted on. Collecting it once means you can
    re-fit instantly without touching the GPU again.

    Rows are grouped by state so each document is encoded once and all of its
    questions ride the same cache - which is the whole point of the engine, and
    on the shipped dataset turns 96 document encodes into 12.
    """
    by_state: dict[str, list[int]] = {}
    for index, row in enumerate(dataset):
        by_state.setdefault(json.dumps(row["state"], sort_keys=True), []).append(index)

    gaps = [0.0] * len(dataset)
    labels = [0.0] * len(dataset)
    for done, indices in enumerate(by_state.values(), 1):
        questions = {str(i): Noul(instructions=dataset[i]["question"]) for i in indices}
        answers = engine.evaluate(dataset[indices[0]]["state"], questions)["answers"]
        for i in indices:
            log_mass = answers[str(i)]["debug"]["log_mass"]
            gaps[i] = log_mass[1] - log_mass[0]
            labels[i] = float(dataset[i]["label"])
        print(f"    ... {done}/{len(by_state)} documents")
    return np.array(gaps), np.array(labels)


def report(title: str, probs: np.ndarray, labels: np.ndarray) -> None:
    majority = max(labels.mean(), 1 - labels.mean())
    print(f"\n  {title}")
    print(f"    AUC      : {auc(probs, labels):.3f}   (0.5 = no signal; unchanged by calibration)")
    print(f"    accuracy : {accuracy(probs, labels):.3f}   (always-guess-the-majority: {majority:.3f})")
    print(f"    ECE      : {ece(probs, labels):.3f}   (0 = perfect)")
    print(f"    Brier    : {brier(probs, labels):.3f}   (lower is better)")
    print(f"    mean p   : {probs.mean():.3f}   (should track the base rate: {labels.mean():.3f})")
    print(reliability_table(probs, labels))


def main() -> None:
    dataset = json.loads(DATASET_PATH.read_text())
    print(f"dataset: {len(dataset)} labelled noul examples "
          f"({int(sum(r['label'] for r in dataset))} yes / "
          f"{int(len(dataset) - sum(r['label'] for r in dataset))} no)")

    print("\nloading model ...")
    engine = SystemOneEngine()

    print("scoring examples ...")
    gaps, labels = collect_noul_gaps(engine, dataset)

    # Split so the correction is fitted and judged on different data. Without
    # this you cannot tell a real fix from memorisation.
    rng = np.random.default_rng(0)
    order = rng.permutation(len(gaps))
    half = len(order) // 2
    train, test = order[:half], order[half:]

    print("\n" + "=" * 68)
    print("BEFORE  (raw model, no correction)")
    print("=" * 68)
    report("held-out test set", _sigmoid(gaps[test]), labels[test])

    a, b = fit_platt(gaps[train], labels[train])
    calibration = Calibration(noul_a=a, noul_b=b, model=engine.model_id)

    # Score the "after" numbers through the very object the server will use, so
    # this table cannot report an improvement the serving path does not produce.
    corrected = np.array([
        _softmax_pair(calibration.apply(np.array([0.0, gap]), "noul")) for gap in gaps[test]
    ])
    print("\n" + "=" * 68)
    print(f"AFTER   (Platt scaling fitted on the other half: a={a:.3f}, b={b:.3f})")
    print("=" * 68)
    report("held-out test set", corrected, labels[test])

    calibration.save(CALIBRATION_PATH)
    print(f"\nwrote {CALIBRATION_PATH.relative_to(PROJECT_ROOT)} - the server picks this up on start.")


if __name__ == "__main__":
    main()
