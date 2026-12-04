Independent evaluation; not affiliated with or endorsed by any model provider. Jev results are a snapshot of the alpha endpoint.

# Experiment 07: basal-2.0 (mini, 4.5B, max) and basal-omni-1.0 (mini, max) on our Polish decision sets

Date: 2026-10-14, the day basal-2.0 and basal-omni-1.0 were released. Goal: rerun experiment 06's protocol on the five
new models (the two omni models in text-only mode), with basal-1.5 and Jev 1.13 from experiment 06 as comparison rows
(recomputed from experiment 03/04/06 raw files, not rerun; no API calls in this experiment).

**Short answer.**
- **basal-omni-1.0-max (12B, Gemma 4) is the first open basal model level with Jev 1.13 on our sets:** 95.8% on both
  sets with two option orders (Jev 96.5%), 96.3% with one order (Jev 96.3%), intervals overlap. It is the best
  calibrated system we have measured (ECE 0.020, Jev 0.035) and decides 88.3% of the 402 items at >= 0.913 with 3
  errors (Jev: 78.6% with 0 errors). Rules: 48/60 (Jev 49, basal-1.5-max 45).
- **basal-2.0 (the Bielik-based text line) does not beat basal-1.5 on our sets.** max 93.3% vs 94.8% (fixes 6 items,
  breaks 12), 4.5B 88.1% vs 88.8% (net -3), mini 85.6% vs 85.1% (net +2). All differences are inside the intervals.
  What changed is confidence: basal-2.0 is more cautious. At 0.913 max decides 70.6% of items with 1 error (1.5-max:
  84.8% with 5), 4.5B 60.7% with 1 (1.5: 72.6% with 10), mini 45.5% with 3 (1.5: 57.7% with 8).
- **basal-omni-1.0-mini (4B) is 4.4 points above basal-2.0 (4.5B)** (92.5% vs 88.1%) at the same latency, but
  overconfident: 13 errors among the 348 items it decides at >= 0.913, 10 of them above 0.97.
- **Rule change:** omni-max follows a changed rule on 16/20 items (Jev 15/20, basal-1.5-max 10/20), including 8 of 12
  number changes (deadlines, amounts; Jev 7, 1.5-max 3). basal-2.0-max: 9/20 (2 of 12 number changes), no better than 1.5-max.
- **facts:auto** with the rule left in the question costs both large models 4-5 of the 60 rule items (2.0-max 44 -> 40,
  omni-max 48 -> 43). With the rule moved into the state it is roughly neutral (2.0-max 47/60, omni-max 47/60).
- **Mac speed:** for basal-2.0 the fastest path is `basal-serve --mode mps` (median 39 / 83 / 205 ms per decision with
  two option orders for mini / 4.5B / max); the MLX 8-bit ports are slower (48 / 129 ms). basal-omni has only the
  eager engine in this release (no MPS fast path, MLX or GGUF): 144 ms (mini) and 378 ms (max) in process.
- **Ollama:** serves basal-2.0 (tested: mini Q8_0 pulled straight from Hugging Face, 85.1% on the 402 items, 37 ms
  median, one option order). It cannot serve basal-omni: there are no GGUF files for Gemma 4 basal yet.

## Setup

**Hardware.** Apple M5 Max, 128 GB unified memory, macOS 26.6.2. Python 3.12.8, a new environment (`~/basal2-env`):
basal v2.0.0 installed with `uv pip install "basal[mlx] @ https://github.com/rkinas/basal/archive/refs/tags/v2.0.0.tar.gz"`,
PyTorch 2.14.1 (MPS), transformers 5.17.0, mlx 0.32.3, mlx-lm 0.32.0. Ollama 0.40.4 (Homebrew). Runs between 14:45 and
15:50 UTC; the latency pass 14:56-15:31 UTC.

**Models**

