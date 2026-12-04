"""The metrics have to be right before any number they produce means anything.

These are the properties that matter, not line coverage: AUC must be invariant
to monotone rescaling and must return 0.5 on ties, ECE must be zero for a
perfectly calibrated predictor, and the Platt fit must not run away when the
data is separable.
"""

import numpy as np
import pytest

from ots.calibration import _sigmoid, accuracy, auc, brier, ece, fit_platt, reliability_table

# --------------------------------------------------------------------------
# AUC
# --------------------------------------------------------------------------

def test_auc_perfect_and_inverted():
    scores = np.array([0.0, 1.0, 2.0, 3.0])
    labels = np.array([0.0, 0.0, 1.0, 1.0])
    assert auc(scores, labels) == 1.0
    assert auc(-scores, labels) == 0.0


@pytest.mark.parametrize("labels", [[1, 1, 0, 0], [0, 0, 1, 1], [1, 0, 1, 0]])
def test_auc_all_ties_is_half_regardless_of_label_order(labels):
    """A model with no signal must read as no signal.

    Sequential ranks over tied scores would make this 0.0, 1.0 or 0.25 purely
    from the order the labels happen to arrive in, which would misreport a
    degenerate model as strongly (anti-)predictive.
    """
    scores = np.ones(4)
    assert auc(scores, np.array(labels, dtype=float)) == pytest.approx(0.5)


def test_auc_is_invariant_to_monotone_rescaling():
    """This is why AUC is the diagnostic: calibration cannot change it."""
    rng = np.random.default_rng(0)
    scores = rng.normal(size=200)
    labels = (rng.random(200) < _sigmoid(scores)).astype(float)
    before = auc(scores, labels)
    for a, b in [(0.3, -2.0), (5.0, 1.0), (0.97, -3.38)]:
        assert auc(a * scores + b, labels) == pytest.approx(before)


def test_auc_undefined_for_one_class():
    assert np.isnan(auc(np.array([1.0, 2.0]), np.array([1.0, 1.0])))


# --------------------------------------------------------------------------
# ECE / Brier
# --------------------------------------------------------------------------

def test_ece_is_zero_when_confidence_matches_outcomes():
    # 100 predictions at 0.8 confidence, exactly 80 of them correct.
    probs = np.full(100, 0.8)
    labels = np.array([1.0] * 80 + [0.0] * 20)
    assert ece(probs, labels) == pytest.approx(0.0, abs=1e-12)


def test_ece_is_large_when_confidently_wrong():
    probs = np.full(100, 0.95)
    labels = np.zeros(100)
    assert ece(probs, labels) == pytest.approx(0.95, abs=1e-9)


def test_brier_bounds():
    labels = np.array([1.0, 0.0, 1.0, 0.0])
    assert brier(labels, labels) == 0.0                      # perfect
    assert brier(np.full(4, 0.5), labels) == pytest.approx(0.25)   # uninformative
    assert brier(1 - labels, labels) == 1.0                  # perfectly wrong


def test_accuracy_threshold():
    probs = np.array([0.9, 0.6, 0.4, 0.1])
    labels = np.array([1.0, 0.0, 1.0, 0.0])
    # At 0.5 the model calls 0.6 a yes (wrong) and 0.4 a no (wrong): 2 of 4.
    assert accuracy(probs, labels) == pytest.approx(0.5)
    # At 0.7 only 0.9 is a yes, which fixes the 0.6 case but not the 0.4 one.
    assert accuracy(probs, labels, threshold=0.7) == pytest.approx(0.75)


def test_reliability_table_decomposes_the_ece_it_is_printed_beside():
    """The table and the number must come from the same bucketing."""
    rng = np.random.default_rng(1)
    probs = rng.random(300)
    labels = (rng.random(300) < probs).astype(float)
    table = reliability_table(probs, labels, n_bins=5)
    # Rows read "0.50 - 0.60    n   said  actual  gap", so the count is field 3.
    counted = sum(int(line.split()[3]) for line in table.splitlines()[1:])
    assert counted == len(probs), f"buckets dropped rows:\n{table}"


# --------------------------------------------------------------------------
# Platt scaling
# --------------------------------------------------------------------------

def test_platt_recovers_a_known_distortion():
    rng = np.random.default_rng(2)
    gaps = rng.normal(0, 2, size=4000)
    labels = (rng.random(4000) < _sigmoid(0.8 * gaps - 1.5)).astype(float)
    a, b = fit_platt(gaps, labels)
    assert a == pytest.approx(0.8, abs=0.12)
    assert b == pytest.approx(-1.5, abs=0.15)


def test_platt_does_not_diverge_on_separable_data():
    """Hard 0/1 targets on separable data drive plain logistic regression to
    infinite coefficients. Smoothed targets are what keep this finite, and a
    runaway fit turns every probability into a hard 0 or 1."""
    gaps = np.concatenate([np.full(50, -5.0), np.full(50, 5.0)])
    labels = np.concatenate([np.zeros(50), np.ones(50)])
    a, b = fit_platt(gaps, labels)
    assert np.isfinite(a) and np.isfinite(b)
    assert abs(a) < 100, f"coefficient ran away: {a}"
    probs = _sigmoid(a * gaps + b)
    assert probs.max() < 1.0 and probs.min() > 0.0


def test_platt_improves_ece_without_touching_auc():
    """The whole claim of the calibration step, as a property."""
    rng = np.random.default_rng(3)
    gaps = rng.normal(0, 2, size=2000)
    labels = (rng.random(2000) < _sigmoid(gaps)).astype(float)
    skewed = 3.0 * gaps + 4.0        # same ranking, wrong scale

    a, b = fit_platt(skewed, labels)
    raw, fixed = _sigmoid(skewed), _sigmoid(a * skewed + b)

    assert ece(fixed, labels) < ece(raw, labels) / 2
    assert auc(fixed, labels) == pytest.approx(auc(raw, labels))
