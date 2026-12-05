"""Reduce per-sample run records to the per-problem counts released in `results/`.

Evaluation writes one JSON line per generation, including the generated text. Across the
study those files total roughly 15 GB, which is impractical to distribute and unnecessary:
every quantity in the paper is a function of per-(checkpoint, method, mode, problem)
counts, so that is what `results/` holds. `ledger.records.read_records` expands a compact
row back into the per-sample records the analysis modules expect, and the expansion is
lossless for every statistic reported, since order within a problem enters none of them.

    python scripts/compact_records.py --runs-dir /path/to/runs

Two things are dropped deliberately rather than for size: the generated text (it is the
bulk of the file, and re-grading is the only analysis that needs it) and the hosted
service's training-job URIs, which are account-scoped handles rather than data. The
adapter label a checkpoint was sampled from is kept.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

# The head fields all precede `raw_output` on the line and the tail fields all follow it,
# so two bounded regexes over the ends of a line are both correct and ~40x faster than
# json.loads over a record whose text field dominates its length. Any line either regex
# fails on falls back to a full parse, so an unusual record cannot be silently dropped.
HEAD = re.compile(
    r'"method":\s*"([^"]*)".*?"checkpoint_t":\s*(\d+).*?"problem_id":\s*"([^"]+)"'
    r'.*?"mode":\s*"(\w+)".*?"correct":\s*(true|false)'
)
TAIL = re.compile(
    r'"prompt_tokens":\s*(\d+),\s*"completion_tokens":\s*(\d+),\s*"cost_usd":\s*'
    r'([-\d.eE+]+),\s*"backend":\s*"([^"]*)",\s*"temperature":\s*[-\d.eE+]+,\s*'
    r'"truncated":\s*(true|false)'
)
# tinker://<uuid>:train:0/sampler_weights/<label> -- the label is informative, the job is not.
ADAPTER = re.compile(r"tinker://[^/]+/sampler_weights/(.+)$")
WEIGHTS = re.compile(r"tinker://[^/]+/weights/(.+)$")

HEAD_BYTES = 900
TAIL_BYTES = 500


def _normalise_backend(backend: str, model: str | None) -> tuple[str, str | None]:
    """(backend, adapter) with the training-job URI replaced by the model it adapts."""
    match = ADAPTER.search(backend)
    if match is None:
        return backend, None
    prefix = backend.split(":", 1)[0]
    return f"{prefix}:{model or 'unknown'}", match.group(1)


def _parse(line: str) -> tuple | None:
    head = HEAD.search(line[:HEAD_BYTES])
    tail = None
    for tail in TAIL.finditer(line[-TAIL_BYTES:]):
        pass
    if head is None or tail is None:
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            return None
        return (r["method"], r["checkpoint_t"], r["problem_id"], r["mode"], bool(r["correct"]),
                r.get("prompt_tokens", 0), r.get("completion_tokens", 0),
                float(r.get("cost_usd", 0.0)), r.get("backend", ""), bool(r.get("truncated")))
    method, t, pid, mode, correct = head.groups()
    prompt, completion, cost, backend, truncated = tail.groups()
    return (method, int(t), pid, mode, correct == "true",
            int(prompt), int(completion), float(cost), backend, truncated == "true")


# Runs that wrote no audit record and sampled every checkpoint through an adapter, so the
# backbone appears nowhere in their records. Profiling runs name it in the run id; the rest
# are on the study's workhorse backbone.
RUN_MODEL = {
    "profile-math500-Llama-3.2-3B-n200k8": "meta-llama/Llama-3.2-3B",
    "profile-math500-Qwen3.5-4B-n200k8": "Qwen/Qwen3.5-4B",
    "profile-math500-gpt-oss-20b-n200k8": "openai/gpt-oss-20b",
}
DEFAULT_MODEL = "Qwen/Qwen3-8B"


def run_model(run_dir: Path) -> str | None:
    """The backbone this run evaluated, from its audit record if it wrote one."""
    audit = run_dir / "audit.json"
    if audit.exists():
        payload = json.loads(audit.read_text())
        model = payload.get("model") or (payload.get("eval_config") or {}).get("model")
        if model:
            return model
    return RUN_MODEL.get(run_dir.name)


def compact_run(path: Path, model: str | None) -> tuple[list[dict], set[str]]:
    """Aggregate one records.jsonl into per-(checkpoint, method, mode, problem) rows."""
    #                      n  correct  truncated  prompt  completion  cost
    counts: dict[tuple, list] = defaultdict(lambda: [0, 0, 0, 0, 0, 0.0])
    backends: dict[tuple, str] = {}
    bad = 0
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if not line.strip():
                continue
            parsed = _parse(line)
            if parsed is None:
                bad += 1
                continue
            method, t, pid, mode, correct, prompt, completion, cost, backend, truncated = parsed
            key = (t, method, mode, pid)
            entry = counts[key]
            entry[0] += 1
            entry[1] += correct
            entry[2] += truncated
            entry[3] += prompt
            entry[4] += completion
            entry[5] += cost
            backends[key] = backend
    if bad:
        print(f"    warning: {bad} unparseable lines in {path}")
    # A run that wrote no audit record still names its backbone on any checkpoint sampled
    # without an adapter, which is how the probe and second-backbone runs identify theirs.
    if model is None:
        plain = [b for b in backends.values() if "tinker://" not in b and ":" in b]
        model = max(set(plain), key=plain.count).split(":", 1)[1] if plain else DEFAULT_MODEL
    rows = []
    for key in sorted(counts, key=lambda k: (k[0], k[1], k[2], k[3])):
        t, method, mode, pid = key
        n, correct, truncated, prompt, completion, cost = counts[key]
        backend, adapter = _normalise_backend(backends[key], model)
        row = {
            "t": t, "method": method, "mode": mode, "problem_id": pid,
            "n": n, "correct": correct, "truncated": truncated,
            "prompt_tokens": prompt, "completion_tokens": completion,
            "cost_usd": round(cost, 8), "backend": backend,
        }
        if adapter:
            row["adapter"] = adapter
        rows.append(row)
    models = {r["backend"] for r in rows}
    return rows, models


def sanitise_json(payload):
    """Strip training-job URIs from a run's metadata, keeping the adapter labels."""
    if isinstance(payload, dict):
        return {k: sanitise_json(v) for k, v in payload.items()}
    if isinstance(payload, list):
        return [sanitise_json(v) for v in payload]
    if isinstance(payload, str):
        for pattern in (ADAPTER, WEIGHTS):
            match = pattern.search(payload)
            if match:
                return match.group(1)
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs-dir", type=Path, required=True,
                        help="directory of per-sample runs (<id>/records.jsonl)")
    parser.add_argument("--out", type=Path, default=REPO / "results")
    parser.add_argument("--run", action="append", default=None,
                        help="restrict to one run id; repeatable")
    args = parser.parse_args()

    run_dirs = sorted(p.parent for p in args.runs_dir.glob("*/records.jsonl"))
    if args.run:
        wanted = set(args.run)
        run_dirs = [d for d in run_dirs if d.name in wanted]

    index = []
    for run_dir in run_dirs:
        model = run_model(run_dir)
        rows, models = compact_run(run_dir / "records.jsonl", model)
        out_dir = args.out / run_dir.name
        out_dir.mkdir(parents=True, exist_ok=True)
        with (out_dir / "records.jsonl").open("w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        # Small per-run metadata the analysis reads: configuration, per-round training
        # statistics, and the reduced counts two policy-gradient seeds wrote in place of
        # an audit record. All are sanitised of job URIs.
        for name in ("audit.json", "reduced.json", "collateral.json"):
            source = run_dir / name
            if source.exists():
                (out_dir / name).write_text(
                    json.dumps(sanitise_json(json.loads(source.read_text())), indent=2),
                    encoding="utf-8")
        index.append(run_dir.name)
        print(f"  {run_dir.name}: {len(rows)} rows, {sum(r['n'] for r in rows)} samples")

    # Built by scanning the output directory rather than the runs just processed, so that
    # reducing a single run does not truncate the index of everything else.
    write_index(args.out)
    print(f"reduced {len(index)} runs into {args.out}")


def write_index(out: Path) -> None:
    """A one-line-per-run summary of what `results/` contains."""
    index = []
    for path in sorted(out.glob("*/records.jsonl")):
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()]
        index.append({
            "run": path.parent.name,
            "models": sorted({r["backend"] for r in rows}),
            "methods": sorted({r["method"] for r in rows}),
            "problems": len({r["problem_id"] for r in rows}),
            "checkpoints": len({r["t"] for r in rows}),
            "rows": len(rows),
            "samples": sum(r["n"] for r in rows),
        })
    (out / "run_index.json").write_text(json.dumps(index, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
