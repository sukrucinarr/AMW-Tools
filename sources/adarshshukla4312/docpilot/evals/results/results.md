> **INVALID: do not cite.** First run, made with an unreviewed gold set, a parser that split inline figures, single-ticker filtering of comparison questions, and untracked agent cost. All fixed; this file will be overwritten by the next `python -m evals.run_evals`.

# DocPilot Evaluation Benchmark Results

Evaluated over 50 (unreviewed) SEC 10-K questions (10 fact lookups, 15 comparisons, 10 summaries, 10 calculations, 5 negative unanswerables).

| config   |   recall5 |    mrr |   correctness_mean |   faithfulness_mean |   refusal_accuracy |   hallucination_rate |   latency_p50_ms |   latency_p95_ms |   cost_mean_usd |   cost_total_usd |
|:---------|----------:|-------:|-------------------:|--------------------:|-------------------:|---------------------:|-----------------:|-----------------:|----------------:|-----------------:|
| A        |    0.1556 | 0.1019 |               0.2  |                0.92 |                  1 |                    0 |           1324.4 |           5177.8 |        0.000184 |           0.0092 |
| B        |    0.0889 | 0.063  |               0.22 |                0.94 |                  1 |                    0 |           2181.9 |          11293.9 |        0.000202 |           0.0101 |
| C        |    0.2222 | 0.1278 |               0.2  |                0.84 |                  1 |                    0 |           1230.6 |           4646.7 |        0.00021  |           0.0105 |
| D        |    0.1111 | 0.0889 |               0.24 |                0.9  |                  1 |                    0 |           6928.9 |          10989.7 |        0.0002   |           0.01   |
| E        |    0.0889 | 0.0878 |               0.2  |                0.6  |                  1 |                    0 |          52515.5 |         249228   |        0        |           0      |

*Latency percentiles calculated via linear interpolation (pandas default).*


## Chunk Size Ablation (Config D - Retrieval Metrics Only)

|   chunk_size |   chunk_count |   recall5 |    mrr |   latency_ms |
|-------------:|--------------:|----------:|-------:|-------------:|
|          500 |          5412 |    0.1333 | 0.0515 |        629.7 |
|         1000 |          2201 |    0.1111 | 0.0889 |       1196.1 |
|         1500 |          1772 |    0.2    | 0.1378 |       1804.9 |