| system | exact id (Hugging Face revision) | base | used for |
|---|---|---|---|
| basal-2.0-mini (1.5B) | `Remek/basal-2.0-mini` rev `cb81b32`; `-MLX-8bit` rev `f26d1e2`; `-GGUF` rev `594d115` | Bielik-1.5B-v3.0 | all main tests; MLX and Ollama latency |
| basal-2.0 (4.5B) | `Remek/basal-2.0-4.5B` rev `e5ba914` (not the `think/` variant); `-MLX-8bit` rev `77d3b72` | Bielik-4.5B-v3.0 | main tests; MLX latency |
| basal-2.0-max (11B) | `Remek/basal-2.0-max` rev `2fffc5c` (MLX: 8-bit made at load, `--mode mlx-q8`) | Bielik-11B-v3.0 | main tests, facts, rule change |
| basal-omni-1.0-mini (4B) | `Remek/basal-omni-1.0-mini` rev `73c993d`, text only | Gemma 4 E4B | main tests |
| basal-omni-1.0-max (12B) | `Remek/basal-omni-1.0-max` rev `e538228`, text only | Gemma 4 12B | main tests, facts, rule change |
| basal-1.5 mini / 4.5B / max | experiment 06 raw files | | comparison rows, not rerun |
| Jev 1.13 raw | experiment 03/04/06 raw files (served `typesafe/jev-1.13-20260917`) | | comparison rows, not rerun |

**What v2.0.0 changes in the decision logic.** The new models use prompt format 2 (`"prompt": 2` in `basal.json`):
a shorter system prompt, no answer instruction after the options, and option codes A, B, ... (up to 255). The
assistant turn is still prefilled with `{"answer": "` and the decision is still the softmax over the option codes'
next-token logits. `basal/facts.py` is byte-identical to v1.5.0. Calibration now ships two files: `CALIBRATION.json`
(one option order, what `basal-serve` uses by default for format-2 models) and `CALIBRATION.o2.json` (two orders
averaged), with a temperature per question type and, for choice questions, per option-count bucket.

**Decision logic (accuracy runs).** `run_basal2.py` uses the engine's own code in process: `basal.prompt.render` with
the model's format, `basal.engine.EagerBackend` on MPS in bf16 (the `--mode eager` forward: option-code logits in fp32,
Gemma's logit softcap in fp32, left pads skipped in the positions), `basal.server.temperature` for the calibrated
temperature. Per item: the original and the reversed option order in one batched call, mapped back and averaged, then
the `CALIBRATION.o2.json` temperature ("2 orders", the main rows, comparable with experiment 06). Order 1 alone with
`CALIBRATION.json` is kept as the "order 1" rows. Options as in `basal-run` simple items (noul: [yes-text, no-text];
choice/score: option texts, keys hidden). The omni models load text-only through `AutoModelForCausalLM`, which is what
`basal-serve` does without `--media on`. Check against the server: `basal-serve --mode mps --orders 2` gives the same
decision on 402/402 (mini), 401/402 (4.5B) and 400/402 (max) items; `--mode eager --device mps` for the omni models on
402/402.

**Item sets** (not changed): experiment 03, 198 clean items; experiment 04, 204 items, 60 with explicit rules;
experiment 05's 99 rule items; experiment 06's 20 rule-change items.

## Main table (Wilson 95% intervals)

