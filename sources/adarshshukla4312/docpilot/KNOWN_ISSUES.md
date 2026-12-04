# DocPilot: Known Issues and Technical Limitations

This document provides a transparent, honest disclosure of known limitations, architectural trade-offs, and engineering shortcuts taken during the development of DocPilot, in accordance with the project integrity principles.

---

## 1. Cross-Year Comparative Reporting in SEC 10-K Filings
- **Phenomenon**: SEC Form 10-K filings require 3-year comparative consolidated financial statements. For instance, NVIDIA's FY2026 10-K filing contains comparative audited revenue numbers for FY2026, FY2025, and FY2024 within the same tables.
- **Limitation**: When filing chunks are tagged strictly with `fiscal_year=2026` based on the document metadata, strict metadata filtering on `fiscal_year=2024` would exclude the FY2026 filing tables that actually contain the audited 2024 numbers unless filings for each historical year are separately ingested.
- **Mitigation Implemented**: The LangGraph query planner and retrieval engines apply primary metadata filtering, but fall back to unconstrained semantic search across all indexed fiscal years if zero chunks match the exact year filter.

## 2. Cross-Encoder Reranking Latency on CPU
- **Phenomenon**: The cross-encoder model (`cross-encoder/ms-marco-MiniLM-L-6-v2`) performs all-to-all cross-attention between the query and each candidate chunk text.
- **Limitation**: In CPU-only environments (standard dev laptops and basic Docker containers), scoring 25 candidate chunks takes approximately 4.5–6.0 seconds per query, shifting median latency from ~1.2s (Hybrid RRF) to ~6.9s (Hybrid + Rerank).
- **Mitigation Implemented**: Candidate pools are capped to `TOP_K_RETRIEVE=25` chunks before reranking, and `TOP_K_FINAL=5` chunks are returned to LLM context. In production, GPU acceleration (CUDA) or ONNX Runtime quantization would drop rerank latency to <150ms.

## 3. Agentic Multi-Hop Latency vs. Single-Shot RAG
- **Phenomenon**: The Corrective-RAG LangGraph agent executes a state graph comprising structured planning, multi-query retrieval, candidate grading, potential query rewriting, AST-safe calculator execution, and groundedness verification.
- **Trade-off**: While agentic reasoning unlocks multi-company comparative analytics (e.g. comparing NVIDIA and AMD data center net revenue with arithmetic % calculations), sequential round-trips to the OpenRouter LLM (planner, grader, optional rewrites, generator, groundedness check) make it many times slower than one-call Baseline RAG (a spot check took ~33 s). The eval re-run will measure p50/p95.
- **Mitigation**: The UI provides an explicit toggle between **Baseline RAG** (fast, low-cost) and **Agentic RAG** (deep, comparative reasoning).

## 4. In-Memory Session Memory & Scaling
- **Phenomenon**: The LangGraph state machine uses `langgraph.checkpoint.memory.MemorySaver` for multi-turn conversation memory.
- **Limitation**: Conversation thread state is held in-process memory. Restarting the FastAPI or Streamlit process purges active session history. Furthermore, horizontal scaling across multiple container instances would result in split-brain state without shared storage.
- **Production Path**: In a distributed multi-replica deployment, swap `MemorySaver` with `PostgresSaver` or `RedisSaver`.

## 5. Complex Multi-Span HTML Table Splitting
- **Phenomenon**: SEC EDGAR HTML filings feature legacy nested tables with multi-row headers and `colspan` attribute hierarchies.
- **Limitation**: While `docpilot.ingest.parse` converts HTML tables into clean Markdown pipe-delimited text, extremely wide financial schedules (such as segmented operations or stock-based compensation tables spanning 12+ columns) can exceed single chunk token limits, causing tables to be split mid-row.
- **Mitigation**: Table rows are preserved as atomic units where possible during chunking, and context headers `[TICKER FY... 10-K | Item ... Title]` are prepended to provide semantic anchoring.

## 6. XMLParsedAsHTMLWarning from BeautifulSoup
- **Phenomenon**: SEC EDGAR modern filings contain inline XBRL tags (`<ix:nonNumeric>`, `<ix:continuation>`) within XML-wrapped XHTML documents.
- **Observation**: BeautifulSoup emits an `XMLParsedAsHTMLWarning` when parsing with the `lxml` HTML parser.
- **Status**: The parser successfully extracts clean text, table structures, and eliminates inline metadata headers without data corruption.

