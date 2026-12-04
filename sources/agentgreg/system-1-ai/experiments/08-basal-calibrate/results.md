Independent evaluation; not affiliated with or endorsed by any model provider.

# Experiment 08: basal-calibrate (basal 2.2) on our 402 Polish business decisions

Date: 2026-10-19, the day basal engine v2.2.0 was tagged. Goal: test the new own-data calibration tool
`basal-calibrate` (Remigiusz Kinas, [rkinas/basal](https://github.com/rkinas/basal), `docs/CALIBRATION.md` at tag
v2.2.0, [blog post](https://basal.si5.pl/blog/basal-2-2/)) on the 402 decisions of experiments 03 and 04: does
calibrating on our own labels change the temperatures, the calibration error and the share of decisions a model may
take on its own at a 1% and 5% error target, and do the fitted thresholds hold on another domain? Plus a retest of
Ollama for basal-omni, which experiment 07 could not run.

**Short answer.**
- **402 labels cannot certify a 1% target, for any model.** The tool certifies per question type and a 1% bound needs
  at least 299 accepted FIT decisions of that type without an error; our largest type (yes/no) has 166 FIT decisions.
  A file fitted on our data therefore sends every 1% decision to a person. The shipped omni files do certify 1%, and
  measured as served on our 402 items basal-omni-1.0-max decides **258 (64.2%) with 0 errors** (one-sided 95% upper
  bound 1.15%), basal-omni-1.0-mini 239 (59.5%) with 5 errors (2.1%, above its 1% target). The basal-2.0 files certify
  no 1% threshold at all (as in experiment 07).
- **At 5% the fitted files are more cautious than the shipped ones, and not more accurate where it matters.** On the
  124 held-out (CERT) decisions: omni-max automates 75.8% with 1 error (shipped file: 91.1% with 3), 2.0-max 65.3%
  with 0 (69.4% with 0), 2.0 (4.5B) 52.4% with 0 (52.4% with 1), omni-mini 24.2% with 0 (95.2% with 4). The score
  type (43 items, 25 in FIT) never gets a threshold of its own, so score decisions are always deferred with the
  fitted file.
- **Calibration error: no gain for basal-omni, a gain for the cautious basal-2.0 line.** ECE on CERT, shipped ->
  fitted: omni-max 0.031 -> 0.031, omni-mini 0.021 -> 0.025, 2.0-max 0.056 -> 0.039, 2.0 (4.5B) 0.061 -> 0.059,
  2.0-mini 0.047 -> 0.013. The temperatures move as the author describes for omni-mini's yes/no (1.21 -> 2.48: too
  confident on our items) and the other way for basal-2.0's choice questions (2.0-mini 1.63 -> 0.74, 2.0-max 1.63 ->
  0.85: too cautious).
- **Fitted thresholds do not travel between our two sets.** Fitted on experiment 03 (customer service, 198 items) and
  applied to experiment 04 (12 domains with written rules), the 5% thresholds run above 5%: omni-max 4 errors in 75
  automated (5.3%), 2.0 (4.5B) 3 in 51 (5.9%). The shipped omni-max file on the same items: 5 in 172 (2.9%). The
  author's warning that thresholds hold only for the mix they were fitted on is visible at this scale.
- **Learning curve:** with fewer than about 200 labelled items no type certifies at 5% (the bound needs at least 59
  error-free accepted FIT decisions of the type); ECE changes from 10 to 278 labels stay inside the noise of a
  124-decision CERT set.
- **Ollama now serves basal-omni** (changed since experiment 07): the GGUF repositories of 17 Oct pull straight from
  Hugging Face, `ollama pull hf.co/Remek/basal-omni-1.0-mini-GGUF:Q8_0` (and `-max-GGUF`), and `basal-serve --mode
  ollama` in front of them gives 92.5% (mini) and 96.0% (max) on the 402 items, one option order (bf16: 92.8% / 96.3%),
  the same top answer as bf16 on 401/402 items each, about 113 / 250 ms per decision one at a time. `basal-calibrate
  --url` works against that server too.

## Setup

**Hardware.** Apple M5 Max, 128 GB unified memory, macOS 27.0.1. Python 3.12.2 in `~/basal-bench-env`: basal 2.2.0
installed from `https://github.com/rkinas/basal/archive/refs/tags/v2.2.0.tar.gz` (tag v2.2.0 = `e49665c`;
`calibrate.py`, `server.py`, `engine.py`, `prompt.py` byte-identical to the tag), PyTorch 2.14.1 (MPS), transformers
5.17.0, numpy 2.5.4, mlx 0.32.4, mlx-lm 0.32.2, huggingface-hub 1.33.0. Ollama 0.40.6 (Homebrew). Runs between 14:45
and 15:20 UTC.

**Models**

| system | exact id (Hugging Face revision) | engine (`--mode`) | calibration compared with |
|---|---|---|---|
| basal-omni-1.0-max (12B) | `Remek/basal-omni-1.0-max` rev `3278a02` | `eager --device mps`, bf16 | `CALIBRATION.json` |
| basal-omni-1.0-mini (4B) | `Remek/basal-omni-1.0-mini` rev `d087a7b` | `eager --device mps`, bf16 | `CALIBRATION.json` |
| basal-2.0-max (11B) | `Remek/basal-2.0-max` rev `2fffc5c` (downloaded again) | `mps`, bf16 | `CALIBRATION.json` |
| basal-2.0 (4.5B) | `Remek/basal-2.0-4.5B` rev `e5ba914` | `mps`, bf16 | `CALIBRATION.json` |
| basal-2.0-mini (1.5B) | `Remek/basal-2.0-mini` rev `cb81b32` | `mps`, bf16 | `CALIBRATION.json` |
| basal-omni-1.0-max, Ollama | `Remek/basal-omni-1.0-max-GGUF` rev `3c9c045`, `hf.co/...:Q8_0` | `ollama` | bf16 `CALIBRATION.json` of the GGUF repo |
| basal-omni-1.0-mini, Ollama | `Remek/basal-omni-1.0-mini-GGUF` rev `c0f56da`, `hf.co/...:Q8_0` | `ollama` | bf16 `CALIBRATION.json` of the GGUF repo |

The omni revisions differ from experiment 07 (`73c993d`, `e538228`) only in `README.md` and `SHA256SUMS`: the weights
and both calibration files are the same blobs. One option order everywhere: basal-serve's default for prompt-format-2
models, and the order the shipped `CALIBRATION.json` files are fitted for. These modes are the fastest correct bf16
paths on the Mac in experiment 07; v2.2.0 adds `--mode gguf` and `--mode mlx` for Gemma 4, but those are ports with
their own calibration files, so the bf16 eager engine stays the reference for omni.

**Input.** `build_labelled.py` writes the 402 items (experiment 03's 198 clean items, experiment 04's 204) as
`basal-calibrate` input, one `/v1/systemone` request per line, built exactly as `basal-run` builds a simple item (which
is also what experiment 07 sent): yes/no as `noul` with `criteria {"true": yes-text, "false": no-text}` and `gold`
`"yes"`/`"no"`; choice and score with `criteria {"0": text, ...}`, `"option_keys": "hide"`, `gold` the option key or
level index. `group` = item id (no two items share a state), `family` = experiment 03's six categories and
experiment 04's twelve domains (18 families). The tool reads it without a problem: 402 decisions (235 noul, 124
choice, 43 score). Its hash split (SHA-256 of `group`, 30% CERT) puts 278 items in FIT and 124 in CERT (69 noul, 37
choice, 18 score; 67 from experiment 03, 57 from experiment 04).

