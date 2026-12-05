# Experiment 01: Does Jev reduce hallucination in RAG?

**Date:** 19–20 Sep 2026 · **Author:** Aryan Chauhan · **Status:** complete

## Question

TypeSafe released **Jev** on 15 Sep 2026: a "System One" model that cannot write text but returns fast, cheap, calibrated decisions (choice / score / yes-no probability) at $0.042 per million input tokens.

IBM Research's work on structure-aware retrieval ([STAIR, arXiv 2609.03874](https://arxiv.org/abs/2609.03874)) argues that using a document's structure (table of contents → section) retrieves the right section more often than plain search.

The idea tested here: **use Jev to make the decisions in a sectioned RAG system.** Which section is relevant, does the retrieved text contain the answer, and does the quoted source support the answer. The question is whether that reduces made-up answers.

## Setup

- **Data:** SQuAD 2.0 dev set: 1,204 Wikipedia paragraphs ("sections") in 35 articles. 150 questions sampled (seed 7): 100 answerable, **50 deliberately unanswerable**.
- **Answering model:** `gemini-3.5-flash-lite`. It must answer only from the retrieved sections and copy a verbatim quote, or reply `NOT_FOUND`.
- **Quote check:** if the quote is not actually in the retrieved text (plain string matching), the answer is turned into `NOT_FOUND`.
- **Jev version:** `jev-1.13.0`.
- **Baseline retrieval:** BM25 + `bge-small-en-v1.5` embeddings (reciprocal-rank fusion) → `ms-marco-MiniLM-L-6-v2` cross-encoder → top 3.

| Setup | What Jev does |
|---|---|
| baseline | nothing |
| jev_gate@T | before answering: "do these passages explicitly contain the answer?" If the probability is below T → NOT_FOUND |
| jev_cite@T | after answering: does the quoted section *support / contradict / say nothing about* the answer? ([TypeSafe citation-check cookbook](https://docs.typesafe.ai/cookbooks/citation_check)) |
| jev_rerank | one Choice over the top-20 candidates, fused with the cross-encoder |
| jev_rerank_noul | one yes/no score per question–passage pair, sorted ([TypeSafe re-ranking cookbook](https://docs.typesafe.ai/cookbooks/rerank_typesafe)) |
| jev_route | pick the article, then the section (table-of-contents style routing, greedy) |
| jev_route_beam | same, keeping the top 3 articles open ([hierarchical classification cookbook](https://docs.typesafe.ai/cookbooks/hierarchical_classification)) |

## Results (150 questions)

| Setup | Correct | Hallucinated | Wrongly said "not found" | Trick questions refused | Right section retrieved |
|---|---|---|---|---|---|
| **baseline** | 87.3% | **5.3%** | 7.3% | 88% | 96% |
| jev_gate@0.3 / 0.5 / 0.7 | 87.3 / 86.7 / 85.3% | 5.3% | 7.3 / 8.0 / 9.3% | 88% | 96% |
| jev_cite@0.8 | 86.7% | 5.3% | 8.0% | 88% | 96% |
| jev_rerank | 88.0% | 6.7% | 5.3% | 86% | 96% |
| **jev_rerank_noul** | **90.0%** | 6.0% | **4.0%** | 86% | **98%** |
| jev_route | 72.7% | 3.3% | 24.0% | 94% | 69% |
| jev_route_beam | 80.7% | 6.0% | 13.3% | 86% | 83% |

*Hallucinated* = a wrong answer, or any answer to an unanswerable question. With 150 questions, one question ≈ 0.7 points, so differences of 1–2 points are within noise.

## Findings

1. **Structured RAG with forced quoting did most of the work.** Retrieving sections and requiring a verbatim, string-checked quote brought hallucination down to 5.3%, and 88% of trick questions were correctly refused. No Jev needed.
2. **Jev as a hallucination checker added nothing on this data.** Neither the pre-answer gate nor the post-answer citation check removed a single hallucination. At stricter thresholds they only blocked 1–4 correct answers. On all 8 remaining errors, Jev agreed with the wrong answer (gate probability 0.82–0.98, citation verdict "supports" at 0.95–1.0). Examples:
   - *"What is another name for a firebox?"* (unanswerable) → "combustion chamber"
   - *"What defenses respond to pathogens in a specific way?"* (unanswerable) → "adaptive immune system"

   SQuAD 2.0's unanswerable questions are adversarially close to the text, and Jev reads them the same way the answering model does.
3. **Jev as a pairwise re-ranker was the only improvement:** +2.7 points correct and +2 points retrieval recall. It's promising, but small at this sample size.
4. **Table-of-contents routing lost to plain search.** Greedy routing found the right section 69% of the time and beam routing 83%, against 96% for the baseline. Its lower hallucination rate comes from refusing often (24% of answerable questions missed). Unlike IBM's STAIR, Jev was not fine-tuned on the corpus, and Wikipedia's two-level title → paragraph structure is much shallower than a book's table of contents.

## Limitations

- One dataset (clean Wikipedia), 150 questions, one answering model.
- No comparison yet against dedicated groundedness checkers (MiniCheck, HHEM, Granite Guardian) or an LLM judge.
- Latency was not measured reliably: the run was resumed from cache after interruptions, so cached calls report ~0 ms.
- "Hallucination" in TypeSafe's and STAIR's claims means *outputting an option that doesn't exist*, which both guarantee. It is not the same as a wrong answer, which is what this experiment measures.

## Cost

About **$0.10** for Jev (~4,150 calls) and a few cents for Gemini (~470 calls).

## Reproduce

Files in this folder:
- `run_eval.py`: the exact script used.
- `per_question.jsonl`: every answer, retrieved sections and Jev score, per question and setup.
- `summary.md`: the results table.
- `raw_api_responses.zip`: all raw Jev and Gemini responses. Unzip them into `.cache/` to replay the run with no API calls.

## Next

Combine rather than compete: IBM-style structure retrieval + hybrid search → Jev pairwise re-rank → quote-forced answer. Test on IBM's SearchTome benchmark (real books with real tables of contents), where structure should matter more.
