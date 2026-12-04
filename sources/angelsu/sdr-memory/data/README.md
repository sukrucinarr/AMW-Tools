# Data Format

The experiments and benchmarks expect data in JSONL format (one JSON object per
line).

## Cue/Target Pairs (experiments)

Used by `experiment_01.py` through `experiment_05_reconstruction.py`.

Each line should have at minimum:

```json
{"cue": "What caused the outage last Tuesday?", "target": "DNS resolution timeout was the root cause of the production outage on Tuesday."}
```

Optional fields:

- `session_id` (str): grouping identifier
- `timestamp` (str): ISO 8601 timestamp
- `project` (str): project or domain tag

Split your data into three files:

- `samples_train.jsonl` — training split
- `samples_val.jsonl` — validation split
- `samples_test.jsonl` — test split

## Fact Pairs (benchmarks)

Used by `vector_duel.py`.

```json
{"fact_text": "The database connection pool was exhausted after a traffic spike at 3am UTC."}
```

The benchmark creates noisy queries from the fact text automatically.

## Notes

- Text should be reasonably long (>20 characters) for meaningful SDR encoding.
- Both English and Spanish text work — trigram hashing is language-agnostic.
- Database files (`*.db`) and raw JSONL data are excluded from version control
  via `.gitignore`.