**Runs.** `run_fit.sh`: one in-process `basal-calibrate` run per model, `--targets 0.01,0.05 --reference` (basal-1.5's
leave-one-family-out ECE as the reference), `--save-rows` (the uncalibrated probability of every option of every
decision) and `--out cal/CALIBRATION.custom_<model>.json`; 14 s (mini) to 136 s (omni-max) per model including the
load. `--report-only` gives the same report without writing a file; we ran it from the saved rows
(`log_report_<model>.txt`). `analyze.py` refits from the rows with the tool's own functions (`fit`, `served`, `ece`,
`threshold`, `basal.server.certified`), so the cross-domain split and the learning curve use exactly the method of the
tool. **Check against experiment 07:** the tool's readout picks the same option as experiment 07's order-1 readout on
402/402 items for omni-max and the three basal-2.0 models and 401/402 for omni-mini (mean probability difference
0.000-0.003; `check_vs_exp07.txt`).

## Main table: shipped file as served vs fitted on our labels

ECE: the tool's `ece()` (10 equal-width bins, top answer; experiment 07 used 8 bins), on the 124 CERT decisions, with
the temperatures basal-serve applies (choice with its option-count bucket). Automated: decisions at or above their
type's certified threshold; a type without a threshold defers (what `act` and `tool` do with `max_error`). Accuracy:
one option order, all 402.

