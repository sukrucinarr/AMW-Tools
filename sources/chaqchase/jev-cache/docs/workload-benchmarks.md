# Measuring token savings

The chronological benchmark runs the actual cache engine against five authored workloads: exact repeats, paraphrases, long answers, unique requests, and changing freshness/user scopes. It compares no cache, exact only, embedding-only (cosine ≥0.85), and Jev-verified reuse. Each strategy starts empty with a five-minute TTL and up to three candidates.

## Run

```sh
# Offline simulation; no paid calls or measured provider overhead
pnpm jev-cache bench-workload --advanced --out bench/results/local-offline.json

# Live embedding and Jev usage; recorded upstream answers
pnpm jev-cache bench-workload --advanced --threshold .5 --live \
  --max-requests 400 --requests 24 --config jev-cache.config.json \
  --out bench/results/local-workloads.json
```

Use `--threshold .99` to evaluate the default threshold. JSON and a Markdown report are written together. The budget counts attempted provider calls; exhaustion fails the run. Upstream generation is never called. Lookup timeout is 1.5 seconds, and fallbacks remain in the results.

## Evaluated profile

`--advanced` enables these controls for the benchmark. Configure them explicitly for the proxy; they are disabled by default.

| Setting                              | Value | Purpose                                                                           |
| ------------------------------------ | ----: | --------------------------------------------------------------------------------- |
| `policy.directCandidateLimit`        |     3 | Skip embeddings when the entire compatible partition fits the candidate batch     |
| `policy.decisionCacheSize`           |  1000 | Reuse decisions for identical incoming requests while source entries remain valid |
| `policy.minSemanticCompletionTokens` |   128 | Keep short or unknown-usage answers on the exact-only path                        |
| `policy.rejectNumericChanges`        |  true | Reject changed numeric sequences before verification                              |
| `jev.shareAnswerText`                |  true | Encode repeated answer text of at least 1,024 characters as exact references      |

Complete histories, answer content, and ordering are preserved. Shared prefixes are sent once; references are used only when they shorten the payload. Expanded context must still fit the semantic budget. Matching numbers never authorize reuse. Decision memos recheck source content, scope, expiry, and invalidation; they neither extend TTL nor create response entries.

Larger partitions use vector retrieval, including bounded embedding of unindexed entries. This can incur overhead. The output-length gate is a heuristic, not a profitability guarantee. Decision memos are local to each engine instance.

## Results and accounting

The [evaluated run](../bench/results/workloads.json.md) used **31,836 total tokens** against **61,158 without caching**: **47.9% net savings**. Exact-only used 32,640. JevCache served 51/120 requests, including 12 semantic hits, with zero observed incorrect hits or fallbacks. The [default-threshold run](../bench/results/workloads-default-threshold.json.md) saved 26.4% with the same controls. Unique and freshness-heavy workloads saved zero tokens.

```text
net tokens avoided = upstream tokens avoided − embedding tokens − Jev input/output tokens
net savings % = sum(net tokens avoided) / sum(no-cache tokens) × 100
```

Upstream counts use `o200k_base` on message JSON and authored answer text, excluding provider chat framing. Live overhead comes from `text-embedding-3-small` and `jev-1.13.0` usage fields. Missing usage makes net estimates unavailable; it is never treated as free. Percentages are weighted by token counts, not averaged across workloads.

Gross savings can include incorrect hits. `qualityAdjustedNetAvoidedTokens` charges a full corrective upstream response per false hit, without estimating downstream harm. Recall depends on each strategy's current cache. Lookup latency excludes actual upstream generation; the serial suite makes no throughput claim. Output-length sensitivity holds decisions and overhead fixed and is an arithmetic illustration only.

For dollar estimates, supply `--prices prices.json` with your nonnegative USD-per-million-token rates for `upstreamInput`, `upstreamOutput`, `embeddingInput`, `jevInput`, and `jevOutput`. Without prices, dollar savings remain unavailable.

## Correctness and scope

Labels describe whether the stored answer applies, independently of generated-answer agreement. These workloads were used in development, including selection of the output-length gate; they are not held-out performance evidence. The experimental 0.5 threshold was selected on eight tuning pairs and passed 18 separate test pairs (four reusable, 14 non-reusable). See [calibration results](../bench/results/compact-calibration.json).

Additional [short-procedure checks](../bench/results/shared-text-challenge.json) cover 36 regression cases (12 reusable, 24 non-reusable). The [long-document checks](../bench/results/shared-text-long-challenge.json) cover 12 cases (four reusable, eight non-reusable), authored before evaluation and excluded from threshold selection. Both recorded zero incorrect hits or fallbacks at 0.5. These small authored sets cannot establish production error bounds.

Run challenge checks with `jev.shareAnswerText: true` in your configuration:

```sh
pnpm jev-cache bench-challenge --live --threshold .5 --max-requests 36 \
  --config jev-cache.config.json --out bench/results/local-short-challenge.json
pnpm jev-cache bench-challenge --long --live --threshold .5 --max-requests 12 \
  --config jev-cache.config.json --out bench/results/local-long-challenge.json
```

Each case starts empty and tests one authored answer. Numeric rejections make no verifier call. Challenge reports include dataset hashes and applicability results, not savings estimates. For deployment, evaluate representative chronological traffic with independent labels, real usage, and application freshness policies; see [evaluation](evaluation.md).

## Figures

Generate PNG and SVG charts from the committed workload report:

```sh
python -m pip install matplotlib==3.10.8
python scripts/plot-benchmarks.py
```

Outputs are in [`docs/benchmarks`](benchmarks). All strategies and workloads remain visible, including incorrect embedding-only reuse and workloads with no savings.
