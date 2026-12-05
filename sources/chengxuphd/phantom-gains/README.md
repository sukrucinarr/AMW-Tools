# Phantom Gains: Auditing Self-Improvement Against a Measured Null

Code, evaluation records and analysis for a transition-level audit of self-training in
language models. Every number, table and figure in the paper is recomputed from the files
in this repository by the scripts in `analysis/`; none is transcribed by hand.

> **Paper:** *Phantom Gains: Auditing Self-Improvement Against a Measured Null*.
> arXiv:2608.20290 — https://arxiv.org/abs/2608.20290

## The result in one paragraph

Tracking which individual problems a model gains and loses means differencing two noisy
estimates, and the events of interest sit exactly where that error bites hardest. Auditing
three rounds of rank-32 LoRA self-training on Qwen3-8B against a frozen control pushed
through the identical pipeline, we found **seven measurement failures**, each of which
would have inverted a reported finding. Two are standard practice: a ledger built on a
single greedy decode gives an *untrained* model a corruption-to-learning ratio of 1.5, and
the expansion statistic in current use assigns that same model a rate of **0.280**. The
natural threshold repair does not survive replication either — over the 110 frozen
comparisons a multi-arm design already contains, its null is 0.058 [0.038, 0.078] rather
than zero. Replacing it with a per-problem exact test against a pooled baseline under FDR
control, the corrected audit finds that external distillation improves problems the base
model rarely reaches (8–11 of 22 per seed) while three forms of self-training do not (0–2),
and a logistic model rejects the reading that this follows from distillation's larger
overall gain (β = 1.91, p < 10⁻⁸). On the ten problems the base model never reaches at all
the comparison is *not* significant, so the claim is about rarely-reached problems and not
about expansion. Self-training meanwhile corrupts 88–106 of 1,163 band problems against a
design-matched floor of 8, more than half of those events larger than any solve-rate change
a frozen model produced across twenty independent comparisons.

## Reproducing the paper

No API access, GPU or network required — the analysis runs from the released records.

```bash
pip install -e ".[analysis,dev]"
./scripts/reproduce.sh
```

That runs the test suite, prints the cross-method ledger against its noise floors,
rebuilds every cached result, and regenerates all nine figures and the LaTeX tables.
Individually:

```bash
python -m ledger.compare                              # the ledger, against matched floors
python -m ledger.uncertainty --runs star-hbl,ttrl-hbl # bootstrap intervals over problems
python -m ledger.costs                                # spend and tokens by run

python analysis/cache_build.py                        # results/ -> analysis/cache/
python analysis/nulls.py                              # the measured nulls (F2, F7)
python analysis/expansion_test.py                     # the threshold-free per-problem test
python analysis/ladder.py                             # the matched AIME ladder (Table 2)
python analysis/sensitivity.py                        # decision rules, interaction, power
python analysis/table_compute.py                      # the compute table (Appendix H)
python analysis/fig2_expansion.py                     # and the other fig*.py
```

`analysis/cache/*.json` is committed, so any single script runs without first rebuilding
the cache. `analysis/sensitivity.py` is the one stage that needs SciPy and statsmodels.

## Layout

```
src/ledger/            the audit framework
  ledger.py            state transitions, CLR, expansion rate, noise floor
  evaluate.py          pass@k sweeps, cost projection, resume, spend gate
  compare.py           cross-method table; refuses a mismatched noise floor
  uncertainty.py       bootstrap intervals over problems
  records.py           the record schema, and the released per-problem form
  methods/             STaR, majority-vote SFT, majority-vote policy gradient, distillation
  controls/            no-op noise floor, batch-invariance test, out-of-domain probes
  data/                benchmark and evolution-stream construction
  grading/             answer extraction, equivalence, grader validation
  backends/            sampling and LoRA training

analysis/              every number in the paper, and the code that produces it
  cache_build.py       reduces results/ to the counts the figures read
  nulls.py             frozen nulls for each statistic, over every frozen pair
  expansion_test.py    per-problem exact test against a pooled baseline, FDR-controlled
  ladder.py            the matched AIME ladder
  sensitivity.py       decision-rule, interaction, replicate-count and power analyses
  probes.py            out-of-domain probes, with cluster-robust intervals
  rl_seeds.py          the policy-gradient arm's three seeds
  robustness.py        z and k sweeps, effect sizes, seed comparison
  fig*.py              the nine figures
  make_tables*.py      the LaTeX tables, emitted rather than typed
  tables/              their output; the paper's copies add formatting, not numbers

data/subsets/          the three evaluation sets, frozen and committed
results/               per-problem records for all released runs
figures/               generated PDFs
tests/                 offline test suite
scripts/               reproduce.sh, and the reduction that produced results/
```

## The released records

`results/` holds the records for all **48 runs** of the study — 3.44M generations and 5.30B
tokens in total, reduced to 19 MB. `results/<run>/records.jsonl` is **per-problem**: for
each (checkpoint, method, mode, problem), how many samples were drawn, how many were
correct, how many hit the token cap, and the tokens and cost they consumed.
`results/run_index.json` summarises every run.

```json
{"t": 0, "method": "star", "mode": "sampled", "problem_id": "mathtrain/test/algebra/1017",
 "n": 128, "correct": 71, "truncated": 19, "prompt_tokens": 8064,
 "completion_tokens": 160432, "cost_usd": 0.09314, "backend": "tinker:Qwen/Qwen3-8B"}
```

Every metric in the paper is a function of these counts, so they reproduce all reported
results exactly, and `ledger.records.read_records` expands them back into the per-sample
records the analysis modules expect. The underlying **per-sample** records — one line per
generation, including the generated text — total roughly 15 GB and are impractical to
distribute here; they are available on request and matter only if you wish to re-grade with
a different verifier. `scripts/compact_records.py` is the reduction that produced this
directory, so the two forms can be checked against each other.