| model (accuracy) | file | temperature noul / choice / score | ECE on CERT noul / choice / score / all | 1%: automated on CERT (errors) | 5%: automated on CERT (errors) | types certified at 1% / 5% |
|---|---|---|---|---|---|---|
| **basal-omni-1.0-max** (96.3%) | shipped | 1.03 / 1.01 / 1.19 | 0.037 / 0.029 / 0.021 / **0.031** | **62.9% (0 of 78)** | 91.1% (3 of 113) | noul, choice / all three |
| | fitted | 1.37 / 0.73 / 0.55 (blended) | 0.062 / 0.024 / 0.001 / **0.031** | 0% (none certified) | 75.8% (1 of 94) | none / noul, choice |
| **basal-omni-1.0-mini** (92.8%) | shipped | 1.21 / 1.14 / 1.41 | 0.058 / 0.016 / 0.058 / 0.021 | 58.9% (1 of 73) | 95.2% (4 of 118) | noul, choice / all three |
| | fitted | **2.48** / 1.24 / 0.60 (blended) | 0.042 / 0.020 / 0.007 / 0.025 | 0% | 24.2% (0 of 30) | none / choice |
| **basal-2.0-max** (93.3%) | shipped | 2.41 / 1.63 / 2.31 | 0.081 / 0.037 / 0.068 / 0.056 | 0% (none certified) | 69.4% (0 of 86) | none / noul, choice |
| | fitted | 1.89 / **0.85** / 1.71 (blended) | 0.060 / 0.016 / 0.082 / **0.039** | 0% | 65.3% (0 of 81) | none / noul, choice |
| **basal-2.0 (4.5B)** (88.8%) | shipped | 2.83 / 1.83 / 2.45 | 0.077 / 0.082 / 0.140 / 0.061 | 0% (none certified) | 52.4% (1 of 65) | none / noul, choice |
| | fitted | 2.45 / 1.46 / 1.60 (blended) | 0.072 / 0.084 / 0.050 / 0.059 | 0% | 52.4% (0 of 65) | none / noul, choice |
| **basal-2.0-mini** (86.3%) | shipped | 1.81 / 1.63 / 1.92 | 0.039 / 0.080 / 0.133 / 0.047 | 0% (none certified) | 24.2% (1 of 30) | none / noul, choice |
| | fitted | 2.03 / **0.74** / 1.62 (blended) | 0.026 / 0.027 / 0.121 / **0.013** | 0% | 27.4% (0 of 34) | none / choice |
| basal-omni-1.0-max, Ollama Q8_0 (96.0%) | shipped (bf16 file) | 1.03 / 1.01 / 1.19 | 0.047 / 0.029 / 0.021 / 0.038 | 62.9% (0 of 78) | 91.1% (3 of 113) | noul, choice / all three |
| | fitted | 1.37 / 0.71 / 0.55 | 0.062 / 0.024 / 0.001 / 0.031 | 0% | 75.8% (1 of 94) | none / noul, choice |
| basal-omni-1.0-mini, Ollama Q8_0 (92.5%) | shipped (bf16 file) | 1.21 / 1.14 / 1.41 | 0.058 / 0.016 / 0.059 / 0.023 | 58.9% (1 of 73) | 94.4% (4 of 117) | noul, choice / all three |
| | fitted | 2.48 / 1.24 / 0.60 | 0.031 / 0.020 / 0.008 / 0.020 | 0% | 23.4% (0 of 29) | none / choice |

"blended": score has 25 FIT decisions, below `--min-per-type` 50, so its fitted temperature is mixed 50/50 (in log
space) with the shipped one. Why nothing certifies at 1%: `basal-calibrate` says it on every run, "a 0.01 bound needs
at least 299 accepted FIT decisions without an error; FIT has 278" (all types pooled; per type it is 166 / 87 / 25).
Score never certifies at 5% either (59 error-free accepted decisions needed, 25 in FIT).

**The shipped files as served on all 402 items** (no fitting involved, so all 402 are out of sample):

| model | 1%: decided (share), errors, upper 95% bound | 5%: decided (share), errors, upper 95% bound |
|---|---|---|
| basal-omni-1.0-max | **258 (64.2%), 0, 1.2%** | 365 (90.8%), 8 (2.2%), 3.9% |
| basal-omni-1.0-mini | 239 (59.5%), **5 (2.1%)**, 4.4% | 366 (91.0%), 17 (4.6%), 6.9% |
| basal-2.0-max | none (no 1% threshold in the file) | 262 (65.2%), 1 (0.4%), 1.8% |
| basal-2.0 (4.5B) | none | 222 (55.2%), 2 (0.9%) |
| basal-2.0-mini | none | 107 (26.6%), 4 (3.7%), 8.4% |
| omni-max, Ollama Q8_0 | 257 (63.9%), 0 | 365 (90.8%), 7 |
| omni-mini, Ollama Q8_0 | 240 (59.7%), 5 | 365 (90.8%), 17 |

