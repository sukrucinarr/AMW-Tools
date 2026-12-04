# Custom-task example: messy CSV/JSON record extraction

A worked example of plugging a custom task into Ratchet without
modifying any in-tree code.

The task: given a JSON record with messy schemas (varying case,
fallback fields, nesting, value types), write a Python function that
extracts the billing zip. Easy records get solved zero-shot; messy
ones cluster into failure patterns the Synthesizer turns into skills.

## Run

```bash
python examples/custom_task/run.py --rounds 5
```

Inspect the result:

```bash
RUN=$(ls -td results/csv_extract/csv_extract_r* | head -1)
skillevo --db "$RUN" skill list      # skills the Synthesizer authored
cat "$RUN/loop.json"                  # per-round pass@1 trajectory
```

By default `run.py` uses `subset.json` (eval pins the hard cases).
Override with `--n-train N --n-eval M` for a random split or
`--subset path/to/file.json` for your own.

## Files

| file | role |
|---|---|
| `tasks.json` | 12 tasks: each with a `record` dict and an `expected` zip string |
| `subset.json` | hand-curated train (8) / eval (4) ID split |
| `adapter.py` | `CsvExtractAdapter` — `load` + `run` + `pack_cli_kwargs`, registers as suite `csv_extract` |
| `run.py` | sets `SKILLEVO_ADAPTERS=adapter.py`, dispatches to `scripts/run_skill_loop.py csv_extract …` |

## Adapt for your own task

| swap | for |
|---|---|
| `tasks.json` reader | your dataset loader (HF, CSV, DB) — yield the same `{id, description, tags, triggers, inputs}` shape |
| `_grade_code` | your grader — return `(passed: bool, error: str)` |
| code-gen prompt (default) | new template in `skillevo/llm/prompts.py` + solver branch, if your task isn't code-gen |
| empty `pack_cli_kwargs` | forward custom CLI flags into `load`/`run` |

## Caveats

- The grader uses unsandboxed `exec()` for brevity. **Use a subprocess
  / Docker / language sandbox in production** (see `evaluator/datasets/mbpp.py`).
- 12 tasks is enough to *show* the loop; for real conclusions, scale
  to 30+ so the Synthesizer's `≥ 3 cluster members` floor reliably fires.
- `run.py` disables early-stop (`--min-rounds 5 --min-delta 0.0`) so a
  4-task eval doesn't short-circuit before any skills exist. Matches
  the paper experiments (`scripts/run_ablations.py`).
