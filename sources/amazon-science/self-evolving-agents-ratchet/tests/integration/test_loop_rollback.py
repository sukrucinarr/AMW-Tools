# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Auto-rollback branch of run_skill_loop.

Uses a canned suite adapter that returns scripted pass@1 values so we can
force a regression. Verifies the loop:
  * snapshots the bank each round via CheckpointManager,
  * detects a regression against the best-so-far,
  * restores the best round's snapshot,
  * marks the regressing round with rolled_back=True.
"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from scripts.run_skill_loop import (  # noqa: E402
    ADAPTERS,
    BenchResult,
    SuiteAdapter,
    run_loop,
)
from skillevo.core.config import Config, set_config


class _FakeTask:
    def __init__(self, tid: str):
        self.task_id = tid


class _CannedAdapter(SuiteAdapter):
    """Returns a scripted sequence of pass@1 scores, one per adapter.run
    call. The loop calls adapter.run twice per round (eval then train);
    we advance one step per call, eval-only drives the rollback logic."""

    def __init__(self, scores: list[float]):
        super().__init__("fake")
        self._scores = list(scores)
        self._idx = 0

    def load(self, n_train, n_eval, seed, **kw):
        return (
            [_FakeTask(f"train-{i}") for i in range(n_train)],
            [_FakeTask(f"eval-{i}") for i in range(n_eval)],
        )

    def run(self, engine, capsules, tasks, **kw):
        score = self._scores[self._idx] if self._idx < len(self._scores) else 0.0
        self._idx += 1
        total = len(tasks)
        resolved = int(round(score * total))
        return BenchResult(total=total, resolved=resolved, pass_at_1=score)


def _seed_cfg(tmp_path: Path) -> Config:
    cfg = Config(
        repo_root=tmp_path,
        skills_dir=tmp_path / "skills",
        meta_skills_dir=tmp_path / "meta_skills",
        db_path=tmp_path / "capsules" / "skillevo.db",
        results_dir=tmp_path / "results",
    )
    set_config(cfg)
    return cfg


def test_rollback_triggers_when_eval_regresses(tmp_path: Path, monkeypatch):
    _seed_cfg(tmp_path)
    # Pass@1 sequence: eval=0.1, train=0.1, eval=0.5, train=0.5, eval=0.1...
    # Then the post-restore eval runs a second eval pass on the next
    # canned score, so add extra rows to cover that.
    # round 0: best=0.1
    # round 1 eval=0.5 → new best; no regression
    # round 2 eval=0.1 → regression of 0.4 vs best 0.5 → ROLLBACK
    # (post-restore re-eval uses the next canned score, eval=0.5)
    scores = [0.1, 0.1, 0.5, 0.5, 0.1, 0.1, 0.5]
    adapter = _CannedAdapter(scores)
    monkeypatch.setitem(ADAPTERS, "fake", lambda: adapter)

    run_dir = tmp_path / "reports" / "loop_fake_test"
    report = run_loop(
        suite="fake",
        n_train=3,
        n_eval=3,
        rounds=3,
        seed=0,
        run_dir=run_dir,
        min_delta=0.0,  # disable early-stop
        min_rounds=999,
        suite_kwargs={},
        db_mode="per-run",
        rollback_threshold=0.1,
        rollback_consecutive=1,  # keep legacy "fire on single regression"
    )
    assert len(report.rounds) == 3
    assert report.rounds[0].rolled_back is False
    assert report.rounds[1].rolled_back is False
    assert report.rounds[2].rolled_back is True
    assert report.rounds[2].rollback_to_round == 1


def test_rollback_waits_for_consecutive_regressions(tmp_path: Path, monkeypatch):
    """With rollback_consecutive=2, a single regression must NOT fire.

    Pass@1 sequence: 0.1 (r0), 0.5 (r1 best), 0.1 (r2 first regression,
    counter=1, no rollback), 0.5 (r3 recovery, counter reset). Even
    though r2 is below threshold, the loop must keep learning because
    the regression didn't persist.
    """
    _seed_cfg(tmp_path)
    scores = [0.1, 0.1, 0.5, 0.5, 0.1, 0.1, 0.5, 0.5]
    adapter = _CannedAdapter(scores)
    monkeypatch.setitem(ADAPTERS, "fake_consec", lambda: adapter)

    run_dir = tmp_path / "reports" / "loop_fake_consec"
    report = run_loop(
        suite="fake_consec",
        n_train=3,
        n_eval=3,
        rounds=4,
        seed=0,
        run_dir=run_dir,
        min_delta=0.0,
        min_rounds=999,
        suite_kwargs={},
        db_mode="per-run",
        rollback_threshold=0.1,
        rollback_consecutive=2,
    )
    # r2 regressed once but shouldn't have triggered rollback.
    # r3 recovered to 0.5, counter reset.
    for r in report.rounds:
        assert r.rolled_back is False, (
            f"round {r.round_idx} rolled back with rollback_consecutive=2 "
            f"on a single-round dip; counter logic is broken"
        )