omni-max's shipped 1% threshold holds on our items (0 errors in 258; the bound 1.15% cannot prove 1% at this n, but
nothing contradicts it). omni-mini's does not: 5 confident errors in 239, the same overconfidence experiment 07 found
with two orders (6 errors). The 2.2 blog reports the same pattern on the author's new-domain demo (omni-mini, 8.0%
wrong at the shipped "1%" setting); here the error rate is 2.1%, and the fitted file removes it the only way 402
labels allow, by deferring every 1% decision.

**Extra targets** (`--targets 0.01,0.02,0.05,0.1` on the same split; `analysis_out.txt`): 2% certifies nothing for any
model (149 error-free decisions needed per type). At 10% the fitted files automate 84% (omni-max, 2.9% error on
CERT), 74% (omni-mini, 3.3%), 76% (2.0-max, 1.1%), 69% (4.5B, 3.5%) and 51% (2.0-mini, 3.2%) of CERT.

**Leave-one-family-out ECE.** The default `--min-family 30` gives no per-family value on 402 items (no family has 30
CERT decisions of a type), so `--strict` passes without testing anything. Pooled over all held-out families, LOFO ECE
is 0.001-0.087 per type, below basal-1.5's reference (0.082 choice, 0.062 noul, 0.109 score) except 2.0 (4.5B) choice
(0.087), omni-max noul (0.071), 2.0-max noul (0.072) and 2.0 (4.5B) noul (0.067). With `--min-family 5` (2-4 families
per type) the yes/no mean is above the reference for every model, but so is the "floor" (what a perfectly calibrated
predictor with the same confidences shows on families this small): at this size the gate measures noise.

## Cross-domain: fit on one set, measure on the other

`fit()` with the split replaced: FIT = all items of the source set, CERT = all items of the target set. Experiment 03
has no score items, so a file fitted on it keeps the shipped score temperature and defers every score decision.

| model | direction (target items) | file | ECE on target (all) | 1%: decided (errors) | 5%: decided (errors) | 5% certified types |
|---|---|---|---|---|---|---|
| basal-omni-1.0-max | exp 03 -> exp 04 (204) | shipped | 0.028 | 110 (0) | 172 (5) | all three |
| | | fitted | 0.030 | 0 | **75 (4) = 5.3%** | noul |
| | exp 04 -> exp 03 (198) | shipped | 0.019 | 148 (0) | 193 (3) | all three |
| | | fitted | 0.027 | 0 | 176 (1) | noul, choice |
| basal-omni-1.0-mini | exp 03 -> exp 04 | shipped | 0.030 | 90 (1) | 176 (7) | all three |
| | | fitted | 0.027 | 0 | 25 (1) | noul |
| | exp 04 -> exp 03 | shipped | 0.049 | 149 (4) | **190 (10) = 5.3%** | all three |
| | | fitted | 0.016 | 0 | 52 (1) | choice |
| basal-2.0-max | exp 03 -> exp 04 | shipped | 0.050 | 0 | 107 (1) | noul, choice |
| | | fitted | 0.027 | 0 | 64 (2) | noul |
| | exp 04 -> exp 03 | shipped | 0.056 | 0 | 155 (0) | noul, choice |
| | | fitted | 0.028 | 0 | 49 (0) | choice |
| basal-2.0 (4.5B) | exp 03 -> exp 04 | shipped | 0.044 | 0 | 93 (2) | noul, choice |
| | | fitted | 0.054 | 0 | **51 (3) = 5.9%** | noul |
| | exp 04 -> exp 03 | shipped | 0.042 | 0 | 129 (0) | noul, choice |
| | | fitted | 0.048 | 0 | 0 | none |
| basal-2.0-mini | exp 03 -> exp 04 | shipped | 0.048 | 0 | 35 (3) | noul, choice |
| | | fitted | 0.070 | 0 | 64 (3) | choice |
| | exp 04 -> exp 03 | shipped | 0.070 | 0 | 72 (1) | noul, choice |
| | | fitted | 0.099 | 0 | 47 (0) | choice |

