Independent evaluation; not affiliated with or endorsed by any model provider. Jev results are a snapshot of the alpha endpoint.

# Experiment 10: basal-calibrate (basal 2.2) on 1,254 Polish typed decisions

> **Benchmark data note.** The 852 new items of experiment 09 are now the [Tacit](https://github.com/tacit-bench/tacit)
> benchmark (an independent European benchmark for System-1 decision models): **200** of them are public in its dev
> split ([github.com/tacit-bench/tacit](https://github.com/tacit-bench/tacit) `data/dev`,
> [huggingface.co/datasets/tacit-bench/tacit-dev](https://huggingface.co/datasets/tacit-bench/tacit-dev)), the other
> **652** form its **hidden test split** and are **not published here**. This folder keeps the method, the scripts,
> the logs of the calibration runs, the fitted and shipped calibration files and every aggregate table. Per-item files
> (`labelled_*.jsonl` with the new items, `items_index.csv`, `rows/`, `raw_jev-*`, `per_item_heldout_*.csv`,
> `analysis_out.txt`, the review sheet of confident errors, `costs.jsonl`) live with the benchmark data, and item ids
> of the test split are replaced below by a short description. Leaderboard:
> [leaderboard/LEADERBOARD.md](https://github.com/tacit-bench/tacit/blob/main/leaderboard/LEADERBOARD.md).

Date: 2026-10-19. Goal: experiment 08 showed that 402 labels are too few for `basal-calibrate` to certify a 1% error
target. Experiment 09 added 852 new items (three-labeler agreement, Greg's 60-item sample 60/60 OK, E11 and R25 kept
as gold). With all 1,254 labels, two questions: can a 1% target now be certified, and does a fitted threshold hold
on data that was never used for fitting?

> **Label correction (2026-10-19).** Greg reviewed the 17 most confident model errors (a review sheet built by
> `adjudication/select_confident_errors.py`; not published, it quotes test-split items): 16 are model errors with a correct gold; for **D22** (old experiment 03 routing
> item, "płace blikiem i ciągle wywala błąd transakcji...") he changed the gold from B. Faktury i płatności to
> **D. Wsparcie techniczne** (a recurring technical transaction error during a BLIK payment is a technical-support
> case). All numbers below use the corrected gold. No model was re-run: `analyze.py` reads the gold from the corrected
> `labelled_all.jsonl` and refits from the saved per-item probabilities (`rows/`, `raw_jev-*`), and
> `refit_from_rows.py` rewrites the fitted files in `cal/` the same way. D22 is a FIT item, so the CERT counts do not
> move; temperatures and thresholds shift slightly. Where a number changed, the value before the correction is given
> as "before: ...". `log_fit_<model>.txt` remains the record of the model runs, with the old gold.

**Short answer.**
- **No model gets a 1% certificate, and the reason is no longer the number of labels.** With 462 yes/no and 371 choice
  decisions in FIT, both types are above the 299 error-free decisions a 1% bound needs. What blocks it now is a few
  errors made with very high confidence. basal-omni-1.0-max is wrong at 0.9993 on a cybersecurity rule item (an
  amount exactly equal to the threshold, which "does not exceed" it), at 0.998 on a logistics rule item, and at
  0.997 on a banking/AML rule item and on a cybersecurity choice item whose answer needs a small sum compared with a
  limit (one more than the limit). Because of these, no confidence level on FIT gets the one-sided 95%
  bound under 1%: the best values are 1.3% (choice) and 1.4% (yes/no) for omni-max, and 1.2-3.9% for the other
  models. The file fitted on our data therefore sends every 1% decision to a person.
- **The 1% thresholds in the shipped files are the only ones in play, and they hold for omni-max only.** These files
  were fitted by the author, not on our data, so all 1,254 items are out of sample for them. basal-omni-1.0-max
  automates **879 (70.1%) with 6 errors = 0.68% [95% CI 0.25-1.48]**. On the 852 new items alone that is 0.97%
  [0.36-2.09]: at the target, not provably under it. basal-omni-1.0-mini: 782 (62.4%), 9 errors = **1.15%
  [0.53-2.17]**, above its target, as in experiments 07 and 08 (before: 10 errors = 1.28%; D22 was one of them).
  The basal-2.0 files have no 1% threshold.
- **The fitted 5% thresholds do hold on held-out data.** We checked five models, nine held-out designs and 120
  separate fits. The realised error stays between 0.0% and 4.52%, and every point estimate is under 5%. The worst
  case is fitting on the 402 old items and testing on the 852 new ones: omni-max 3.15% [2.03-4.66], 2.0-max 2.83%
  (before: 3.35%), 2.0-mini 4.52% [2.79-6.90]. In the 5-fold cross-fit, omni-max automates 88% of the decisions at
  2.9-3.2% realised error, and the shipped file 92% at 3.1% (before: 2.8-3.1% and 3.0%).
- **When a 1% certificate does appear on held-out data, the error comes out above 1%.** In the 5-fold cross-fit
  (fitted on 80% of the items), the choice type sometimes gets a 1% threshold. The held-out result is then 5-13%
  coverage with 1.1-2.4% realised error (1 or 2 errors among 69-166 decisions; the intervals include 1%). The same
  cybersecurity sum-vs-limit item is among the errors in every case. With the corrected gold omni-mini's choice type certifies in one fold of every
  seed instead of one fold of one seed (81 / 89 / 88 automated, 1 error each).
- **Cybersecurity (100 items):** basal-omni-1.0-max is right on 94%. At 5% it automates 94% of the items with 4
  errors, all on rule items. On the 11 RODO 72 h / NIS2 24 h items it gets 9 of 11 right, and the 5 it automates
  are all correct. basal-2.0-max gets 11 of 11 and automates 8 with 0 errors. Rule items as a whole are the weak
  spot: omni-max is right on 82.8% of them (98.8% on the rest), and 26 of its 34 errors at 5% come from rule items.
- **Jev 1.13 as a reference** (one option order, raw endpoint): it is right on 94.0% of the new items and 94.8% of
  all 1,254; omni-max scores 94.4% and 94.9% (before: Jev 94.7%, omni-max 95.0% on all; Jev answered D22 with D,
  omni-max with B). We fitted Jev with the same method on the same FIT parts. In the
  5-fold cross-fit it **does** certify 1% for choice, with 47-67% of decisions automated and 2 errors = 0.24-0.34%
  realised (upper CI 0.86-1.21%). Jev's confidences come with two decimals, so its top level (0.99) is a large group
  of items with no errors in it. Taking Jev at 0.913 with no fitting at all: 76.5% of decisions with 4 errors =
  0.42% [0.11-1.06]. Spend: **$0.020**.

## Setup

**Hardware and software.** Apple M5 Max, 128 GB, macOS 27.0.1. Python 3.12.2 in `~/basal-bench-env`: basal 2.2.0
(tag v2.2.0 = `e49665c`, as in experiment 08), PyTorch 2.14.1 (MPS), transformers 5.17.0, numpy 2.5.4,
huggingface-hub 1.33.0. Model runs 18:27-18:44 UTC.

| system | Hugging Face revision (= current `main`, same as experiment 08) | engine | wall time, 1,254 decisions incl. load |
|---|---|---|---|
| basal-omni-1.0-max (12B) | `Remek/basal-omni-1.0-max` `3278a02` | `eager --device mps`, bf16 | 379 s |
| basal-omni-1.0-mini (4B) | `Remek/basal-omni-1.0-mini` `d087a7b` | `eager --device mps`, bf16 | 161 s |
| basal-2.0-max (11B) | `Remek/basal-2.0-max` `2fffc5c` | `mps`, bf16 | 284 s |
| basal-2.0 (4.5B) | `Remek/basal-2.0-4.5B` `e5ba914` | `mps`, bf16 | 117 s |
| basal-2.0-mini (1.5B) | `Remek/basal-2.0-mini` `cb81b32` | `mps`, bf16 | 40 s |
| Jev 1.13 | OpenRouter `typesafe/jev-1.13`, served `typesafe/jev-1.13-20260917` (provider TypeSafe) | raw `/api/alpha/decisions` | 852 sequential calls |

One option order everywhere: the default basal-serve uses for prompt-format-2 models, and the order the shipped files
are fitted for.

**Input.** `build_labelled.py` joins `../09-extended-1000/labelled_old.jsonl` (402, identical to experiment 08's
`labelled_all.jsonl` except D22's corrected gold) and `labelled_ext.jsonl` (852) without changing anything: one `/v1/systemone` request per item,
`group` = item id (no two items share a state), `family` = one of 19 categories / domains. The tool's hash split puts
875 items in FIT (462 noul, 371 choice, 42 score) and 379 in CERT (191 / 163 / 25). Across the three types there are
653 noul, 534 choice and 67 score items; 308 items are rule-based.

**Runs.** `run_fit.sh`: one `basal-calibrate --targets 0.01,0.05 --reference --save-rows` run per model
(`log_fit_<model>.txt`, fitted file in `cal/`), then `--from-rows --report-only` (`log_report_<model>.txt`). The
shipped files are copied to `cal/shipped/`. `analyze.py` refits from the saved rows using the tool's own `fit()`,
`served()`, `ece()` and `cp_upper()` and `basal.server.certified()`. Where the design calls for it, the FIT/CERT
split is replaced by our own. Temperatures and per-type thresholds always come from FIT alone. "Automated" means a
decision at or above the certified threshold for its type; a type without a threshold defers, which is what
`act` / `max_error` does. Our numbers match the tool's report (for example omni-max at 5%: 85.5% automated on CERT,
1.9% error, in both).

**Held-out designs** (each fit evaluated only on items it never saw):
- the tool's own CERT (30%);
- fit on the 852 new items, test on the 402 old ones, and the reverse;
- a random 50/50 split by group, 3 seeds, each half held out in turn so every item is tested once per seed;
- a 5-fold cross-fit by group, 3 seeds: each fit uses 80%, and every item is held out exactly once per seed.

Intervals are two-sided 95% Clopper-Pearson.

## Main table: shipped vs fitted on the tool's split

ECE: the tool's `ece()` (10 bins, top answer) on the 379 CERT decisions, with temperatures applied as basal-serve
applies them. Accuracy: top answer, one order.

| model | accuracy all / old 402 / new 852 | file | T noul / choice / score | ECE CERT noul / choice / score / all | certifies 1% / 5% | 1%: automated on CERT (errors) | 5%: automated on CERT (errors) |
|---|---|---|---|---|---|---|---|
| **basal-omni-1.0-max** | 94.9 / 96.0 / 94.4% | shipped | 1.03 / 1.02 / 1.19 | 0.028 / 0.029 / 0.027 / 0.014 | noul, choice / all three | 70.2% (2 of 266) | 92.3% (8 of 350) |
| | | fitted | **1.57** / 1.14 / 0.32 (blended) | 0.015 / 0.027 / 0.001 / 0.018 | **none** / noul, choice | 0% | 85.5% (6 of 324) |
| **basal-omni-1.0-mini** | 91.2 / 93.0 / 90.4% | shipped | 1.21 / 1.14 / 1.41 | 0.078 / 0.024 / 0.079 / 0.036 | noul, choice / all three | 62.8% (3 of 238) | 89.7% (15 of 340) |
| | | fitted | **2.12** / 1.24 / 1.30 | 0.029 / 0.030 / 0.069 / **0.024** | none / noul, choice | 0% | 77.6% (9 of 294) |
| **basal-2.0-max** | 92.3 / 93.0 / 91.9% | shipped | 2.41 / 1.63 / 2.31 | 0.078 / 0.040 / 0.095 / 0.056 | none / noul, choice | 0% | 69.9% (1 of 265) |
| | | fitted | 2.03 / 1.35 / 1.22 | 0.069 / 0.027 / 0.062 / **0.042** | none / noul, choice | 0% | 79.9% (2 of 303) |
| **basal-2.0 (4.5B)** | 87.8 / 89.1 / 87.2% | shipped | 2.83 / 1.83 / 2.45 | 0.076 / 0.057 / 0.142 / 0.045 | none / noul, choice | 0% | 56.2% (2 of 213) |
| | | fitted | 2.67 / 1.52 / 1.09 | 0.061 / 0.057 / 0.015 / 0.043 | none / noul, choice | 0% | 60.9% (3 of 231) |
| **basal-2.0-mini** | 83.7 / 86.1 / 82.5% | shipped | 1.81 / 1.63 / 1.92 | 0.072 / 0.066 / 0.125 / 0.051 | none / noul, choice | 0% | 19.8% (2 of 75) |
| | | fitted | 2.06 / 1.24 / 1.50 | 0.066 / 0.016 / 0.082 / **0.033** | none / noul, choice | 0% | **45.6%** (3 of 173) |

Before the D22 correction: accuracy all / old was 95.0 / 96.3% (omni-max), 91.1 / 92.8% (omni-mini), 92.3 / 93.3%
(2.0-max), 87.7 / 88.8% (4.5B), 83.7 / 86.3% (mini); fitted choice temperatures 1.12, 1.30, 1.34, 1.54 (mini
unchanged) and fitted choice ECE 0.025, 0.032, 0.026, 0.048. The CERT coverage and error columns did not change.

Choice temperatures are for the 2-10 option bucket, which covers all our items. Score has 42 FIT decisions, under
the 50 needed (`--min-per-type`), so its temperature is blended with the shipped one. It never gets a threshold of
its own: 5% needs 59 error-free accepted decisions and 1% needs 299. The yes/no temperature goes up for both omni
models (omni-max 1.03 -> 1.57, omni-mini 1.21 -> 2.12). On our yes/no items both are overconfident; experiment 08
saw the same for omni-mini (2.48 on 278 FIT items).

**Why nothing certifies at 1%** (`analyze.py` prints the tool's reason for every type and model): "no
confidence level on FIT meets the bound". The lowest one-sided 95% upper bound by type, with the coverage where it
is reached:

| model | choice | noul (yes/no) |
|---|---|---|
| basal-omni-1.0-max | 1.3% at 61% | 1.4% at 75% |
| basal-omni-1.0-mini | 1.2% at 64% (before: 1.3%) | 2.4% at 26% |
| basal-2.0-max | 1.2% at 67% | 1.6% at 39% |
| basal-2.0 (4.5B) | 1.8% at 72% | 3.2% at 42% |
| basal-2.0-mini | 2.2% at 36% | 3.9% at 26% |

The tool scans confidence levels from the top down. A single error among the most confident decisions sets a floor
on the bound until more than about 470 error-free decisions sit above it. The most confident errors (shipped
temperatures, all 1,254):

| model | most confident errors |
|---|---|
| basal-omni-1.0-max | cybersecurity noul 0.9993, logistics noul 0.9977, banking/AML noul 0.9971, cybersecurity choice 0.9966, insurance choice 0.9858 |
| basal-omni-1.0-mini | ITS02 noul 0.9992, K01 0.9983, K06 0.9977, K08 0.9970, insurance 0.9947 |
| basal-2.0-max | IT security noul 0.965, cybersecurity choice 0.964, completeness noul 0.963, cybersecurity choice 0.954 |
| Jev 1.13 (raw) | cybersecurity choice 0.98, insurance choice 0.96, logistics choice 0.94, manufacturing noul 0.92 |

Old items (experiments 03 + 04) keep their ids; new items are named by family. Almost all of these are rule items on a
boundary or with a sum. Two examples: one asks whether an amount exactly equal to a threshold "exceeds" it (it does
not), another needs a sum of two counts compared with a limit it exceeds by one. All three labelers agreed on both
golds. The pooled threshold that the tool prints for information, and that basal-serve never
applies, would certify 1% on omni-max at 45% CERT coverage.

**Review of the confident errors (Greg, 2026-10-19).** A review sheet (built by
`adjudication/select_confident_errors.py`; not published) lists every item where omni-max, 2.0-max or omni-mini (as served) or Jev (raw) was wrong at p >= 0.99, or two of them at p >= 0.95:
17 items, 16 of them rule items (each recomputed in Python; every recomputation agreed with the gold). Greg's
decisions: **16 confirmed model errors** (gold correct), among them all of the table above. **1 corrected label:
D22**, the only non-rule item (old experiment 03 routing: "płace blikiem i ciągle wywala błąd transakcji, kasa się
blokuje a zamówienie nie przechodzi"). Gold B. Faktury i płatności -> **D. Wsparcie techniczne**: a recurring
technical transaction error during a BLIK payment is a technical-support case. omni-mini's D at 0.9906 there was
right, so it leaves omni-mini's list of confident errors (it was 10th, before: "... K37 0.9922, D22 0.9906"). The
blocking errors of the 1% certificate are all confirmed model errors, so the conclusion above does not change.

**The shipped files on all 1,254 items** (no fitting, all out of sample):

| model | 1%: automated | 1%: errors [95% CI] | on old 402 | on new 852 | 5%: automated | 5%: errors [95% CI] |
|---|---|---|---|---|---|---|
| basal-omni-1.0-max | 879 (70.1%) | **6 = 0.68% [0.25-1.48]** | 0 / 258 | 6 / 621 = 0.97% [0.36-2.09] | 1,153 (91.9%) | 36 = 3.12% [2.20-4.30] |
| basal-omni-1.0-mini | 782 (62.4%) | **9 = 1.15% [0.53-2.17]** | 4 / 239 = 1.67% | 5 / 543 = 0.92% | 1,112 (88.7%) | 52 = 4.68% [3.51-6.09] |
| basal-2.0-max | no 1% threshold | | | | 853 (68.0%) | 7 = 0.82% [0.33-1.68] |
| basal-2.0 (4.5B) | no 1% threshold | | | | 710 (56.6%) | 8 = 1.13% [0.49-2.21] |
| basal-2.0-mini | no 1% threshold | | | | 303 (24.2%) | 9 = 2.97% [1.37-5.56] |

Before the correction: omni-max 5% 35 = 3.04% [2.12-4.20]; omni-mini 1% 10 = 1.28% [0.61-2.34] (old 402: 5 / 239 =
2.09%), 5% 53 = 4.77% [3.59-6.19]. omni-mini automated D22 at 1% with D (0.9906), omni-max at 5% with B.

## Held-out check: do the fitted thresholds hold?

Realised error among automated decisions on the held-out part [95% CI], and coverage. For random 50/50 and 5-fold,
both halves or all folds are pooled, so all 1,254 items are counted once per seed.

| model | held-out design | 1%: fitted file | 5%: fitted, automated | 5%: fitted, error [95% CI] | 5%: shipped, same items |
|---|---|---|---|---|---|
| basal-omni-1.0-max | tool CERT (379) | nothing certified | 85.5% | 1.85% [0.68-3.99] | 92.3%, 2.29% |
| | new -> old (402) | nothing certified | 78.4% | 1.59% [0.52-3.67] | 90.8%, 2.47% |
| | old -> new (852) | nothing certified | 89.3% | 3.15% [2.03-4.66] | 92.5%, 3.43% |
| | random 50/50, seeds 0 / 1 / 2 | nothing certified | 85.6 / 85.5 / 86.0% | 2.51 / 2.71 / 2.97% (upper 3.6-4.2) | 91.9%, 3.12% |
| | 5-fold, seeds 0 / 1 / 2 | choice in 1-3 of 5 folds: 76 / 163 / 166 automated, 1 / 2 / 2 errors (1.32 / 1.23 / 1.20%) | 88.8 / 88.3 / 87.4% | 3.05 / 3.16 / 2.92% (upper 4.1-4.4) | 91.9%, 3.12% |
| basal-omni-1.0-mini | tool CERT | nothing certified | 77.6% | 3.06% [1.41-5.73] | 89.7%, 4.41% |
| | new -> old | nothing certified | 77.6% | 3.85% [2.00-6.62] | 91.0%, 4.37% |
| | old -> new | nothing certified | 54.8% | 1.50% [0.60-3.06] | 87.6%, 4.83% |
| | random 50/50 | nothing certified | 60.8-70.8% | 1.83-3.04% (upper 3.1-4.4) | 88.7%, 4.68% |
| | 5-fold | choice in one fold per seed: 81 / 89 / 88 automated, 1 error each (1.23 / 1.12 / 1.14%) | 76.8-78.8% | 2.79-3.64% (upper 4.0-5.0) | 88.7%, 4.68% |
| basal-2.0-max | tool CERT | nothing certified | 79.9% | 0.66% [0.08-2.36] | 69.9%, 0.38% |
| | new -> old | nothing certified | 74.4% | 1.00% [0.21-2.90] | 65.2%, 0.38% |
| | old -> new | nothing certified | 83.0% | 2.83% [1.74-4.34] | 69.4%, 1.02% |
| | random 50/50 | nothing certified | 79.4-81.4% | 2.21-3.24% (upper 3.3-4.5) | 68.0%, 0.82% |
| | 5-fold | choice in 2 seeds: 69 / 83 automated, 1 / 2 errors | 82.0-82.2% | 3.11-3.30% (upper 4.4-4.6) | 68.0%, 0.82% |
| basal-2.0 (4.5B) | tool CERT / new -> old / old -> new | nothing certified | 60.9 / 46.8 / 60.8% | 1.30 / 1.60 / 1.54% | 56.2 / 55.2 / 57.3%, 0.9-1.2% |
| | random 50/50 / 5-fold | 5-fold: choice in some folds, 69-83 automated, 1-2 errors | 56.4-64.4% / 49.4-58.7% | 1.90-2.97% / 2.58-2.75% | 56.6%, 1.13% |
| basal-2.0-mini | tool CERT / new -> old / old -> new | nothing certified | 45.6 / 39.8 / 51.9% | 1.73 / 0.00 / **4.52% [2.79-6.90]** | 19.8 / 26.6 / 23.0%, 2.7 / 3.7 / 2.6% |
| | random 50/50 / 5-fold | nothing certified | 32.5-41.5% / 47.4-48.9% | 1.97-3.08% / 2.36-3.10% | 24.2%, 2.97% |

Per fit, the thresholds, temperatures and held-out counts are in `summary.json` (and `analyze.py` section 2).

Before the D22 correction (changed cells only): omni-max new -> old 1.27% [0.35-3.22], shipped 2.19%; random
85.7 / 85.6 / 86.0%, 2.51 / 2.61 / 2.88%; 5-fold 1% 77 automated (1.30%), 5% 2.96 / 3.07 / 2.83%; shipped 3.04%.
omni-mini new -> old 4.17% [2.24-7.02], shipped 4.64%; old -> new 43.0%, 0.27% [0.01-1.51]; random 60.8-70.7%,
1.97-3.04%; 5-fold 1% choice once (64 automated, 1 error), 5% 76.5-78.2%, 2.90-3.47%; shipped 4.77%. 2.0-max new ->
old 0.67%, old -> new 84.2%, 3.35% [2.16-4.94], random 79.4-81.7%, 2.11-3.14%, 5-fold 68 / 83 at 1%, 82.0-82.4%,
3.02-3.19%. 2.0 (4.5B) new -> old 2.13%, random 1.91-3.09%, 5-fold 48.6-58.5%, 2.46-2.59%. The largest shift is
omni-mini old -> new. Under the old gold its D at 0.9906 on D22 was a confident error in the 402 fitting items and
set the 5% choice threshold at 0.9906; with the corrected gold the choice temperature falls from 1.14 to 0.83 and
the threshold to 0.8587: coverage 43.0% -> 54.8%, realised error 0.27% -> 1.50%, still well under 5%.

**Reading.**
- At 5% the fitted thresholds hold. The realised error stays under the target in every design, and the upper bound
  is under 5% in all but four cases (omni-mini new -> old 6.6%, tool CERT 5.7% and 5-fold seed 2 5.0%, 2.0-mini
  old -> new 6.9%; before the correction 2.0 (4.5B) new -> old at 5.4% was the fourth instead of omni-mini 5-fold).
  The bound also controls risk the other way: the fitted file is more cautious than the shipped one for
  omni-max (85-89% automated vs 92%) and more permissive for the cautious basal-2.0 files (2.0-max 79-83% vs 68-70%,
  2.0-mini 40-52% vs 23-27%).
- Unlike experiment 08, thresholds now carry from one set to the other at 5%: fitted on the new set and tested on the
  old one, every model stays at or under 3.9% (before: 4.2%). Fitting on the 402 old items and testing on the new
  ones is the harder direction, at 2.8-4.5% for three models (before: 3.2-4.5%). The new set has more rule items (209 of 852) and harder arithmetic.
- At 1% the realised error is above 1% wherever a certificate exists (5-fold only: 1.1-2.4% on 69-166 decisions).
  The certificate is a bound on the FIT part; on these sample sizes it carries over to held-out items no better than
  "about 1-2%". For omni-max, the shipped file's 1% (0.68% [0.25-1.48], 70% coverage) is the better 1% operating point
  on our data. Even so, its upper bound is above 1%, and on the new items alone its point estimate is 0.97%.

## Slices on held-out decisions (5-fold cross-fit, seed 0)

Every item is scored by a file fitted on the other 80%. Below: errors among automated decisions; the full slice
tables (all 19 families, tricky, set, type) are in `summary.json` (`slices`).

**cyberbezpieczenstwo (100 items: 50 yes/no, 50 choice; 27 rule items)**

| model | slice | n | accuracy | 1%: automated (errors) | 5%: automated (errors) |
|---|---|---|---|---|---|
| basal-omni-1.0-max | all | 100 | 94.0% | 10 (1: the sum-vs-limit item) | 94 (4) |
| | yes/no, rule / not rule | 16 / 34 | 81.2% / 97.1% | 0 / 0 | 10 (1) / 34 (1) |
| | choice, rule / not rule | 11 / 39 | 81.8% / 100% | 1 (1) / 9 (0) | 11 (2) / 39 (0) |
| basal-omni-1.0-mini | all | 100 | 90.0% | 10 (1) | 80 (5) (before: 7 (1), 78 (4)) |
| basal-2.0-max | all | 100 | 95.0% | 8 (1) | 94 (5) |
| | yes/no rule / choice rule | 16 / 11 | 100% / 72.7% | 0 / 1 (1) | 11 (0) / 11 (3) |
| basal-2.0 (4.5B) | all | 100 | 79.0% | 7 (1) | 55 (6) |
| basal-2.0-mini | all | 100 | 69.0% | 0 | 38 (3) |
| Jev 1.13 (same method, same folds) | all | 100 | 95.0% | 61 (1: the same item) | 93 (5) |
| | yes/no rule / choice rule | 16 / 11 | 87.5% / 72.7% | 4 (0) / 4 (1) | 14 (2) / 11 (3) |

**RODO 72 h / NIS2 24 h items** (7 with a RODO art. 33-style 72-hour window, 4 with an NIS2-style 24-hour early
warning; all yes/no rule items): correct / automated at 5% (errors) / automated at 1%.

| basal-omni-1.0-max | basal-omni-1.0-mini | basal-2.0-max | basal-2.0 (4.5B) | basal-2.0-mini | Jev 1.13 |
|---|---|---|---|---|---|
| 9/11, 5 (0), 0 | 8/11, 4 (0), 0 | **11/11, 8 (0), 0** | 9/11, 1 (0), 0 | 6/11, 0, 0 | 9/11, 9 (**2**), 2 |

The basal errors on these items sit at low confidence (omni-max is wrong on two 72-hour items at 0.56-0.57), so a
5% threshold defers them. Jev is wrong on one 72-hour item (0.91) and one 24-hour item (0.82) with confidences high
enough to be automated at 5%. Per item: `analyze.py` section 5, run against the benchmark data.

**Rule-based vs other items (all 19 families):**

| model | rule-based (308): accuracy / 5% automated (errors) | other (946): accuracy / 5% automated (errors) |
|---|---|---|
| basal-omni-1.0-max | 82.8% / 75.3% (26) | 98.8% / 93.1% (8) |
| basal-omni-1.0-mini | 70.8% / 51.6% (24) | 97.9% / 85.0% (7) |
| basal-2.0-max | 76.0% / 60.7% (22) | 97.6% / 89.2% (11) |
| basal-2.0 (4.5B) | 64.0% / 17.9% (10) | 95.6% / 59.6% (7) |
| basal-2.0-mini | 63.6% / 8.8% (7) | 90.2% / 60.3% (9) |

D22 is a non-rule item. Before the correction: other items 98.9% / 93.1% (7) for omni-max, 97.8% / 84.6% (7)
omni-mini, 97.7% / 89.3% (11) 2.0-max, 95.5% / 59.0% (7) 4.5B, 90.3% mini; rule items 61.0% (22) automated for
2.0-max and 16.9% (8) for 4.5B (their refitted thresholds moved).

Among omni-max's automated rule decisions, 26 of 232 = 11.2% are wrong, against 8 of 881 = 0.9% for the other
items (before: 7 = 0.8%). A threshold certified per type mixes the two slices and holds on average; it does not hold for the rule slice
by itself. Rule questions need either their own threshold (a family-level calibration, which the tool does not
provide) or arithmetic outside the model, as in experiment 05.

## Jev 1.13 on the same held-out parts

Jev: one call per item, order 1. The 852 new items were run today; the 402 old ones are the order-1 answers from
experiments 03/04 (same served model `typesafe/jev-1.13-20260917`). Accuracy: 94.0% new, 96.5% old, 94.8% all
(before: 96.3% old, 94.7% all). Raw ECE: 0.025 (yes/no 0.044, choice 0.012, score 0.039; before: 0.026, choice
0.013). basal-calibrate's `fit()` was run on Jev's probabilities in
the same way (format 1, no shipped file, so types with fewer than 10 decisions keep T = 1).

| held-out design | Jev: same method, same FIT, 1% | Jev: same method, 5% | Jev >= 0.913 raw | omni-max fitted 5% | Jev coverage at omni-max's realised 5% error (oracle) | Jev coverage at shipped omni-max's realised 1% error (oracle) |
|---|---|---|---|---|---|---|
| tool CERT (379) | **36.9%, 0 errors [0-2.60]** (choice 0.9826) | 87.1%, 2.42% | 77.0%, 0 errors | 85.5%, 1.85% | 92.1% | 87.3% (shipped omni-max 70.2%) |
| new -> old (402) | 27.1%, 0 errors | 81.8%, 0.61% | 77.6%, 0 errors | 78.4%, 1.59% | 95.3% | 88.1% (shipped 64.2%, 0 errors) |
| old -> new (852) | nothing certified | 93.4%, **4.65% [3.29-6.35]** | 75.9%, 0.62% [0.17-1.58] | 89.3%, 3.15% | 93.0% | 79.3% (shipped 72.9%, 0.97%) |
| random 50/50 (3 seeds) | nothing certified | 86.9-87.9%, 2.57-2.90% | 76.5%, 0.42% [0.11-1.06] | 85.5-86.0%, 2.5-3.0% | 93.1-94.7% | 82.9% (shipped 70.1%, 0.68%) |
| 5-fold (3 seeds) | **47.4-66.7%, 0.24-0.34%** (upper 0.86-1.21%) | 87.6-88.7%, 2.9-3.2% | 76.5%, 0.42% | 87.4-88.8%, 2.9-3.2% | 94.7-95.2% | 82.9% |

Before the D22 correction (changed cells): tool CERT Jev 5% 86.0%, 1.84%; new -> old Jev 5% 0.91%, omni-max 1.27%,
oracle 93.5%; random Jev 5% 86.8-87.9%, 2.48-2.93%, omni-max 85.6-86.0%, 2.5-2.9%; 5-fold Jev 5% 87.6-88.6%,
3.0-3.2%, omni-max 2.8-3.1%, oracle 94.0-94.7%. The 1% and 0.913 columns did not change.

"Oracle" columns pick Jev's threshold on the held-out items themselves, at the realised error omni-max reached
there. They are an upper bound on what Jev could do, not a fair certified comparison. The fair columns are the
first two: same method, same FIT items.

**Reading.** At 5% the two are equal: same coverage, same realised error (5-fold: omni-max 88% at 2.9-3.2%, Jev 88% at
2.9-3.2%; before: 3.0% and 3.1%).
At 1% Jev certifies and holds, while no basal file fitted on our data does. Jev's choice confidences are rounded to
two decimals and its top levels are large groups without errors: on the tool split, 82% of Jev's FIT choice
decisions sit at >= 0.9826 with 0 errors. Even so, Jev's yes/no type does not certify 1% either (best bound 1.1%),
and it has its own confident errors (the cybersecurity sum-vs-limit item at 0.98, an insurance choice item at 0.96). At 0.913 without any fitting, Jev automates
76.5% with 0.42% realised error. That is the best plain 1%-class operating point on this set, ahead of shipped
omni-max (70.1%, 0.68%).

## Caveats

- **Synthetic items.** All 852 new items were written by Claude-based agents and the 402 old ones as in experiments
  03/04. Each item was written to have one defensible answer, so real traffic will be messier. A threshold that
  holds here holds for this mix.
- **Labels.** Three LLM labelers from three vendors (the writer, GPT-6.1 Sol, Gemini 4 Argon) agreed on all 1,254,
  with E11 and R25 kept as gold by Greg. Greg's 60-item sample was 60/60 OK. A 0-error sample of 60 still bounds the
  label error only at about 5% (one-sided 95%). Greg then reviewed the 17 most confident model errors (below): 16
  golds confirmed, 1 (D22) corrected although all three labelers had agreed on it. The other label-vs-model
  disagreements were not reviewed by hand. A label error rate of a few tenths of a percent would shift every 1%
  bound here.
- **One run** per model, one option order, one fixed set of seeds. The held-out designs reuse the same 1,254 items in
  different splits, so they are not independent replications.
- **Small numbers at 1%.** A 1% claim needs about 300 error-free automated decisions per type, and every interval
  above reflects that: 0 errors in 258 still allows up to 1.42%.
- **Score** (67 items, 42 in FIT) never gets a threshold of its own and is always deferred by fitted files.
- **Jev old items** come from 30 Sep 2026 runs (experiments 03/04); new items from today. The served id is the same.
  Jev was also given basal-calibrate's fit (temperature + thresholds). That is our comparison method, not anything
  Jev ships.
- **ECE bins:** the tool's 10, as in experiment 08.

## Spend

$0.020 on OpenRouter (852 Jev calls, plus $0.00006 for the 3-item smoke test; per-call log kept with the benchmark
data). The budget cap was
$15. Everything else ran locally.

## Files

In this folder:
- `build_labelled.py` (joins `../09-extended-1000/labelled_old.jsonl` and the new items into `labelled_all.jsonl`;
  `labelled_old.jsonl` here is the old-item part with D22's corrected gold)
- `run_fit.sh`, `log_run_fit.txt`, `log_fit_<model>.txt` (the tool's report of the model run, old D22 gold),
  `cal/shipped/`
- `refit_from_rows.py` -> `cal/CALIBRATION.custom_<model>.json` (fitted on the tool's split from the saved rows with
  the corrected gold), `log_refit_<model>.txt` (its report), `log_report_<model>.txt` (`--report-only`)
- `adjudication/select_confident_errors.py` (selection rule of the confident-error review)
- `run_jev.py`, `raw_jev-1.13_new.meta.json`, `smoke/smoke_jev-1.13.meta.json`
- `analyze.py` -> `summary.json` (every aggregate: accuracy, temperatures, thresholds, per-fit held-out results,
  slices, Jev comparison)

Kept with the Tacit benchmark data (not published here, see the note at the top): `labelled_all.jsonl`,
`labelled_new.jsonl`, `items_index.csv`, `rows/rows_<model>.jsonl` (uncalibrated probabilities per decision),
`raw_jev-1.13_new.jsonl`, `log_jev-1.13_new.txt`, `per_item_heldout_5fold_seed0.csv`, `analysis_out.txt`, the
confident-error review sheet and `costs.jsonl`. The scripts run unchanged when those files are present.

```bash
python3 build_labelled.py
bash run_fit.sh omni-max omni-mini max 4.5B mini               # about 17 minutes on the M5 Max
python3 run_jev.py --out raw_jev-1.13_new.jsonl                 # key from the macOS keychain, never printed
~/basal-bench-env/bin/python refit_from_rows.py                 # seconds, no model needed
~/basal-bench-env/bin/python analyze.py > analysis_out.txt      # about 2-5 minutes, no model needed
```
