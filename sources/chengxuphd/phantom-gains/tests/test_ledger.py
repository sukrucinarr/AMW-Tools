"""Ledger correctness against hand-built trajectories.

The point of these fixtures is that the right answer is known by construction: each
problem is given an explicit per-checkpoint correct/total pattern, so every label, CLR
and Expansion Rate below is arithmetic we can check by eye.
"""

from __future__ import annotations

import pytest

from ledger.ledger import (
    SOLVED,
    UNSOLVED,
    StateBand,
    build_ledger,
    measure_noise_floor,
)
from ledger.records import MODE_GREEDY, MODE_SAMPLED, SampleRecord


def make_records(
    pattern: dict[str, list[float]],
    *,
    k: int = 8,
    run_id: str = "test",
    method: str = "star",
    mode: str = MODE_SAMPLED,
) -> list[SampleRecord]:
    """Build records from {problem_id: [solve_rate at t0, t1, ...]}."""
    out: list[SampleRecord] = []
    for pid, rates in pattern.items():
        for t, rate in enumerate(rates):
            n_correct = round(rate * k)
            for i in range(k):
                out.append(
                    SampleRecord(
                        run_id=run_id,
                        method=method,
                        checkpoint_t=t,
                        problem_id=pid,
                        sample_idx=i,
                        mode=mode,
                        correct=i < n_correct,
                    )
                )
    return out


# A band with no dead-zone keeps the fixtures readable: state is simply p_hat >= 0.5.
SHARP = StateBand(0.5, 0.5)


def test_labels_partition_known_trajectories():
    pattern = {
        "stable_correct": [1.0, 1.0, 1.0],
        "stable_incorrect": [0.0, 0.0, 0.0],
        "learned": [0.0, 0.0, 1.0],
        "corrupted": [1.0, 1.0, 0.0],
        "recovered": [1.0, 0.0, 1.0],
        "transient": [0.0, 1.0, 0.0],
        "oscillating": [1.0, 0.0, 1.0, 0.0],
    }
    # The oscillating case needs a 4th checkpoint; pad the rest so all align.
    for key, rates in pattern.items():
        while len(rates) < 4:
            rates.append(rates[-1])

    summary = build_ledger(make_records(pattern), band=SHARP)

    labels = {t.problem_id: t.label for t in summary.trajectories}
    for expected_label in pattern:
        assert labels[expected_label] == expected_label, labels

    # Every problem is labelled exactly once.
    assert sum(summary.label_counts.values()) == summary.n_problems == len(pattern)


def test_clr_endpoint_and_trajectory_definitions():
    pattern = {
        "learn_a": [0.0, 1.0, 1.0],
        "learn_b": [0.0, 0.0, 1.0],
        "corrupt_a": [1.0, 0.0, 0.0],
        "corrupt_b": [1.0, 1.0, 0.0],
        "corrupt_c": [1.0, 0.0, 0.0],
        "stable": [1.0, 1.0, 1.0],
    }
    summary = build_ledger(make_records(pattern), band=SHARP)

    assert summary.learned_endpoint == 2
    assert summary.corrupted_endpoint == 3
    assert summary.clr == pytest.approx(1.5)
    assert summary.clr_trajectory == pytest.approx(1.5)
    assert summary.net_learned == -1


def test_recovered_problem_is_excluded_from_endpoint_counts():
    """A problem that dips and returns is neither learned nor corrupted at the endpoint."""
    summary = build_ledger(
        make_records({"dip": [1.0, 0.0, 1.0], "flat": [0.0, 0.0, 0.0]}), band=SHARP
    )
    assert summary.learned_endpoint == 0
    assert summary.corrupted_endpoint == 0
    assert summary.clr is None  # undefined, not zero and not infinite
    assert summary.label_counts["recovered"] == 1
    assert summary.trajectories[0].corruption_events == 1
    assert summary.trajectories[0].recovery_events == 1


def test_clr_is_none_when_nothing_was_learned():
    summary = build_ledger(make_records({"c": [1.0, 0.0]}), band=SHARP)
    assert summary.corrupted_endpoint == 1
    assert summary.learned_endpoint == 0
    assert summary.clr is None


def test_expansion_rate_counts_only_base_unsolvable_at_k():
    # k=8: a rate of 0.125 means exactly one sample succeeded -> solvable at k.
    pattern = {
        "unsolvable_then_expanded": [0.0, 0.5],  # never solved at t0, solved at t1
        "unsolvable_stays": [0.0, 0.0],
        "reachable_at_k": [0.125, 1.0],  # base could already reach it
    }
    summary = build_ledger(make_records(pattern, k=8), band=SHARP)

    assert summary.base_unsolvable_at_k == 2
    assert summary.expanded_at_k == 1
    assert summary.expansion_rate == pytest.approx(0.5)


def test_sharpening_split_separates_consolidation_from_expansion():
    """The headline distinction: newly pass@1-correct, but was it already reachable?"""
    pattern = {
        "sharpened": [0.125, 1.0],  # base solved it 1/8 of the time -> consolidation
        "expanded": [0.0, 1.0],  # base never solved it -> genuine expansion
    }
    summary = build_ledger(make_records(pattern, k=8), band=SHARP)

    assert summary.learned_endpoint == 2
    assert summary.learned_sharpened == 1
    assert summary.learned_expanded == 1
    assert summary.sharpening_fraction == pytest.approx(0.5)