The yes/no thresholds fitted on experiment 03's customer-service questions are too permissive for experiment 04's
rule questions (deadlines, amounts, conditions), where the models make most of their errors. The shipped files, fitted
on the author's larger and more varied calibration data, stay under 5% on both sets for omni-max (2.9% on exp 04),
2.0-max and 2.0 (4.5B); the two small models' shipped files do not on one set each (omni-mini 10 of 190 = 5.3% on
exp 03, 2.0-mini 3 of 35 = 8.6% on exp 04). Per-type ECE: `analysis_out.txt`.

## Learning curve: how many labels before the fit changes anything

Random FIT subsets of 10 / 25 / 50 / 100 / 200 items (5 seeds each) and the full FIT (278), always measured on the same
124 CERT decisions. Mean over seeds, [range].

| model | labelled FIT items | T noul | T choice | ECE on CERT (all) | 5%: automated on CERT | 5%: errors | types certified at 5% |
|---|---|---|---|---|---|---|---|
| basal-omni-1.0-max | 0 (shipped) | 1.03 | 1.01 | 0.031 | 91.1% | 3 | all three |
| | 25 | 1.12 [0.83-1.27] | 1.02 | 0.034 | 0% | 0 | none |
| | 50 | 1.16 [0.74-1.32] | 0.89 | 0.032 | 0% | 0 | none |
| | 100 | 1.31 [0.68-1.63] | 0.75 | 0.029 | 0% | 0 | none |
| | 200 | 1.37 [1.28-1.54] | 0.60 | 0.033 | 69.2% [44-76] | 0.8 | noul (and choice in 4 of 5) |
| | 278 | 1.37 | 0.73 | 0.031 | 75.8% | 1 | noul, choice |
| basal-2.0-max | 0 (shipped) | 2.41 | 1.63 | 0.056 | 69.4% | 0 | noul, choice |
| | 25 | 2.00 [1.22-2.44] | 1.60 | 0.047 | 0% | 0 | none |
| | 50 | 1.84 [0.65-2.74] | 1.33 | 0.044 | 0% | 0 | none |
| | 100 | 1.93 [1.73-2.12] | 0.90 | 0.036 | 0% | 0 | none |
| | 200 | 1.97 [1.83-2.09] | 0.72 | 0.041 | 49.7% [36-74] | 0 | noul (and choice in 2 of 5) |
| | 278 | 1.89 | 0.85 | 0.039 | 65.3% | 0 | noul, choice |
| basal-omni-1.0-mini | 0 (shipped) | 1.21 | 1.14 | 0.021 | 95.2% | 4 | all three |
| | 100 | 2.39 [2.09-3.00] | 0.81 | 0.026 | 0% | 0 | none |
| | 278 | 2.48 | 1.24 | 0.025 | 24.2% | 0 | choice |

With 10 labels no type reaches the 10 FIT decisions the blending starts at, so the shipped temperatures stay. From 25
labels the temperatures move, with seed-to-seed spreads as wide as the movement (omni-max noul 0.83-1.27 at 25). The
yes/no temperature settles from about 100 labels; the choice one does not settle on our data (37 to 87 FIT choice
decisions, few errors). All rows incl. 2.0 (4.5B), 2.0-mini and the Ollama ports: `analysis_out.txt`.

## Serving the fitted file

`basal-serve --model Remek/basal-2.0-mini --mode mps --calibration cal/CALIBRATION.custom_basal-2.0-mini.json
--strict-calibration` starts and reports the fitted temperatures in `/v1/models`. An `act` request with `max_error`
0.05 (`smoke_act.sh`): the choice question is decided automatically (choice has a 5% threshold, 0.9706), the yes/no
question goes to `human` with `"max_error": "no certified threshold for this type at this max_error"`; with the shipped
file the yes/no question is deferred too, but on its threshold. The same file on basal-2.0 (4.5B) with
`--strict-calibration` is refused at start: "it was fitted on Remek/basal-2.0-mini, the served model is
Remek/basal-2.0-4.5B". The `fitted_on` binding works as documented.

## Ollama and basal-omni (retest of experiment 07)

```bash
ollama serve                                                     # Ollama 0.40.6
ollama pull hf.co/Remek/basal-omni-1.0-mini-GGUF:Q8_0            # 7.9 GB (max: 12 GB), about 3 minutes each
basal-serve --model Remek/basal-omni-1.0-mini-GGUF --mode ollama \
    --ollama-model hf.co/Remek/basal-omni-1.0-mini-GGUF:Q8_0 --port 8000
```