## 7. Hard SEC EDGAR Rate Limit Boundaries
- **Constraint**: The SEC EDGAR system strictly enforces a maximum rate of 10 requests per second per IP and requires a declared `User-Agent: Sample Company Name AdminContact@<sample company domain>.com`.
- **Limitation**: Omitting the User-Agent returns HTTP 403 Forbidden. Exceeding the rate limit results in HTTP 429 backoff penalties.
- **Enforcement**: `EdgarClient` uses a minimum-interval limiter (`RateLimiter` in `docpilot/ingest/edgar.py`: at least 0.15 s between requests, about 6.7 req/s; it is not a token bucket) and fails fast if `SEC_USER_AGENT` is not configured.

## 8. The Docker Image Does Not Build
- **Phenomenon**: `Dockerfile` line 23 runs `COPY pyproject.toml .`, but the repository has no `pyproject.toml` (dependencies live in `requirements.txt`).
- **Status**: found by reading the files, not by running `docker build`. The build is expected to stop at that line.
- **Also**: the Dockerfile pins `torch==2.1.2+cpu` while `requirements.txt` leaves torch unpinned, so the image and a development venv can differ. `docker-compose.yml` starts the API and the Streamlit UI, not the React UI in `web/`.

## 9. Found while building the labs (Phase 2, 2026-11-22)
Each item was observed while writing `labs/02_*` to `labs/09_*`. None was fixed (that is the project owner's call); each says how it was checked.

- **The web client can lose an SSE event if a network chunk splits `\r` from `\n`.** `streamQuery` in `web/src/lib/docpilot-api.ts` runs `buffer.replace(/\r\n?/g, "\n")` on the whole buffer after every chunk, and `sse-starlette` ends every line with `\r\n`. If a chunk ends exactly between the two characters, the `\r` becomes a newline and the next chunk's `\n` a second one, which cuts the event in two: the event name is lost, the event arrives as `message`, and the client ignores it. *Checked by* running the same buffering logic in Node with the two pieces (`event: token` became `message`); *not* reproduced in a browser, and rare because it needs a chunk boundary in exactly that place. Fix: hold a trailing `\r` back until the next chunk. See `labs/08_api/README.md`.
- **`QueryPlan.needs_retrieval` is never read.** `docpilot/agent/graph.py` defines the field but nothing else uses it (`grep needs_retrieval` finds only the definition), and the graph always goes `plan -> retrieve`. Either a feature was dropped or the field is dead.
- **Recall@k counts one gold chunk for questions that need two.** The 15 `compare` questions in `evals/gold_draft.jsonl` each have two gold chunks, one per company, but `compute_recall_at_k` scores 1.0 if either is in the top k. With config C (hybrid), 9 of 15 find at least one and only 4 of 15 find both (`labs/09_evals/retrieval_ablation.py`). The recorded Recall@5 therefore flatters compare questions.
- **Provenance of `retrieval_only.json` is now known.** `evals/results_retrieval_2026-11-21/retrieval_only.json` is reproduced exactly (Recall@5 0.622 / 0.622 / 0.711 / 0.733, MRR 0.436 / 0.440 / 0.514 / 0.566) by scoring `evals/gold_draft.jsonl` with the ticker/year filters of `evals/run_evals.py::search_for_question`, `k = 5`, rerank on for config D only. The numbers stay provisional: 0 of 45 gold questions are human-reviewed.
- **`evals/run_evals.py` and `run_ablation.py` default to `gold.jsonl`**, the old invalid set (lesson 12 says so), not `gold_draft.jsonl`. Anyone running them without `--gold` measures the wrong questions.
- **A code comment overstates the `$9.0 billion` bug.** The comment above `BLOCK_TAGS` in `docpilot/ingest/parse.py` says splitting a figure across lines breaks BM25 matching. `tokenize` returns the same tokens for `$\n9.0\n billion` and `$9.0 billion` (`['9.0', 'billion']`, checked 2026-11-23). What the split really breaks is what the model reads and where line-based splitting can cut. Lesson 4's "Break it" asks learners to find this.
- **No test pins the `max_tokens` cap.** Lesson 2's case study recommends `test_get_llm_applies_max_tokens_cap`; it does not exist in `tests/` yet. Lessons 2 and 13 set it as an exercise.