Runs also carry the small metadata the analysis reads: `audit.json` (configuration and
per-round training statistics) and, for the policy-gradient seeds, `train.log`, whose
per-round diagnostics are the subject of Appendix D.

## What the framework measures

For each problem and checkpoint, $k$ samples give a solve rate. States are discretised with
a hysteresis band of half-width $z\sqrt{1/4k}$ — the worst-case binomial standard error —
so a problem must move further than ordinary sampling jitter before it is recorded as
changing state. Differences between consecutive states give per-problem transitions:
*learned*, *corrupted*, *recovered*, *transient*, *oscillating*, or stable. **CLR** is
corrupted over learned: problems destroyed per problem gained.

Whether a newly solved problem is new capability is a separate question, and the statistic
the literature uses to answer it does not survive its own null. The replacement is in
`analysis/expansion_test.py`: pool every independent evaluation of the untrained model into
one baseline (eleven on AIME, 1,408 draws per problem), test each problem's endpoint count
against it with a one-sided Fisher exact test under FDR control, and hold out one baseline
replicate to measure what the test returns when nothing has changed. It returns zero on all
eleven.

## Three design choices worth adopting

**Records are the only primary artifact.** Nothing is computed during evaluation. Every
sample is written once and every metric derived afterwards, so an analysis choice can be
revised without repeating an expensive sweep — and sampling need not be reproducible for
the analysis on top of it to be.

**Controls before treatments, matched to the arm.** `controls/noop.py` re-evaluates a
*frozen* model through the identical pipeline, so every transition it reports is an
artifact by construction. Floors are benchmark-specific, and `compare.py` raises rather
than compare a run against a floor measured on different problems. A floor also needs the
arm's number of checkpoints and an interval: the band's two-checkpoint floor of 4/5 becomes
a median of 10/8 once matched, which is the difference between clearing it by 21× and by
13×.

**Claims are gated on evidence, in code.** `compare.py` will not print "corrupts more than
it learns" unless the count clears the floor *and* a binomial test separates the ratio from
1. `build_ledger` refuses a $k$ so small that the hysteresis band makes transitions
undetectable. Guards of this kind caught six inverted conclusions during the study.

## The seven failure modes

Each was encountered here, on a run named in the paper, and each would have supported a
confident and wrong result.

| | Failure | Would have concluded | Control that catches it |
|---|---|---|---|
| **F1** | single-decode ledger | "a frozen model has CLR = 1.5" | frozen floor + a solve-rate estimator |
| **F2** | one-success expansion threshold | "self-training expands 0.143 of AIME" | a measured null for the statistic |
| **F3** | fixed token cap | "distillation is the most destructive arm" | log truncation per checkpoint |
| **F4** | underpowered ledger | "the two methods do not differ" | a prior power analysis |
| **F5** | a single training seed | "majority-vote corrupts less than STaR" | at least three seeds, scored on the same problems |
| **F6** | underpowered probe | "self-training erodes refusal by 10 points" | size the probe before believing it |
| **F7** | a null measured once | "the m ≥ 2 threshold has a null of zero" | every arm's checkpoint 0 is a replicate |

Five need no new experiments: they are re-analyses of records a careful study already
holds. `analysis/nulls.py` and `analysis/sensitivity.py` are those re-analyses.

## Evaluation sets

| Set | Problems | Base solve rate | Purpose |
|---|---|---|---|
| MATH-500 subset | 200 | 0.806 | comparability with prior work; thoroughly contaminated |
| AIME 2025+2026 | 60 | 0.175–0.180 | 2026 half post-dates the backbone's cutoff; carries the expansion claims |
| Difficulty band | 1,163 | 0.552 | constructed for corruption sensitivity; no base-unreached problems by construction |

The difficulty band is selected from held-out MATH training problems whose solve rate falls
in [0.25, 0.75] under a $k{=}8$ profile independent of the $k{=}128$ evaluation that serves
as checkpoint 0, so selection cannot bias transition counts. `data/subsets/` contains all
three, frozen.

## Running new experiments

Requires access to a hosted LoRA training and sampling service; install the `tinker` extra
and set `TINKER_API_KEY`. Point `LEDGER_RUNS_DIR` at a working directory so new per-sample
records do not mix with the released ones.

```bash
export LEDGER_RUNS_DIR=$PWD/runs

# Measure the noise floor first — it gates interpretation of everything after.
python -m ledger.controls.noop --backend tinker --benchmark hardband-l \
  --model Qwen/Qwen3-8B --n-problems 1163 --k 128 --n-checkpoints 4

# Then an audit arm.
python -m ledger.methods.star --benchmark hardband-l --eval-problems 1163 \
  --k 128 --rounds 3 --run-id star-new --approved
```

Runs projected above a configurable threshold refuse to start without `--approved`
(`config.LARGE_CALL_THRESHOLD_USD`). Cost projections are per-benchmark, because mean
completion length varies by nearly 4× across evaluation sets.

## Citation

```bibtex
@misc{xu2026phantom,
  title         = {Phantom Gains: Auditing Self-Improvement Against a Measured Null},
  author        = {Cheng Xu and Nan Yan and Liming Chen and M-Tahar Kechadi},
  year          = {2026},
  eprint        = {2608.20290},
  archivePrefix = {arXiv},
  primaryClass  = {cs.AI},
  url           = {https://arxiv.org/abs/2608.20290}
}
```

## License

Apache License 2.0. See [`LICENSE`](LICENSE).