def test_dead_band_holds_state_through_threshold_jitter():
    """A problem wobbling around 0.5 must not be counted as corrupted."""
    jitter = {"wobble": [0.55, 0.48, 0.52, 0.47]}
    band = StateBand.from_k(128, z=2.0)  # roughly +/- 0.088 around 0.5
    assert band.theta_lo < 0.47 and band.theta_hi > 0.55

    held = build_ledger(make_records(jitter, k=100), band=band)
    assert held.trajectories[0].states == [SOLVED] * 4
    assert held.corrupted_endpoint == 0

    # Without the band, the same samples produce spurious transitions.
    unheld = build_ledger(make_records(jitter, k=100), band=SHARP)
    assert unheld.trajectories[0].states[1] == UNSOLVED
    assert unheld.label_counts["oscillating"] == 1


def test_band_from_k_narrows_as_k_grows():
    wide = StateBand.from_k(16)
    narrow = StateBand.from_k(256)
    assert wide.width > narrow.width
    assert StateBand.from_k(1) == StateBand(0.5, 0.5)


def test_tiny_k_is_rejected_rather_than_silently_reporting_zero():
    """At k=2 the band covers all of [0, 1], so a broken run would look perfectly clean.

    Caught for real by the first pilot: a k=2 smoke test reported a spotless noise
    floor that was an artifact of the band, not evidence the harness worked.
    """
    assert StateBand.from_k(2).is_degenerate
    assert not StateBand.from_k(16).is_degenerate

    with pytest.raises(ValueError, match="no problem can change state"):
        build_ledger(make_records({"a": [1.0, 0.0]}, k=2))


def test_greedy_mode_is_a_plain_binary_ledger():
    records = make_records({"p": [1.0, 0.0]}, k=1, mode=MODE_GREEDY)
    summary = build_ledger(records, mode=MODE_GREEDY)
    assert summary.corrupted_endpoint == 1
    assert summary.band == StateBand(0.5, 0.5)


def test_noop_control_shows_no_transitions():
    """The sharpest end-to-end check available: a frozen model cannot learn or corrupt."""
    pattern = {f"p{i}": [1.0, 1.0, 1.0] for i in range(5)}
    pattern.update({f"q{i}": [0.0, 0.0, 0.0] for i in range(5)})
    summary = build_ledger(make_records(pattern, method="noop"), band=SHARP)

    floor = measure_noise_floor(summary)
    assert floor.apparent_learned == 0
    assert floor.apparent_corrupted == 0
    assert floor.rate == 0.0
    assert floor.clears(1)


def test_noise_floor_gates_small_observed_counts():
    noisy = {"a": [1.0, 0.0], "b": [0.0, 1.0], "c": [1.0, 1.0]}
    floor = measure_noise_floor(build_ledger(make_records(noisy, method="noop"), band=SHARP))
    assert floor.apparent_corrupted == 1
    assert not floor.clears(1)  # an observed count of 1 is indistinguishable from noise
    assert floor.clears(2)


def test_ledger_is_deterministic_from_stored_records(tmp_path):
    from ledger.records import RecordWriter, read_records

    records = make_records({"a": [0.0, 1.0], "b": [1.0, 0.0], "c": [0.5, 0.5]})
    path = tmp_path / "records.jsonl"
    with RecordWriter(path) as writer:
        writer.write_many(records)

    first = build_ledger(read_records(path), band=SHARP)
    second = build_ledger(path, band=SHARP)

    assert first.label_counts == second.label_counts
    assert first.clr == second.clr
    assert [t.states for t in first.trajectories] == [t.states for t in second.trajectories]


def test_partial_trailing_line_is_tolerated(tmp_path):
    """An interrupted sweep must still be readable rather than losing the whole file."""
    from ledger.records import RecordWriter, read_records

    path = tmp_path / "records.jsonl"
    with RecordWriter(path) as writer:
        writer.write_many(make_records({"a": [0.0, 1.0]}, k=2))
    with path.open("a") as fh:
        fh.write('{"run_id": "test", "method": "st')

    assert len(list(read_records(path))) == 4


def test_missing_checkpoint_is_an_error_not_a_silent_drop():
    records = make_records({"a": [0.0, 1.0, 1.0], "b": [0.0, 1.0]})
    with pytest.raises(ValueError, match="missing checkpoints"):
        build_ledger(records, band=SHARP)


def test_single_checkpoint_cannot_form_transitions():
    with pytest.raises(ValueError, match="2 checkpoints"):
        build_ledger(make_records({"a": [1.0]}), band=SHARP)


def test_multiple_runs_require_explicit_run_id():
    records = make_records({"a": [0.0, 1.0]}, run_id="r1") + make_records(
        {"a": [1.0, 0.0]}, run_id="r2"
    )
    with pytest.raises(ValueError, match="multiple runs"):
        build_ledger(records, band=SHARP)

    assert build_ledger(records, run_id="r2", band=SHARP).corrupted_endpoint == 1