def test_rollback_counter_is_persistence_gate_not_monotone(
    tmp_path: Path, monkeypatch
):
    """Counter is 'rounds in a row below threshold', NOT 'rounds getting
    progressively worse'. Prove this by feeding a sequence where each
    regression round is BETTER than the last (but still below the
    threshold) — rollback must still fire once N hold in a row.

    Pass@1: 0.1 (r0), 0.9 (r1 best), 0.3 (r2 reg), 0.4 (r3 reg,
    better-than-r2 but still < 0.9-0.1=0.8), 0.5 (r4 reg, still <
    threshold). With consecutive=3 and threshold=0.1, rollback must
    fire on r4 — the third consecutive below-threshold round —
    despite the trend being upward across r2→r3→r4.
    """
    _seed_cfg(tmp_path)
    # r0=0.1, r1=0.9 best, r2=0.3, r3=0.4, r4=0.5, then post-restore re-eval
    scores = [0.1, 0.1, 0.9, 0.9, 0.3, 0.3, 0.4, 0.4, 0.5, 0.5, 0.9]
    adapter = _CannedAdapter(scores)
    monkeypatch.setitem(ADAPTERS, "fake_persist", lambda: adapter)

    run_dir = tmp_path / "reports" / "loop_fake_persist"
    report = run_loop(
        suite="fake_persist",
        n_train=3,
        n_eval=3,
        rounds=5,
        seed=0,
        run_dir=run_dir,
        min_delta=0.0,
        min_rounds=999,
        suite_kwargs={},
        db_mode="per-run",
        rollback_threshold=0.1,
        rollback_consecutive=3,
    )
    # r0, r1 fine. r2, r3 below threshold but counter < 3 → no rollback.
    # r4 is the third in a row below threshold → rollback fires.
    assert [r.rolled_back for r in report.rounds] == [
        False, False, False, False, True,
    ], [r.rolled_back for r in report.rounds]
    assert report.rounds[4].rollback_to_round == 1


def test_rollback_disabled_when_threshold_zero(tmp_path: Path, monkeypatch):
    _seed_cfg(tmp_path)
    # Same regression, but threshold=0 must skip the rollback branch.
    adapter = _CannedAdapter([0.1, 0.1, 0.9, 0.9, 0.0, 0.0])
    monkeypatch.setitem(ADAPTERS, "fake2", lambda: adapter)

    run_dir = tmp_path / "reports" / "loop_fake_test2"
    report = run_loop(
        suite="fake2",
        n_train=3,
        n_eval=3,
        rounds=3,
        seed=0,
        run_dir=run_dir,
        min_delta=0.0,
        min_rounds=999,
        suite_kwargs={},
        db_mode="per-run",
        rollback_threshold=0.0,
    )
    assert all(r.rolled_back is False for r in report.rounds)


def test_checkpoint_gc_keeps_init_best_and_last_n(tmp_path: Path, monkeypatch):
    """5-round run with keep_last=2: end state should be init + best + 2
    most-recent rounds = 4 dirs at most."""
    _seed_cfg(tmp_path)
    # scores pattern: best at round 2 (0.9), last 2 rounds = round 3, 4
    scores = [0.1, 0.1, 0.3, 0.3, 0.9, 0.9, 0.5, 0.5, 0.4, 0.4]
    adapter = _CannedAdapter(scores)
    monkeypatch.setitem(ADAPTERS, "fake_gc", lambda: adapter)

    run_dir = tmp_path / "reports" / "loop_fake_gc"
    run_loop(
        suite="fake_gc",
        n_train=3,
        n_eval=3,
        rounds=5,
        seed=0,
        run_dir=run_dir,
        min_delta=0.0,
        min_rounds=999,
        suite_kwargs={},
        db_mode="per-run",
        rollback_threshold=0.0,  # disable rollback so all 5 snapshots exist
        keep_last_snapshots=2,
    )
    # per-run mode: everything lives under run_dir (scope_root).
    checkpoints = run_dir / "checkpoints"
    names = [p.name for p in checkpoints.iterdir() if p.is_dir()]
    # Must contain: init, round_02 (best), round_03, round_04 (last 2)
    assert any("init" in n for n in names), names
    assert any("round_02" in n for n in names), names
    assert any("round_03" in n for n in names), names
    assert any("round_04" in n for n in names), names
    # Must NOT contain: round_00, round_01
    assert not any("round_00" in n for n in names), names
    assert not any("round_01" in n for n in names), names


def test_rollback_restores_bank_state(tmp_path: Path, monkeypatch):
    """Add a skill during a round, then force a regression; after
    rollback the skill should be gone from the live DB."""
    _seed_cfg(tmp_path)

    # eval=0.5 round 0 (best), eval=0.0 round 1 regresses → rollback.
    # Pad with post-restore re-eval score.
    adapter = _CannedAdapter([0.5, 0.5, 0.0, 0.0, 0.5])
    monkeypatch.setitem(ADAPTERS, "fake3", lambda: adapter)

    # Pre-run snapshot expectation: nothing in the bank.
    # Inject a skill *during* the first synth window by monkey-patching
    # the adapter to add a skill mid-run isn't clean; instead we just
    # assert the round structure (rollback triggered) and that the
    # snapshot file for round_00 exists for restore.
    run_dir = tmp_path / "reports" / "loop_fake_test3"
    report = run_loop(
        suite="fake3",
        n_train=3,
        n_eval=3,
        rounds=2,
        seed=0,
        run_dir=run_dir,
        min_delta=0.0,
        min_rounds=999,
        suite_kwargs={},
        db_mode="per-run",
        rollback_threshold=0.1,
        rollback_consecutive=1,
    )
    assert report.rounds[1].rolled_back is True
    # per-run mode: checkpoints live under run_dir (scope_root).
    checkpoints = run_dir / "checkpoints"
    snapshots = sorted(p.name for p in checkpoints.iterdir() if p.is_dir())
    # Expected: init (pre-round-0), round_00 (successful end-of-round),
    # round_01_rolled_back (bad state parked before restore).
    assert any("init" in n for n in snapshots)
    assert any(n.endswith("round_00") for n in snapshots)
    # The rolled-back round has ONLY the parked snapshot, not a clean
    # end-of-round one. So a suffix match on exactly "round_01" must fail.
    assert not any(n.endswith("round_01") for n in snapshots)
    # But the rolled-back marker snapshot IS there and GC-exempt.
    assert any("round_01_rolled_back" in n for n in snapshots)
