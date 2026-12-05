<div align="center">

# Agastya RAG

### Structure-aware retrieval for AI agents.

**Find the right section, not just the closest chunk.**

Agastya helps AI agents search large, structured PDFs by preserving the chapters and sections that ordinary chunk-based retrieval often loses.

**Training-free retrieval · Local embeddings · MCP integration · Tested on an 8GB GPU**

[Quick start](#quick-start) · [How it works](#how-it-works) · [Benchmarks](#benchmarks) · [Agent setup](agent-instructions/agents/)

</div>

## Why Agastya?

A 600-page textbook or regulatory manual is not just a pile of paragraphs. Its chapter and section hierarchy provides context about where each fact belongs.

Traditional vector search splits that document into chunks and retrieves the most similar text. Agastya retains the document's structure, so retrieval can find **relevant sections with their original paths**.

- **Document-aware indexing.** Split PDFs along their embedded bookmarks rather than arbitrary page boundaries.
- **Semantic search.** Rank sections and chunks using EmbeddingGemma 2.
- **Traceable results.** Return section paths that agents can use when citing sources.
- **Local-first setup.** No fine-tuning for each new document collection.
- **Agent-ready.** Connect to Claude Code, Codex, Cursor, Hermes and other MCP clients.

Agastya also evaluates an experimental **hierarchical navigation + dense retrieval** pipeline. The currently shipped MCP `query` tool uses dense ranking; the benchmark hierarchy walk is **not yet integrated into the MCP server**.

## Quick start

### 1. Install

Python 3.10+ is required. The PyPI release is not published yet, so install from a checkout:

```bash
git clone https://github.com/cars3/agastya.git
cd agastya
python3 -m venv .venv
.venv/bin/python -m pip install .
```

On Windows, use `.venv\Scripts\python` in place of `.venv/bin/python`.

On first use, the embedder downloads `google/embeddinggemma-2` (approximately 1.5 GB; Hugging Face access may be required). CUDA is recommended. Apple Silicon can use MPS, and AMD GPUs can use a compatible ROCm PyTorch build. Set `GEMMA_DEVICE=cpu` to force CPU inference, which will be slower.

### 2. Check your environment

```bash
agastya doctor
```

Checks Python, PyTorch, the selected device, Transformers, embedding inference and decision backends. After the model is cached, this takes approximately 30 seconds.

### 3. Index your PDFs

```bash
agastya init ~/papers
```

Agastya reads PDFs in that folder, uses their embedded bookmarks to split them into sections, builds embeddings and creates an index under `~/papers/agastya_index/`. It also saves the active index configuration, so agents can query immediately after connecting.

**Important:** PDFs need embedded bookmarks. Documents without bookmarks fail with an explanation; documents whose text cannot be extracted are flagged with warnings.

Indexing can be repeated without starting over: unchanged books can be skipped and cached leaf vectors are stored in `leaf_vecs.npz`, invalidated using the document SHA-256.

Optional flags include `--out`, `--model` and `--skip-unchanged`.

### 4. Connect your agent

For Claude Code:

```bash
claude mcp add agastya -- /absolute/path/.venv/bin/agastya --mcp
```

For other clients, let Agastya print a client-specific configuration:

```bash
agastya install codex
agastya install cursor
agastya install hermes
agastya install gemini-cli
```

For Claude Desktop and Cursor, the installer supports writing the configuration directly:

```bash
agastya install claude-desktop --write
agastya install cursor --write
```

Supported client guides include **Claude Code, Claude Desktop, Codex, Cursor, opencode, Gemini CLI, Copilot CLI, Antigravity, Grok, Kimi and Hermes**. See [agent-instructions/agents/](agent-instructions/agents/).

For a generic stdio MCP client, use the executable path from your environment:

```json
{
  "mcpServers": {
    "agastya": {
      "command": "/absolute/path/.venv/bin/agastya",
      "args": ["--mcp"]
    }
  }
}
```

### 5. Ask a question

> Find the sections of my documents that explain access-control implementation requirements, and return their section paths.

Your agent can call `query` against the active index. It can also use `config` to build and activate another index from a conversation.

## What your agent can do

| MCP tool | Purpose |
| --- | --- |
| `query(question, leaf, relevant_match)` | Retrieve relevant chunks or whole sections with their paths. |
| `config(folder, model, out, parquet)` | Build and activate an index from an agent session. |
| `decide(state, questions, backend)` | Run typed decisions using a local or cloud decision backend. |

The search scores and optional relevance verdicts are **heuristics, not calibrated probabilities**.

For Parquet export, install the optional dependency:

```bash
pip install '.[parquet]'
```

## How it works

```text
PDF files
   |
   v
Read embedded outlines / bookmarks
   |
   v
Split into chapters and sections
   |
   v
Generate and cache embeddings
   |
   v
Rank sections and chunks for a question
   |
   v
Return passages + original section paths
```

The **research benchmark pipeline** can additionally navigate a hierarchy of section nodes, prune branches and combine structurally selected candidates with dense retrieval. That experimental hierarchy walk is separate from the current MCP `query` path.

Agastya's core idea is that **structure and semantics are complementary**: a hierarchy tells the retriever where information belongs, while embeddings help recover relevant material even when structural navigation misses it.

## Benchmarks

Agastya has been evaluated on SearchTome, a deep textbook and NIST SP 800-53. The full test configurations, failure cases and raw results are documented in [benchmarks/README.md](benchmarks/README.md) and [`results/`](results/).

| Evaluation metric | Reported result |
| --- | ---: |
| Gold-section recall across 6,005 benchmark queries | **89.1%** |
| Average candidate sections per query | **3.6** |
| NIST SP 800-53 leaf hit rate | **93.3%** at 5.5 leaves on average |
| NIST median latency | **0.40 s** |

### Enterprise compliance: NIST SP 800-53 Rev. 5

Evaluated on a structured corpus organized into 331 control sections.

| Retrieval system | Result |
| --- | --- |
| Dense EmbeddingGemma | 81.7% Recall@1 |
| Dense EmbeddingGemma | 93.3% Recall@3 |
| Agastya benchmark pipeline | 93.3% leaf hit at 5.5 leaves on average |

**Read these numbers carefully:** Recall@1, Recall@3 and leaf-hit-at-variable-candidate-count are not identical evaluation conditions. These results establish retrieval coverage, **not** downstream answer accuracy or hallucination rates. They also do not measure the currently shipped MCP hierarchy walk, since that integration is pending.

## Agastya vs. IBM STAIR

Both systems recognize that a document's hierarchy can improve retrieval. They differ in how they use it.

| | Agastya | IBM STAIR |
| --- | --- | --- |
| Approach | Inference-time structural navigation + dense retrieval | Fine-tuned generative index |
| Domain-specific index training | Not required | Required |
| Adding documents | Split and embed | Prepare/update trained index |
| Source trace | Explicit section paths and benchmark navigation logs | Generated section identifiers |
| Hardware focus | Tested on one 8GB GPU | Training infrastructure required |
| Main tradeoff | Flexible, training-free retrieval | Strong top-one performance on stable corpora |

For a stable collection where strict top-one retrieval is the priority, a trained index may be preferable. Agastya focuses on adapting to new structured document collections without a retraining pipeline.

## Optional: local decision model

Agastya also provides `decide`, a typed-decision tool for **choice**, **score** and **noul** questions.

The default local checkpoint is [amartya16/Agastya-RAG-2B](https://huggingface.co/amartya16/Agastya-RAG-2B), based on Qwen3.5-2B with an Unsloth decision head (Apache-2.0; approximately 4.6 GB). To prefetch it:

```bash
hf download amartya16/Agastya-RAG-2B
```

**Separate environments may be necessary.** The decision stack pins `transformers<=5.17.0`, while EmbeddingGemma 2 requires `transformers>=5.19`. Run the decision service from its own pinned environment and connect over HTTP:

```bash
# Run from the decision environment (see requirements-agastya-rag.txt)
python decision_model.py --serve --port 8000

# In the MCP server environment
export DECISION_URL=http://127.0.0.1:8000
```

If `DECISION_URL` is unset, the tool tries in-process execution where Unsloth is available. The alternative cloud backend is TypeSafe Jev; configure it through `TYPESAFE_API_KEY` (or `jev_key` in `.env`). `DECISION_MODEL_ID` and `DECISION_MODEL_DIR` select another Hugging Face model or local checkpoint.

## Current limitations

- **Bookmark-dependent ingestion.** PDFs without embedded outlines are not yet supported.
- **Dense retrieval often suffices for smaller documents.** On documents with only a few hundred sections, a hierarchy walk may add work without improving top-one accuracy.
- **Multi-document routing is difficult.** Combining six books under one imperfect hierarchy produced 44.5% walk set-hit; the combined pipeline recovered 88.0% recall at 11.8 sections per query. Separate titled hierarchies and routing performed better.
- **Hierarchy walking is not yet exposed through the MCP query tool.** The published benchmark pipeline and currently shipped MCP retrieval should not be conflated.
- **Not optimized for high throughput.** The benchmark hierarchy walk can require a Jev call at each level, increasing latency and dependency on an external service.
- **Two model environments.** The embedding and local decision model stacks currently have incompatible Transformers requirements.
- **Retrieval is not generation.** Good section recall does not guarantee a correct final answer.

## Development and evaluation

Benchmark entry points:

```bash
python benchmarks/bench_book.py --leaves data/books/<book>/leaves.jsonl --out data/books/<book>/bench
python benchmarks/bench_core.py --n 20 --queries data/books/<book>/bench_core.json
python benchmarks/bench_searchtome.py --full
```

`bench_searchtome.py` and `bench_library.py` currently require a `jev.py` client that is not included in this release. They exit with an explanatory message if it is missing. Book PDFs are not redistributed because the project does not hold the necessary rights.

### Repository guide

| Path | Description |
| --- | --- |
| `main.py` | CLI, index building and MCP server |
| `split_pdf.py` | Outline extraction and PDF splitting |
| `gemma.py` | Embedding, chunking and semantic ranking |
| `core.py` | Original retrieval pipeline and FastAPI `/ask` endpoint |
| `decision_model.py` | Typed decision backends and `/decide` service |
| `device.py` | Device selection |
| `agent-instructions/` | Agent instructions and connection guides |
| `benchmarks/` | Evaluation scripts and methodology |
| `results/` | Recorded benchmark outputs |
| `requirements-agastya-rag.txt` | Pinned decision-model environment |

For coding agents, start with [agent-instructions/AGENTS.md](agent-instructions/AGENTS.md). A reusable skill is available at [agent-instructions/SKILL.md](agent-instructions/SKILL.md).

## License

MIT. See [LICENSE](LICENSE).