| system | exp 03 (198) | exp 04 (204) | exp 04 rules (60) | both sets (402) | decided at >= 0.913 / errors | at >= 0.744 / errors | ECE | median ms per decision, Mac (all 402) |
|---|---|---|---|---|---|---|---|---|
| Jev 1.13, 2 orders [exp 06] | 98.5% [96-99] | 94.6% [91-97] | 49/60 | 96.5% [94-98] | 316 (78.6%) / 0 | 370 (92.0%) / 2 | 0.035 | 595 (two sequential API calls, exp 03/04) |
| Jev 1.13, order 1 [exp 06] | 98.0% [95-99] | 94.6% [91-97] | 50/60 | 96.3% [94-98] | 309 (76.9%) / 0 | 369 (91.8%) / 3 | 0.039 | about 290 (one API call) |
| **basal-omni-1.0-max** (12B), 2 orders | **97.5%** [94-99] | **94.1%** [90-97] | **48/60** | **95.8%** [93-97] | 355 (88.3%) / 3 | 376 (93.5%) / 8 | **0.020** | 378 (eager, in process) |
| basal-omni-1.0-max, order 1 | 98.0% [95-99] | 94.6% [91-97] | 49/60 | 96.3% [94-98] | 352 (87.6%) / 3 | 375 (93.3%) / 8 | 0.018 | |
| basal-1.5-max (11B) [exp 06] | 98.0% [95-99] | 91.7% [87-95] | 45/60 | 94.8% [92-97] | 341 (84.8%) / 5 | 376 (93.5%) / 8 | 0.023 | 297 (PyTorch); 245 / 291 MLX 8-bit, exp 03 / 04 (exp 06) |
| **basal-2.0-max** (11B), 2 orders | 96.0% [92-98] | 90.7% [86-94] | 44/60 | 93.3% [90-95] | 284 (70.6%) / **1** | 352 (87.6%) / 10 | 0.031 | 284 in process; **205** `--mode mps`; 266 `--mode mlx-q8` |
| basal-2.0-max, order 1 | 96.0% [92-98] | 90.7% [86-94] | 44/60 | 93.3% [90-95] | 278 (69.2%) / 1 | 357 (88.8%) / 11 | 0.045 | |
| **basal-omni-1.0-mini** (4B), 2 orders | 93.4% [89-96] | 91.7% [87-95] | 44/60 | 92.5% [90-95] | 348 (86.6%) / 13 | 381 (94.8%) / 24 | 0.041 | 144 (eager, in process) |
| basal-omni-1.0-mini, order 1 | 93.4% [89-96] | 91.7% [87-95] | 43/60 | 92.5% [90-95] | 344 (85.6%) / 12 | 381 (94.8%) / 22 | 0.036 | |
| basal-1.5 (4.5B) [exp 06] | 91.9% [87-95] | 85.8% [80-90] | 39/60 | 88.8% [85-92] | 292 (72.6%) / 10 | 359 (89.3%) / 26 | 0.039 | 128 (PyTorch) |
| **basal-2.0** (4.5B), 2 orders | 90.4% [85-94] | 85.8% [80-90] | 39/60 | 88.1% [85-91] | 244 (60.7%) / 1 | 336 (83.6%) / 17 | 0.042 | 145 in process; **83** `--mode mps`; 129 MLX 8-bit |
| basal-2.0 (4.5B), order 1 | 91.9% [87-95] | 85.8% [80-90] | 39/60 | 88.8% [85-92] | 236 (58.7%) / 2 | 332 (82.6%) / 17 | 0.034 | |
| **basal-2.0-mini** (1.5B), 2 orders | 90.9% [86-94] | 80.4% [74-85] | 37/60 | 85.6% [82-89] | 183 (45.5%) / 3 | 305 (75.9%) / 20 | 0.028 | 45 in process; **39** `--mode mps`; 48 MLX 8-bit |
| basal-2.0-mini, order 1 | 90.9% [86-94] | 81.9% [76-87] | 38/60 | 86.3% [83-89] | 186 (46.3%) / 4 | 302 (75.1%) / 21 | 0.030 | 37 Ollama Q8_0 (85.1%) |
| basal-1.5-mini [exp 06] | 88.9% [84-93] | 81.4% [75-86] | 37/60 | 85.1% [81-88] | 232 (57.7%) / 8 | 317 (78.9%) / 33 | 0.054 | 51 (PyTorch) |

0.913 and 0.744 are basal-1.0's frozen thresholds, kept as the common yardstick of experiments 03-06. Latency: one
question per request, batch size 1, both option orders unless "order 1"; "in process" is `run_basal2.py`'s timing
from the separate latency pass, `--mode` rows are `basal-serve` client wall clock over localhost HTTP. ECE: 8 bins,
top-option probability, pooled 402. Brier (top option): omni-max 0.031, 2.0-max 0.048, omni-mini 0.062, 2.0 (4.5B)
0.076, 2.0-mini 0.101; Jev 0.025, 1.5-max 0.037.

**One or two option orders.** For format-2 models the second order adds nothing on our sets: accuracy moves by at
most 0.7 points either way, and for omni-max order 1 alone is slightly better (96.3% vs 95.8%). `basal-serve`'s default
(`--orders 1`) is the reasonable choice; it halves the compute.

**Paired with basal-1.5 (same 402 items).** 2.0-max vs 1.5-max: fixes 6, breaks 12 (R15, D07, D19, E34, K13, K21,
LAW04, HR01, INS02, BNK04, LOG05, ECM17). 2.0 (4.5B) vs 1.5 (4.5B): fixes 14, breaks 17. 2.0-mini vs 1.5-mini: fixes
10, breaks 8. omni-max vs 1.5-max: fixes 11, breaks 7; omni-max vs 2.0-max: fixes 15, breaks 5.

