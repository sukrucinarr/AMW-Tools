<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/docpilot-logo-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/docpilot-logo-light.svg">
    <img alt="DocPilot" src="docs/assets/docpilot-logo-light.svg" height="72">
  </picture>
</p>

<p align="center">
  <strong>Production Agentic RAG over SEC 10-K Filings</strong> — citation-verified financial Q&amp;A with hybrid BM25 + FAISS retrieval, TypeSafe Jev routing, LangGraph Corrective-RAG, and an AST-safe calculator.
</p>

<p align="center">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-0d1117?style=flat-square&logo=python&logoColor=38bdf8" />
  <img alt="LangGraph" src="https://img.shields.io/badge/LangGraph-Corrective_RAG-0d1117?style=flat-square&logo=langchain&logoColor=10b981" />
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-SSE_Streaming-0d1117?style=flat-square&logo=fastapi&logoColor=34d399" />
  <img alt="React 19" src="https://img.shields.io/badge/React_19-TypeScript_%2B_Vite-0d1117?style=flat-square&logo=react&logoColor=61dafb" />
  <img alt="Docker Compose" src="https://img.shields.io/badge/Docker-API_%2B_Nginx_Web-0d1117?style=flat-square&logo=docker&logoColor=38bdf8" />
  <a href="LICENSE">
    <img alt="License: MIT" src="https://img.shields.io/badge/License-MIT-0d1117?style=flat-square&logo=opensourceinitiative&logoColor=818cf8" />
  </a>
</p>

---

DocPilot answers factual, analytical, and cross-company financial questions over SEC Form 10-K filings with strict chunk-level citations (`[TICKER-YEAR-ITEM-NNNN]`), mathematical AST tool execution, SQLite conversation/checkpoint persistence, and verbatim refusal when evidence is absent.

---

## Agentic State Machine

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/docpilot-agent-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/docpilot-agent-light.svg">
    <img alt="DocPilot Corrective-RAG Agentic State Machine (Animated Flow)" src="docs/assets/docpilot-agent-light.svg" width="100%">
  </picture>
</p>

## Tech Stack Architecture

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/docpilot-stack-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/docpilot-stack.png">
    <img alt="DocPilot System Tech Stack" src="docs/assets/docpilot-stack.png" width="100%">
  </picture>
</p>

---

## Getting Started

### Requirements

