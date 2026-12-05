# Evaluation methodology

The included 26-pair corpus is a development fixture set. Each pair includes a cached conversation, its actual stored answer, a new conversation, a human-authored reuse label, a category, and a fixed tuning/test split. Inspect and expand the labels for your application.

`bench` runs either clearly labeled offline simulation adapters or explicitly selected live Jev/embedding adapters. Live mode requires a request budget before any calls begin. One run uses 52 embedding requests and 26 Jev requests, including diagnostic scores for exact duplicates. It does not call an upstream generative model. Those diagnostic evaluation costs are not the serving pipeline's costs.

Each result saves fixture IDs, labels, vector similarities, verifier probabilities, model identifiers, split membership, reported provider usage, call count, and measured pair-evaluation latency. The evaluator compares no-cache, exact-only, embedding-only (cosine ≥0.85), and exact-plus-Jev strategies. Because pair evaluations supply one known candidate, they do not measure full-corpus retrieval recall or production end-to-end latency.

Reuse is positive: true hit = valid reuse; false hit = invalid reuse; false miss = declined valid reuse. Precision is true hits / all hits. Recall is true hits / all reusable pairs. Incorrect reuse rate is false hits / all hits. Undefined denominators are `null`, not zero. Counted avoided calls include false hits, which is why correctness metrics must accompany savings claims.

`tune` uses only the tuning split and selects the lowest swept threshold satisfying the requested empirical false-hit bound. If none qualifies, the selected threshold is `null`. Do not repeatedly tune against the test split. This small sample cannot establish a statistically meaningful production error bound.

`replay` processes JSONL in chronological order, evolving a real in-memory JevCache. Each row supplies `id`, `request`, a recorded upstream `response`, and `reusableWith` (IDs of earlier rows whose cached responses are valid for the current row). The current CLI uses offline adapters and never treats a new model output as ground truth. Results distinguish pipeline hits from labeled correct reuse.

For production evaluation, collect consented application examples, include difficult negatives, label whether the stored answer applies, reserve a held-out set, and stratify results by history, language, and freshness requirements. Compare thresholds on the same traffic and cache lifecycle. Shadow proposals alone are not correctness labels.

Live synthetic workload results and their limits are documented in [Measuring token savings](workload-benchmarks.md). `bench/results/offline-example.json` is an offline simulation. Net dollar savings require application-specific usage and current configured prices; pair-only evaluation reports them as unavailable. The operator dashboard estimates them from actual traffic and separates shadow hypotheses.