**Confident errors (>= 0.913).** 2.0-max: ITS02 only. 2.0 (4.5B): MFG08. 2.0-mini: P15, HR04, ITS03. omni-max: R15,
INS01, BNK05. omni-mini: R15, R35, D22, K01, K06, K08, K22, K37, BNK05, LOG02, ITS02, RE02, ECM04; five of them are
experiment 03 completeness items answered the wrong way with confidence >= 0.985. Reliability bins
(`analysis_out.txt`): omni-max's >= 0.99 bin holds 297 decisions at 100% accuracy; omni-mini's holds 253 at 97.2%,
which is where its errors are. basal-2.0's bins are on the cautious side (2.0-max: 0.90-0.95 bin at 98.3% accuracy,
0.95-0.99 at 100%).

**The models' own thresholds.** None of the basal-2.0 files certifies a 1% threshold (`"max_error": 0.01` defers every
decision, as the model cards say). At 5%: 2.0-max decides 281/402 (69.9%) with 1 error, 2.0 (4.5B) 180 (44.8%) with 0,
mini 76 (18.9%) with 0. The omni files are per type and certify 1%: omni-max decides 257 (63.9%) with 0 errors at 1%
and 368 (91.5%) with 8 at 5%; omni-mini 245 (60.9%) with 6 errors at 1%, above its 1% target on our items.

**Per category (experiment 03).**

| system | reklamacja | routing | eskalacja | kompletnosc | irytacja | phishing | tricky (63) |
|---|---|---|---|---|---|---|---|
| basal-2.0-mini | 39/40 | 40/40 | 37/40 | 28/39 | 19/19 | 17/20 | 47 |
| basal-2.0 (4.5B) | 38/40 | 35/40 | 37/40 | 33/39 | 17/19 | 19/20 | 51 |
| basal-2.0-max | 39/40 | 38/40 | 38/40 | 36/39 | 19/19 | 20/20 | 61 |
| basal-omni-1.0-mini | 36/40 | 38/40 | 39/40 | 34/39 | 19/19 | 19/20 | 57 |
| basal-omni-1.0-max | 38/40 | 39/40 | 38/40 | **39/39** | 19/19 | 20/20 | 60 |
| basal-1.5-max [exp 06] | 40/40 | 40/40 | 39/40 | 37/39 | 18/19 | 20/20 | 62 |
| Jev 1.13, 2 orders | 40/40 | 39/40 | 40/40 | 38/39 | 19/19 | 19/20 | 60 |

basal-2.0 (4.5B) loses routing (35/40, was 39/40 for 1.5). **Experiment 04 by type:** omni-max 85/96 yes/no, 64/65
choice, 43/43 score (Jev 85/96, 65/65, 43/43); 2.0-max 81/96, 63/65, 41/43; 1.5-max 82/96, 63/65, 42/43. The yes/no
rule questions are still where the basal-2.0 gap to Jev sits; omni-max closes it.

## Latency on the Mac (median / p90 ms per decision, one question, both option orders, batch size 1)

