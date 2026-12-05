# Experiment 03: fixing over-refusal (and where Jev finally pays off)

**Date:** 20 Sep 2026 · **Author:** Aryan Chauhan · **Status:** complete

## Question

Experiment 02's pipeline refused to answer 17.5% of answerable questions — four times its hallucination rate.
Checking 26 of those refusals, **the answer was visible in the passages shown in 23 of them**. So the refusals were
behavioural, not a retrieval failure. Can they be fixed without letting hallucinations back in?

## Setup

Same 150 answerable + 50 unanswerable SearchTome questions, same hybrid retrieval and the same grading as
experiment 02. Four answering strategies:

| Strategy | What it does |
|---|---|
| `base` | experiment 02's prompt, 4 chunks per retrieved section |
| `prompt_v2` | prompt rewritten to reserve NOT_FOUND for topics the passages do not discuss |
| `retry_context` | on refusal, retry with 12 chunks per section |
| `jev_second_chance` | on refusal, ask Jev "is the answer in these passages?"; retry only if the probability ≥ 0.5 |

## Results

| Strategy | Correct | Hallucinated | Wrongly said "not found" | Unanswerable refused |
|---|---|---|---|---|
| base | 78.0% | **4.5%** | 17.5% | 100% |
| prompt_v2 | 77.5% | 7.5% | 15.0% | 100% |
| retry_context | 79.5% | 6.5% | 14.0% | 100% |
| **jev_second_chance** | **81.0%** | 5.5% | **13.5%** | 100% |

## Findings

1. **Jev's probabilities are genuinely calibrated for this job.** Of 85 refusals, Jev was asked whether the answer
   was really there:

   | | refusals | Jev said "answer is there" (≥0.5) | median probability |
   |---|---|---|---|
   | answerable (over-refusal) | 35 | **24** | **0.74** |
   | unanswerable (correct refusal) | 50 | **1** | **0.02** |

   That is a clean separation between "the model was too cautious" and "the answer genuinely isn't there", at
   about 200 ms and $0.0004 per check. This is the claim TypeSafe makes for Jev, and here it holds.

2. **Targeting the retry is what makes it work.** Retrying everything (`retry_context`) recovered 3 of 35
   over-refusals and added 2 points of hallucination. Retrying only what Jev flagged recovered 6 and added 1.

3. **Prompt wording was not the cause.** Loosening the prompt cut refusals slightly but raised hallucinations by 3
   points, the worst trade of the four.

4. **The remaining bottleneck is the retry itself, not the triage.** Of the 24 questions Jev correctly flagged as
   answerable, the retry still refused 16. Jev identified the problem; the small answering model could not solve it
   even with 3x the context.

5. **No strategy hallucinated on a single unanswerable question.** All four refused 50/50, so quote-forced
   answering remains the hallucination defence; this experiment only changes how often a real answer is lost.

## What this means

Across three experiments, this is the first setting where Jev beats doing nothing: **not as a guard that blocks
answers (experiment 01) and not as a retriever (experiment 02), but as a cheap triage that decides when a refusal
deserves a second, more expensive attempt.** It fits the pattern TypeSafe's own docs describe — a fast decision
inside a loop that code controls.

## Limitations

- 150 answerable questions: a 3-point gain is about 5 questions. Directional, not conclusive.
- The threshold (0.5) was not tuned; probabilities were not calibrated on held-out data.
- One retrieval stack, one answering model, one judge, one corpus (textbooks with generated questions).

## Next

The obvious follow-up: when Jev says "the answer is there", escalate to a **stronger model** instead of retrying
with the same small one. That tests whether Jev's triage can buy frontier-model accuracy at a fraction of the cost,
which is the practical version of this whole line of work.

## Files

- `run_exp03.py`, `run_eval.py`, `run_exp02.py`: the exact scripts.
- `exp03.md`, `exp03_per_question.jsonl`: results and per-question detail, including each refusal's Jev probability.
- `raw_api_responses.zip`: raw Jev and Gemini responses; unzip into `.cache/` to replay without API calls.
