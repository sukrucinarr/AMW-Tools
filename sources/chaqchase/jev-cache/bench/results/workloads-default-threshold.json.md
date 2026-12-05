# Jev-cache workload benchmark

Synthetic development workloads with authored reuse labels; no upstream generation. Upstream tokens use o200k_base estimates; provider overhead uses reported usage. Each strategy starts empty: topK=3, TTL=5 minutes, lookup timeout=1500ms. Net savings subtract embedding and Jev tokens; quality-adjusted savings also charge one corrective response per false hit. Latency excludes generation. Threshold selection is external. Cost controls and model settings are recorded in the JSON. Missing usage makes net savings unavailable. These workloads do not establish production accuracy or savings.

Mode: live-provider-synthetic-workloads. Threshold: 0.99. External calls: 99.

| Workload | Strategy | Requests | Hits | Wrong hits | Gross tokens avoided | Net tokens avoided | Corrected net tokens | Net savings | Lookup p95 ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| exact-heavy | no-cache | 24 | 0 | 0 | 0 | 0.0 | 0.0 | 0.0% | 0.5 |
| exact-heavy | exact-only | 24 | 21 | 0 | 2856 | 2856.0 | 2856.0 | 87.5% | 0.2 |
| exact-heavy | embedding-only | 24 | 21 | 0 | 2856 | 2568.0 | 2568.0 | 78.7% | 373.3 |
| exact-heavy | jev-verified | 24 | 21 | 0 | 2856 | 2856.0 | 2856.0 | 87.5% | 0.4 |
| paraphrases | no-cache | 24 | 0 | 0 | 0 | 0.0 | 0.0 | 0.0% | 0.1 |
| paraphrases | exact-only | 24 | 12 | 0 | 1653 | 1653.0 | 1653.0 | 50.0% | 0.1 |
| paraphrases | embedding-only | 24 | 21 | 6 | 2898 | 840.0 | -6.0 | 25.4% | 270.5 |
| paraphrases | jev-verified | 24 | 12 | 0 | 1653 | 1653.0 | 1653.0 | 50.0% | 0.2 |
| long-answers | no-cache | 24 | 0 | 0 | 0 | 0.0 | 0.0 | 0.0% | 0.0 |
| long-answers | exact-only | 24 | 12 | 0 | 24009 | 24009.0 | 24009.0 | 50.0% | 0.1 |
| long-answers | embedding-only | 24 | 21 | 6 | 42021 | 20160.0 | 8136.0 | 42.0% | 322.1 |
| long-answers | jev-verified | 24 | 12 | 0 | 24009 | 11658.0 | 11658.0 | 24.3% | 644.9 |
| unique | no-cache | 24 | 0 | 0 | 0 | 0.0 | 0.0 | 0.0% | 0.1 |
| unique | exact-only | 24 | 0 | 0 | 0 | 0.0 | 0.0 | 0.0% | 0.1 |
| unique | embedding-only | 24 | 0 | 0 | 0 | -2304.0 | -2304.0 | -70.6% | 312.2 |
| unique | jev-verified | 24 | 0 | 0 | 0 | 0.0 | 0.0 | 0.0% | 0.3 |
| freshness-and-isolation | no-cache | 24 | 0 | 0 | 0 | 0.0 | 0.0 | 0.0% | 0.1 |
| freshness-and-isolation | exact-only | 24 | 0 | 0 | 0 | 0.0 | 0.0 | 0.0% | 0.1 |
| freshness-and-isolation | embedding-only | 24 | 12 | 6 | 1662 | -684.0 | -1530.0 | -20.7% | 294.6 |
| freshness-and-isolation | jev-verified | 24 | 0 | 0 | 0 | 0.0 | 0.0 | 0.0% | 0.2 |

## Total tokens across workloads

| Strategy | Requests | Baseline tokens | Remaining total tokens | Net savings | Wrong hits |
|---|---:|---:|---:|---:|---:|
| no-cache | 120 | 61158 | 61158.0 | 0.0% | 0 |
| exact-only | 120 | 61158 | 32640.0 | 46.6% | 0 |
| embedding-only | 120 | 61158 | 40578.0 | 33.7% | 18 |
| jev-verified | 120 | 61158 | 44991.0 | 26.4% | 0 |

Negative net savings mean verification and embedding used more tokens than reuse avoided. Raw tokens across models are not dollars. Dollar estimates require explicit prices. Check false hits and fallbacks before interpreting savings.
