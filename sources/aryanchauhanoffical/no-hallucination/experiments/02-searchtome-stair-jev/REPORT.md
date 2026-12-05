# Experiment 02: Does combining IBM's STAIR with search and Jev help?

**Date:** 20 Sep 2026 · **Author:** Aryan Chauhan · **Status:** complete

## Question

Experiment 01 found that table-of-contents style routing lost to ordinary search on Wikipedia. IBM's [STAIR](https://arxiv.org/abs/2609.03874) reports the opposite on books with real tables of contents, using a model fine-tuned per corpus. So: on book-like data, does **structure retrieval + ordinary search + Jev**, combined, beat any of them alone?

## Setup

- **Data:** the community rebuild of IBM's SearchTome ([SGK86/searchtome-subset](https://huggingface.co/datasets/SGK86/searchtome-subset)): 6 open textbooks, 1,476 ToC sections, questions generated per paragraph by Mixtral. IBM's own artifacts have expired, and this rebuild follows the paper's pipeline.
- **Real STAIR:** the rebuild ships its fine-tuned STAIR model's predictions. Re-running their evaluation reproduced 32.9% Recall@1 (they report 32.5%), so the trained model is in this comparison without a GPU.
- **Retrieval is within each question's book**, as in the paper. Sections are split into 200-word chunks; a section scores as its best chunk.
- **Answering:** `gemini-3.5-flash-lite`, answers of 1–2 sentences, only from the retrieved sections, with a verbatim quote that is string-checked against the source. A failed quote check becomes `NOT_FOUND`.
- **Grading:** `gemini-3.6-flash` compares each answer against the paragraph the question was written from.
- **Unanswerable questions:** test questions from a *different book in the same domain*, so the answer genuinely isn't in the searched book.

## Stage 1: finding the right section (518 questions)

| Method | Recall@1 | Recall@3 |
|---|---|---|
| **hybrid search** (BM25 + embeddings → cross-encoder) | 73.2% | **88.8%** |
| combined (STAIR + ToC routing + hybrid), cross-encoder re-rank | **73.4%** | 88.6% |
| jev_rerank (hybrid top 10, Jev pairwise) | 71.6% | 86.7% |
| combined, Jev re-rank | 71.2% | 87.6% |
| combined without STAIR, Jev re-rank | 71.2% | 87.3% |
| BM25 over whole sections | 70.3% | 85.5% |
| **Jev ToC routing** (zero-shot, beam 3) | 39.2% | 57.7% |
| **STAIR** (fine-tuned, top-1 only) | 36.5% | 36.5% |

Combining changed almost nothing: every combination landed within ~2 points of plain hybrid search, and Jev re-ranking was slightly *worse* than the cross-encoder here (the opposite of experiment 01).

## Stage 2: answers (150 answerable + 50 unanswerable)

| Pipeline | Correct | Hallucinated | Wrongly said "not found" | Unanswerable refused | Gold section in top 3 |
|---|---|---|---|---|---|
| **hybrid** | **78.0%** | **4.5%** | 17.5% | 100% | 90.0% |
| combined_jev | 72.5% | 6.5% | 21.0% | 100% | **92.0%** |

## Findings

1. **Better retrieval produced worse answers.** The combination put the gold section in the top 3 more often (92% vs 90%) yet answered fewer questions correctly (72.5% vs 78%). Of the 23 questions where the two pipelines disagreed, most follow one pattern: the gold section is ranked first in both, but the combination fills the other two slots with unrelated sections pulled in by STAIR or ToC routing, and the answering model then abstains.

   Where the gold section was retrieved, hybrid answered 81% of the time, the combination 76%. Hybrid's other two sections were more often neighbours of the gold section (0.93 of 2 from the same chapter vs 0.88): surrounding context helps, scattered context distracts.

2. **Retrieval recall is the wrong thing to optimise.** Recall@3 counts whether the right section is present. It says nothing about what the other slots do to the answer. That is the practical lesson from this experiment.

3. **Zero-shot Jev ToC routing (39.2%) beat the fine-tuned STAIR (36.5%) on Recall@1** — with no training, no GPU, and about $0.0004 per query. Both are far below ordinary search (73.2%). Note this rebuild's STAIR is much weaker than the paper's (32.5% vs 82.6% there), because it was trained for 1 epoch on 6 books.

4. **Zero hallucinations on unanswerable questions, for both pipelines.** Every one of the 50 cross-book questions was refused. Quote-forced answering plus a string check is a strong defence when the question is genuinely about material that isn't there.

5. **The real cost is over-refusal, not invention.** Both pipelines wrongly said "not found" on 17–21% of answerable questions, roughly four times their hallucination rate.

## Limitations

- The rebuild's questions reuse their source section's wording, which favours keyword search and makes structure retrieval look worse than in IBM's paper. The paper's own BM25 number was much lower (59.5%).
- This STAIR is a weak reproduction (1 epoch, 6 books), so "STAIR loses" here is not a verdict on the published system.
- STAIR predictions exist only for the 575 sampled test questions, so the unanswerable questions were run without the STAIR arm.
- One answering model, one judge model, 518 retrieval / 200 answer questions.

## Cost

Well under $1 in total: about 40k cached Jev calls at $0.042/M input tokens, plus Gemini answering and grading.

## Files

- `run_exp02.py`, `run_eval.py`: the exact scripts.
- `stage1.md`, `retrieval_per_question.jsonl`: retrieval results, per question.
- `stage2.md`, `answers_per_question.jsonl`: answers, quotes, verdicts, per question.
- `raw_api_responses.zip`: raw Jev and Gemini responses; unzip into `.cache/` to replay without API calls.

## Conclusion across both experiments

Across SQuAD 2.0 (experiment 01) and SearchTome (experiment 02), the thing that reduced hallucination was **forcing the answer to quote its source and checking the quote**, not any Jev component and not table-of-contents routing. Jev earned its place as a **re-ranker** on clean Wikipedia data (+2.7 points) but not on textbooks. Adding more retrieval sources raised recall and lowered answer quality.
