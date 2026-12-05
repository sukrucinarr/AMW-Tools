# Results (150 SQuAD 2.0 questions, LLM=gemini-3.5-flash-lite)

| variant | n | correct % | hallucinated % | missed (said NOT_FOUND but answer existed) % | unanswerable correctly refused % | right section retrieved % | median overhead ms |
|---|---|---|---|---|---|---|---|
| baseline | 150 | 87.3 | 5.3 | 7.3 | 88.0 | 96.0 | 172.0 |
| jev_cite@0.8 | 150 | 86.7 | 5.3 | 8.0 | 88.0 | 96.0 | 0.0 |
| jev_cite@any | 150 | 87.3 | 5.3 | 7.3 | 88.0 | 96.0 | 0.0 |
| jev_gate@0.3 | 150 | 87.3 | 5.3 | 7.3 | 88.0 | 96.0 | 0.0 |
| jev_gate@0.5 | 150 | 86.7 | 5.3 | 8.0 | 88.0 | 96.0 | 0.0 |
| jev_gate@0.7 | 150 | 85.3 | 5.3 | 9.3 | 88.0 | 96.0 | 0.0 |
| jev_rerank | 150 | 88.0 | 6.7 | 5.3 | 86.0 | 96.0 | 1.0 |
| jev_rerank_noul | 150 | 90.0 | 6.0 | 4.0 | 86.0 | 98.0 | 5.0 |
| jev_route | 150 | 72.7 | 3.3 | 24.0 | 94.0 | 69.0 | 1.0 |
| jev_route_beam | 150 | 80.7 | 6.0 | 13.3 | 86.0 | 83.0 | 2.0 |

- **hallucinated** = gave an answer that is wrong, or answered an unanswerable question (lower is better)
- **missed** = said NOT_FOUND when the answer was available (the cost of being cautious)
- **median overhead ms** = retrieval + Jev time before the LLM (baseline row includes its LLM call)