| model | path | exp 03 | exp 04 | all 402 | same decision as in-process bf16 | accuracy (402) |
|---|---|---|---|---|---|---|
| basal-2.0-mini | in process, PyTorch MPS bf16 | 41 / 46 | 53 / 61 | 45 / 58 | reference | 85.6% |
| basal-2.0-mini | `basal-serve --mode mps --orders 2` | 36 / 41 | 44 / 52 | 39 / 50 | 402/402 | 85.6% |
| basal-2.0-mini | `basal-serve --mode mlx --orders 2`, `-MLX-8bit` | 48 / 53 | 52 / 59 | 48 / 56 | 399/402 | 85.8% |
| basal-2.0-mini | `basal-serve --mode ollama` (one order), Ollama `hf.co/Remek/basal-2.0-mini-GGUF:Q8_0` | 32 / 37 | 39 / 46 | 37 / 41 | 397/402 (vs bf16 order 1) | 85.1% |
| basal-2.0 (4.5B) | in process | 126 / 155 | 182 / 222 | 145 / 208 | reference | 88.1% |
| basal-2.0 (4.5B) | `--mode mps --orders 2` | 77 / 85 | 96 / 121 | 83 / 116 | 401/402 | 88.3% |
| basal-2.0 (4.5B) | `--mode mlx --orders 2`, `-MLX-8bit` | 117 / 136 | 141 / 159 | 129 / 155 | 400/402 | 88.6% |
| basal-2.0-max | in process | 248 / 312 | 341 / 436 | 284 / 410 | reference | 93.3% |
| basal-2.0-max | `--mode mps --orders 2` | 189 / 219 | 244 / 306 | 205 / 289 | 400/402 | 93.3% |
| basal-2.0-max | `--mode mlx-q8 --orders 2` (8-bit at load) | 251 / 295 | 309 / 371 | 266 / 350 | 400/402 | 92.8% |
| basal-omni-1.0-mini | in process (= `--mode eager`) | 131 / 155 | 168 / 208 | 144 / 193 | reference | 92.5% |
| basal-omni-1.0-mini | `basal-serve --mode eager --device mps --orders 2` | | | | 402/402 | 92.5% |
| basal-omni-1.0-max | in process (= `--mode eager`) | 326 / 396 | 470 / 612 | 378 / 560 | reference | 95.8% |
| basal-omni-1.0-max | `basal-serve --mode eager --device mps --orders 2` | | | | 402/402 | 95.8% |

- The in-process latency pass reproduced the accuracy runs exactly (same probabilities on every item). A watcher
  logged other model processes every 2 s during the pass (`log_gpu_watch.txt`, empty).
- basal-2.0's `--mode mps` (shared prefix of the two orders) is 1.2-1.7x faster than our in-process eager forward and
  the fastest Mac path for all three sizes; MLX 8-bit is not faster on this M5 Max, as in experiment 06.
- The Ollama row asks one option order (the server default), so it is not like-for-like with the two-order rows.
- basal-omni on the Mac: eager only in v2.0.0, so the omni models are 2-3x slower than basal-2.0 of similar size
  served with `--mode mps` (omni-mini 144 ms vs 2.0 (4.5B) 83 ms; omni-max 378 ms vs 2.0-max 205 ms). The serve-path
  timings for omni were recorded (`raw_serve_eager_*`) but are the same engine as the in-process rows.

## facts:auto on the 99 rule items (basal-2.0-max and omni-max)

| system | condition | exp 04 rules (60) | exp 03 completeness (39) | both (99) | accepted at 0.913 (errors) |
|---|---|---|---|---|---|
| basal-omni-1.0-max | compound (as in exp 03/04) | **48/60** [68-88] | 39/39 | **87.9%** [80-93] | 71 (2) |
| basal-omni-1.0-max | + facts:auto | 43/60 [59-81] | 39/39 | 82.8% [74-89] | 72 (2) |
| basal-omni-1.0-max | rule in state | 48/60 [68-88] | 39/39 | 87.9% [80-93] | 71 (3) |
| basal-omni-1.0-max | rule in state + facts:auto | 47/60 [66-87] | 39/39 | 86.9% [79-92] | 72 (1) |
| basal-2.0-max | compound | 44/60 [61-83] | 36/39 | 80.8% [72-87] | 41 (1) |
| basal-2.0-max | + facts:auto | 40/60 [54-77] | 36/39 | 76.8% [68-84] | 42 (0) |
| basal-2.0-max | rule in state | 45/60 [63-84] | 35/39 | 80.8% [72-87] | 44 (1) |
| basal-2.0-max | rule in state + facts:auto | 47/60 [66-87] | 35/39 | 82.8% [74-89] | 48 (1) |
| basal-1.5-max [exp 06] | compound / + facts / rule in state / rule in state + facts | 45 / 45 / 46 / 50 of 60 | 37/39 | 82.8% / 82.8% / 83.8% / 87.9% | 65 (5) / 63 (3) / 62 (4) / 66 (4) |
| *exp 05:* Jev 1.13 | compound / split + Python arithmetic | 49/60 / 60/60 | 38/39 / 39/39 | 87.9% / 100% | 55 (0) / 71 (0) |

The facts block on its own still does not close the rules gap. With the rule in the question it hurts both new
large models (4-5 items of 60). With the rule in the state it gives 2.0-max +2 items over rule in state alone and
omni-max -1. omni-max's plain compound question (48/60, 87.9% of the 99) already matches Jev's compound result.
Experiment 05's hand-written split plus Python arithmetic (59-60/60) remains the way to get rules with numbers right.