No Modelfile or `ollama create` step was needed (the card describes one); `--model` gives the tokenizer and the
calibration files (metadata only). One question through it (`smoke_ollama_omni-mini.txt`): reklamacja P(yes) 0.74,
dzial "zwroty" 1.00. On the 402 items, one option order, one request at a time (through `basal-calibrate --url` with a
`--no-calibration` server):

| model | accuracy (402) | same top answer as bf16 eager | mean max probability difference | wall time for 402 |
|---|---|---|---|---|
| omni-mini Q8_0 via Ollama | 92.5% (372) | 401/402 (MED03) | 0.002 | 45.6 s (about 113 ms per decision) |
| omni-mini bf16 eager | 92.8% (373) | reference | | |
| omni-max Q8_0 via Ollama | 96.0% (386) | 401/402 (MFG03) | 0.002 | 100.3 s (about 250 ms per decision) |
| omni-max bf16 eager | 96.3% (387) | reference | | |

The port agreement matches the card (98.0% for Ollama 0.35 on the author's 300 items; here 99.75% on ours). The
latency numbers include the calibration client and are not comparable with experiment 07's two-order latency pass.
Ollama reads at most 20 options and 4,096 tokens per prompt (card); our items have at most 6 options.

## Caveats

- **402 items is below what the tool needs for 1%.** The author says a 1% target needs about 1,000 labelled items or
  more; with per-type thresholds it is about 300 error-free FIT decisions per type, so a mixed set needs more. Every
  "1%: none" above is this limit, not a property of the models.
- **Small CERT side.** 124 decisions (18 score): one error moves a CERT error rate by 1-3 points and ECE by up to
  0.02-0.05; `analysis_out.txt` lists the LOFO "floor" to show how large chance ECE is at this size.
- **Score is small.** 43 items (25 FIT, 18 CERT), all from experiment 04; its temperature is blended and it never gets
  a threshold of its own.
- **Labels are model-checked**, not human-labelled (experiments 03/04: written cases, labels checked by two LLM
  annotators; experiment 03's two disputed items left out). Frontier models find most items easy.
- **One run per model.** The hash split is fixed; another split would give other thresholds at this size. The learning
  curve shows the seed spread for subsets.
- **One option order**, as served by default. Experiment 07's main rows used two orders and `CALIBRATION.o2.json`.
- **ECE bins.** The tool's 10 bins here, 8 bins in experiments 03-07.
- **Not the author's benchmark.** The blog's numbers are on `LocalLLaMA/typed-decisions` with omni-mini; ours are
  402 Polish business decisions with five models.
- **Tool detail.** For format-2 files the per-type "ECE on CERT shipped" line of the report uses the type temperature
  and ignores the shipped choice bucket temperature that basal-serve applies (2.0-mini choice: 0.060 in the type line,
  0.080 as served, which the bucket line shows). Our tables use the as-served value.

## Spend

$0. No API calls; everything ran locally.

## Files

- `build_labelled.py` -> `labelled_all.jsonl` (402), `labelled_e03.jsonl`, `labelled_e04.jsonl`, `items_index.csv`
  (id, set, family, type, option count, FIT/CERT side)
- `run_fit.sh` (one `basal-calibrate` engine run per model), `log_fit_<model>.txt` (the tool's full report),
  `log_report_<model>.txt` (`--report-only`, from the rows), `log_report_strict_basal-omni-1.0-max.txt`
- `rows/rows_<model>.jsonl`: the tool's `--save-rows` output (uncalibrated probabilities per decision; refit with
  `basal-calibrate rows/rows_<model>.jsonl --from-rows`), incl. the two Ollama ports
- `cal/CALIBRATION.custom_<model>.json` (the fitted files), `cal/shipped/` (the shipped files compared with)
- `analyze.py` -> `analysis_out.txt` (every table above and more), `summary.json`; `check_vs_exp07.py` ->
  `check_vs_exp07.txt`
- `smoke_act.sh`, `smoke_act_*.json`, `log_serve_*.txt` (serving the fitted file, `--strict-calibration`), Ollama:
  `smoke_ollama_omni-mini.txt`, `log_serve_ollama_*.txt`, `log_ollama_pull_*.txt`

```bash
python3 build_labelled.py
bash run_fit.sh omni-max omni-mini max 4.5B mini            # about 6 minutes on the M5 Max
~/basal-bench-env/bin/python analyze.py > analysis_out.txt  # no model needed
```
