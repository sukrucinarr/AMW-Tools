"""Append-only sample records — the sole primary artifact of every run.

Design rule: nothing is computed inline during evaluation.
Every sample drawn from every model at every checkpoint is appended here as one JSON
line, and *all* downstream quantities — the transition ledger, CLR, Expansion Rate, the
no-op noise floor — are derived post-hoc from these records. This keeps the analysis
reproducible from stored data even though sampling itself is not deterministic, and it
is the artifact we release.

The released files in `results/` are these records reduced to per-problem counts (see
`scripts/compact_records.py`): the per-sample files carry the generated text and total
roughly 15 GB. `read_records` accepts either form, expanding a count row back into the
samples it summarises, so nothing downstream distinguishes the two.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Iterator

SCHEMA_VERSION = 1

# Sampling modes. The ledger is computed twice, once per mode:
#   SAMPLED — k samples at temperature > 0, giving a per-problem solve rate estimate.
#   GREEDY  — a single temperature-0 sample, giving the conservative binary view.
MODE_SAMPLED = "sampled"
MODE_GREEDY = "greedy"


@dataclass(slots=True)
class SampleRecord:
    """One model sample on one problem at one checkpoint."""

    run_id: str
    method: str  # "star", "ttrl", "noop", "distill", ...
    checkpoint_t: int  # 0 = base model, before any evolution step
    problem_id: str  # stable across runs; see data/subsets/*.json
    sample_idx: int
    mode: str  # MODE_SAMPLED | MODE_GREEDY
    correct: bool
    extracted_answer: str | None = None
    raw_output: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    backend: str = ""  # e.g. "tinker:Qwen/Qwen3-8B" or "local_vllm:Qwen/Qwen3-0.6B"
    temperature: float = 0.0
    truncated: bool = False  # hit max_tokens; logged per the cost-control decision
    schema_version: int = SCHEMA_VERSION
    ts: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def __post_init__(self) -> None:
        if self.mode not in (MODE_SAMPLED, MODE_GREEDY):
            raise ValueError(f"unknown mode: {self.mode!r}")
        if self.checkpoint_t < 0:
            raise ValueError(f"checkpoint_t must be >= 0, got {self.checkpoint_t}")


class RecordWriter:
    """Append-only JSONL writer with a flush per batch.

    Opened in append mode so an interrupted run resumes without losing prior samples —
    long pass@k sweeps are the expensive thing here and must never be re-run because of
    a crash partway through.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = self.path.open("a", encoding="utf-8")

    def write(self, record: SampleRecord) -> None:
        self._fh.write(json.dumps(asdict(record), ensure_ascii=False) + "\n")

    def write_many(self, records: Iterable[SampleRecord]) -> None:
        for record in records:
            self.write(record)
        self._fh.flush()

    def close(self) -> None:
        self._fh.flush()
        self._fh.close()

    def __enter__(self) -> RecordWriter:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


# A released row carries counts rather than one line per generation; these are the keys
# that identify it. `t` is `checkpoint_t` and `n` the number of samples the row covers.
COMPACT_KEYS = {"t", "mode", "problem_id", "n", "correct"}


def _expand_compact(row: dict, run_id: str) -> Iterator["SampleRecord"]:
    """Reconstruct per-sample records from a per-problem count row.

    Correctness is reconstructed as `correct` successes followed by failures, and tokens
    and cost are divided across the samples with the remainder given to the first, so
    per-run totals are exact. Order within a problem carries no information in any
    analysis here --- every one of them reduces to the per-problem count --- so this is
    lossless for reproduction. What it cannot reconstruct is the generated text, which
    matters only if you intend to re-grade with a different verifier.
    """
    n = row["n"]
    correct, truncated = row.get("correct", 0), row.get("truncated", 0)
    prompt, completion = row.get("prompt_tokens", 0), row.get("completion_tokens", 0)
    cost = row.get("cost_usd", 0.0)
    for i in range(n):
        yield SampleRecord(
            run_id=run_id,
            method=row.get("method") or run_id.split("-")[0],
            checkpoint_t=row["t"],
            problem_id=row["problem_id"],
            sample_idx=i,
            mode=row["mode"],
            correct=i < correct,
            prompt_tokens=prompt // n + (i < prompt % n),
            completion_tokens=completion // n + (i < completion % n),
            cost_usd=cost / n,
            backend=row.get("backend", ""),
            truncated=i < truncated,
        )


def read_records(path: str | Path) -> Iterator[SampleRecord]:
    """Stream records back, in either the per-sample or the per-problem-count format.

    Skips blank lines; raises on malformed JSON.

    A truncated final line (crash mid-write) is tolerated and dropped, since the
    writer appends whole lines and only the last one can be partial.
    """
    path = Path(path)
    with path.open("r", encoding="utf-8") as fh:
        lines = fh.readlines()
    for i, line in enumerate(lines):
        line = line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            if i == len(lines) - 1:
                break  # partial trailing write from an interrupted run
            raise
        payload.pop("schema_version", None)
        payload.pop("ts", None)
        if COMPACT_KEYS <= payload.keys():
            yield from _expand_compact(payload, path.parent.name)
        else:
            yield SampleRecord(**payload)


def write_json_atomic(path: str | Path, payload: object) -> None:
    """Write a manifest / cost summary without risking a half-written file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False, default=str)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