## Rule change (experiment 06's 20 items: same message, rule edited so that the answer flips)

| system | condition | original right | changed right | flipped correctly | same answer under both rules | reading rules (8): flipped / same | number rules (12): flipped / same |
|---|---|---|---|---|---|---|---|
| **basal-omni-1.0-max** | rule in question | 18/20 | 17/20 | **16/20** | 3/20 | 8 / 0 | **8 / 3** |
| basal-omni-1.0-max | rule in state + facts:auto | 16/20 | 18/20 | 15/20 | 4/20 | 8 / 0 | 7 / 4 |
| basal-2.0-max | rule in question | 14/20 | 14/20 | 9/20 | 10/20 | 7 / 1 | 2 / 9 |
| basal-2.0-max | rule in state + facts:auto | 16/20 | 15/20 | 11/20 | 9/20 | 7 / 1 | 4 / 8 |
| basal-1.5-max [exp 06] | rule in question | 17/20 | 13/20 | 10/20 | 10/20 | 7 / 1 | 3 / 9 |
| basal-1.5-max [exp 06] | rule in state + facts:auto | 19/20 | 14/20 | 13/20 | 7/20 | 7 / 1 | 6 / 6 |
| Jev 1.13, 2 orders [exp 06] | rule in question | 17/20 | 18/20 | 15/20 | 5/20 | 8 / 0 | 7 / 5 |

Mean movement of P(yes) towards the new correct answer: omni-max +0.63 (19/20 items move the right way), Jev +0.62
(20/20), 2.0-max +0.33 (17/20). omni-max is the first basal model that reacts to number changes in a rule about as
often as Jev: with the rule in the question it gets BNK03 (tenure 6 -> 9 months), which no system flipped in
experiment 06, and LOG01 (2nd -> 1st working day), flipped there only by basal-1.5-mini with the rule in the state;
with the rule in the state + facts:auto it also flips ECM04 (dispute window 30 -> 45 days), the other item no system
flipped in experiment 06. basal-2.0-max behaves like basal-1.5-max: reading rules yes (7/8), number rules
mostly ignored (same answer on 9 of 12). Per item table in `analysis_out.txt`.

## Ollama and the simplest beginner setup (tested on this Mac)

- **basal-2.0 on Ollama: works.** `ollama run hf.co/Remek/basal-2.0-mini-GGUF:Q8_0` pulls and loads the model (1.7 GB),
  but plain `ollama run` only produces free text. The typed answers (probabilities, confidence) come from `basal-serve`
  in front of Ollama, and it accepts the model pulled from Hugging Face directly, without the Modelfile and
  `ollama create` steps of the model card:
  ```bash
  brew install ollama && ollama serve          # or the Ollama app
  uv venv --python 3.12 ~/basal-env
  uv pip install --python ~/basal-env/bin/python "basal @ https://github.com/rkinas/basal/archive/refs/tags/v2.0.0.tar.gz"
  ollama pull hf.co/Remek/basal-2.0-mini-GGUF:Q8_0
  ~/basal-env/bin/basal-serve --model Remek/basal-2.0-mini-GGUF --mode ollama \
      --ollama-model hf.co/Remek/basal-2.0-mini-GGUF:Q8_0 --port 8000
  ```
  On the 402 items: 85.1% (bf16 one order: 86.3%), same decision as bf16 on 397/402, median 37 ms. `--model` gives the
  tokenizer and `CALIBRATION.ollama.json` (only small metadata files are downloaded). Ollama returns at most 20
  log-probabilities, so questions with more than 20 options need llama.cpp.
- **basal-omni on Ollama: no.** `ollama run hf.co/Remek/basal-omni-1.0-mini` answers
  `400: Repository is not GGUF or is not compatible with llama.cpp`; there are no basal-omni GGUF repositories, and
  the engine docs list GGUF and MLX for Gemma 4 as "not yet".
  **Update 2026-10-19:** no longer true: since 17 Oct `Remek/basal-omni-1.0-{mini,max}-GGUF` pull into Ollama and serve through `basal-serve --mode ollama` (92.5% / 96.0% on the 402 items, one order; experiment 08).