- **Python 3.11+**
- **Node.js 20+** (for the React web UI in `web/`, or Docker Compose)
- An **[OpenRouter](https://openrouter.ai/keys)** API key and a descriptive `SEC_USER_AGENT` email (required by SEC EDGAR fair-access policy)

### Installation & Configuration

```bash
git clone https://github.com/adarshshukla4312/docpilot.git
cd docpilot

python -m venv .venv
source .venv/bin/activate   # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt

cp .env.example .env        # fill in OPENROUTER_API_KEY and SEC_USER_AGENT
```

Core variables in [`.env.example`](.env.example):

| Variable | Purpose |
|---|---|
| `OPENROUTER_API_KEY` | LLM generation, routing, and evaluation via OpenRouter |
| `OPENROUTER_MODEL` | Primary generation model (default: `openai/gpt-4o-mini`) |
| `SEC_USER_AGENT` | Required SEC EDGAR identifier (e.g., `DocPilot research you@example.com`) |
| `DOCPILOT_DATA_DIR` | Directory for downloaded filings, indices, and SQLite DB (default: `data`) |
| `DOCPILOT_API_HOST`, `DOCPILOT_API_PORT` | FastAPI server host and port (default: `0.0.0.0:8000`) |

### Ingest & Index SEC 10-K Filings

```bash
# 1. Rate-limited download from SEC EDGAR (NVDA, AMD, AAPL, MSFT, TSLA)
python scripts/download_filings.py --years 1

# 2. Section-aware parse, chunk, and build Pure-NumPy BM25 + FAISS indices
python scripts/build_index.py
```

### Quick Start

**CLI queries:**

```bash
# Fast single-shot cited RAG
python scripts/ask.py "What was NVIDIA's revenue for fiscal year 2026?" --mode rag

# Multi-hop Corrective-RAG agent with AST calculator
python scripts/ask.py "Compare NVIDIA's and AMD's data center revenue in their latest filings" --mode agent
```

**FastAPI + React 19 Web UI (local dev):**

```bash
# Terminal 1 — FastAPI backend (Swagger at http://localhost:8000/docs)
uvicorn docpilot.api.main:app --host 0.0.0.0 --port 8000

# Terminal 2 — React 19 + Vite + Tailwind v4 UI (proxies /api to :8000)
cd web && npm install && npm run dev
```

**Docker Compose (API + Nginx React Web):**

```bash
docker compose up --build
```

- **Web UI:** `http://localhost:3000`
- **REST API & OpenAPI Docs:** `http://localhost:8000/docs`

---

## Key Capabilities

- **SEC EDGAR Native Ingestion** (`docpilot/ingest/`): Automated CIK resolution, minimum-interval rate limiting (0.15 s between requests, ~6.7 req/s under the SEC 10 req/s cap), and section-isolated HTML/PDF parsing that preserves financial tables as pipe-delimited Markdown.
- **Hybrid Retrieval + Reranking** (`docpilot/retrieval/`):
  - **Pure-NumPy BM25** with Lucene/Elasticsearch IDF $\ln\!\left(1 + \frac{N - df + 0.5}{df + 0.5}\right)$ (always non-negative).
  - **FAISS `IndexFlatIP`** over L2-normalized 384-d `BAAI/bge-small-en-v1.5` vectors.
  - **Reciprocal Rank Fusion** ($k_{\text{rrf}} = 60$) + **Cross-Encoder reranking** (`cross-encoder/ms-marco-MiniLM-L-6-v2`) over the top 25 candidates.
- **Hallucination-Resistant Prompting** (`docpilot/rag/`): Anti-Lost-in-the-Middle chunk reordering (`[1, 3, 5, 4, 2]`), strict regex citation validation `[TICKER-YEAR-ITEM-NNNN]` (stripping unverified markers), and fail-closed verbatim refusal (*"I couldn't find this in the filings."*).
- **TypeSafe Jev Auto-Routing & LangGraph Corrective-RAG** (`docpilot/agent/`):
  - **Auto Mode**: Routes simple fact lookups to fast RAG, multi-hop comparisons to the LangGraph agent, and short-circuits off-topic queries without retrieval.
  - **Corrective-RAG Graph**: Query planner, relevance grader with up to 2 rewrite retries, AST-safe math calculator (blocking `__import__`, builtins, and attribute access), and groundedness verifier backed by SQLite `SqliteSaver` checkpoints.
- **Full-Stack Delivery** (`docpilot/api/`, `web/`): FastAPI with Server-Sent Events (SSE) token & reasoning-step streaming, SQLite chat persistence, and a React 19 + TypeScript + Tailwind v4 interface with collapsible, clickable source citations.

---

## Evaluation & Benchmarks

DocPilot includes a 50-question evaluation harness (`evals/`) spanning fact lookups, calculations, section summaries, cross-company comparisons, and unanswerable refusal probes across five retrieval/agent configurations.

### Retrieval-Only Ablation (Provisional — `evals/gold_draft.jsonl`, `k = 5`)

Reproduced from [`evals/results_retrieval_2026-11-21/retrieval_only.json`](evals/results_retrieval_2026-11-21/retrieval_only.json) across 45 answerable questions with ticker/year filtering:

| Config | Retriever | Recall@5 | MRR |
| :--- | :--- | :---: | :---: |
| **A** | Pure-NumPy BM25 | 0.622 | 0.436 |
| **B** | Dense FAISS (`bge-small-en-v1.5`) | 0.622 | 0.440 |
| **C** | Hybrid RRF ($k=60$) | 0.711 | 0.514 |
| **D** | Hybrid RRF + Cross-Encoder Rerank | **0.733** | **0.566** |

> **Transparency note:** `gold_draft.jsonl` is generated from verified chunks and awaits full human review; the end-to-end 5-configuration LLM matrix (`evals/results/results.md`) is queued for a clean re-run after parser and gold-set fixes. Full provenance and caveats are documented in [KNOWN_ISSUES.md](KNOWN_ISSUES.md).

---

## Testing

```bash
pytest
```

The test suite (`tests/`) spans 22 test modules covering unit, retrieval, agent tool safety, API streaming, and adversarial boundary checks.

## Project Structure

```text
docpilot/
├── docpilot/
│   ├── config.py        # Pydantic v2 settings
│   ├── ingest/          # SEC EDGAR client, HTML/PDF parser, recursive chunker
│   ├── retrieval/       # Pure-NumPy BM25, FAISS dense index, RRF, Cross-Encoder
│   ├── rag/             # Baseline RAG, context reordering, citation validator
│   ├── agent/           # Jev Auto router, LangGraph state machine, AST calculator
│   └── api/             # FastAPI REST & SSE streaming endpoints + SQLite persistence
├── web/                 # React 19 + TypeScript + Vite + Tailwind v4 UI + Nginx Dockerfile
├── evals/               # Recall@k, MRR, faithfulness, ablation & matrix runners
├── scripts/             # download_filings.py, build_index.py, ask.py
├── tests/               # Unit, API, and adversarial test suites
├── docs/assets/         # Logo SVGs, stack diagrams, ExcaliFlow animated SVGs
├── Dockerfile           # API container image
├── docker-compose.yml   # Two-service deployment (API :8000 + React/Nginx :3000)
└── KNOWN_ISSUES.md      # Transparent log of limitations & engineering trade-offs
```

## Known Limitations

For a full, transparent record of engineering trade-offs (cross-year 10-K comparative tables, CPU cross-encoder latency, SEC EDGAR rate limits, and evaluation caveats), see [KNOWN_ISSUES.md](KNOWN_ISSUES.md).

## License

Released under the [MIT License](LICENSE).