- **Fewest steps, no Ollama (tested in a fresh environment):**
  ```bash
  uv venv --python 3.12 ~/basal-env
  uv pip install --python ~/basal-env/bin/python "basal @ https://github.com/rkinas/basal/archive/refs/tags/v2.0.0.tar.gz"
  ~/basal-env/bin/basal-serve --model Remek/basal-2.0-mini --port 8000      # downloads 3.2 GB, picks --mode mps
  curl -s http://127.0.0.1:8000/v1/systemone -H 'Content-Type: application/json' -d '{"state": "Klient: Paczka
    przyszła uszkodzona, chcę zwrotu pieniędzy.", "questions": {"reklamacja": {"type": "noul", "instructions":
    "Czy klient składa reklamację?"}, "dzial": {"type": "choice", "instructions": "Do którego działu skierować
    sprawę?", "criteria": {"zwroty": "Zwroty i reklamacje", "faktury": "Faktury", "techniczny": "Wsparcie techniczne"}}}}'
  ```
  Answer: reklamacja P(yes) 0.84, dzial "zwroty" 0.98, 250 ms for both questions. This is the shortest path (three
  commands, one download) and the fastest Mac engine we measured; Ollama is worth it only for people who already use
  Ollama.

## Caveats

- **Our sets are written cases with model-checked labels** (experiments 03/04, rule-change edits in experiment 06), not
  human-labelled; frontier models find most items easy. Small n: 402 items, 60 rule items, 20 rule-change items.
  basal-omni-1.0-max vs Jev (385 vs 388 of 402) and every basal-2.0 vs basal-1.5 difference are inside the intervals.
- **Not the author's benchmarks.** The model cards report Werdykt, JDI, LEK and PL sets; our numbers are not comparable.
- **Thresholds.** 0.913 / 0.744 are basal-1.0's; the new files certify per-type thresholds fitted on the author's
  calibration splits.
- **basal-omni is experimental** per its author and was run text-only; images and audio were not tested.
- **Reused numbers.** Jev and basal-1.5 rows are recomputed from the raw files of experiments 03/04/06 and match the
  experiment 06 table exactly. basal-1.5 latencies are pooled medians over the 402 items of experiment 06's latency pass.
- **Latency.** Batch size 1, one request at a time, Mac only. The Ollama row uses one option order.
- **Disk.** The bf16 basal-2.0-max weights were deleted from the local Hugging Face cache after its runs to make room
  for the omni models (the disk was 99% full); `hf download Remek/basal-2.0-max` restores them.

## Spend

$0. No API calls; everything ran locally.

## Files

- `run_basal2.py` (in-process readout with basal v2.0.0's prompt, eager engine and calibration; `--facts auto`,
  `--rule-in-state`), `common.py` (from experiment 06, API helpers removed), `run_local.sh`,
  `run_serve.py` + `run_serve.sh` (basal-serve latency), `run_latency_pass.sh`
- `calibration/` (the `CALIBRATION.json`, `CALIBRATION.o2.json` and `basal.json` of each model, as used)
- `raw_<model>_<set>[_condition].jsonl` + `.meta.json`: accuracy runs (`e03`, `e04`; for 2.0-max and omni-max also
  `rules99_facts`, `rules99_ris`, `rules99_ris_facts`, `rc_orig`, `rc_changed`, `rc_*_ris_facts`); `lat_*.jsonl`:
  latency pass; `raw_serve_<mode>_<model>_<set>.jsonl`: basal-serve runs (mps, mlx, mlx-q8, eager, ollama)
- `analyze.py`, `analysis_out.txt` (every table above and more: per domain, reliability bins, per-item errors and
  rule-change table), `results.csv` (one row per system, set, condition and item), `log_*.txt`, `smoke/`

```bash
uv venv --python 3.12 ~/basal2-env
uv pip install --python ~/basal2-env/bin/python "basal[mlx] @ https://github.com/rkinas/basal/archive/refs/tags/v2.0.0.tar.gz"
bash run_local.sh mini 4.5B omni-mini            # e03 + e04
RULES=1 bash run_local.sh max omni-max           # + facts and rule-change items
bash run_latency_pass.sh mini 4.5B max omni-mini omni-max
python3 analyze.py > analysis_out.txt
```
