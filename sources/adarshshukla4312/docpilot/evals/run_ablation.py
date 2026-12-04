"""Chunk Size Ablation Experiment for DocPilot.

Evaluates retrieval metrics (Recall@5 and MRR) on Config D (Hybrid RRF + Cross-Encoder rerank)
across chunk sizes: 500 vs 1000 (baseline) vs 1500 tokens.
Per BUILD_SPEC.md §8.3: Retrieval metrics only (no LLM generation, free of cost).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
import shutil
import tempfile
import time
from typing import Any

import pandas as pd

from docpilot.config import settings
from docpilot.ingest.chunking import chunk_sections, format_context_header
from docpilot.ingest.parse import parse_file
from docpilot.retrieval.bm25 import BM25Index
from docpilot.retrieval.dense import DenseIndex
from docpilot.retrieval.embedder import Embedder
from docpilot.retrieval.retriever import Hit, Retriever
from evals.metrics import compute_mrr, compute_recall_at_k
from evals.run_evals import GOLD_FILE, load_gold_questions

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("docpilot.evals.ablation")


def build_temporary_index(raw_dir: Path, temp_dir: Path, chunk_size: int, overlap: int) -> tuple[int, Retriever]:
    """Builds a temporary BM25 and FAISS dense index for a specific chunk size."""
    temp_dir.mkdir(parents=True, exist_ok=True)
    manifest_file = raw_dir / "manifest.json"
    manifest: dict[str, Any] = {}
    if manifest_file.is_file():
        raw_m = json.loads(manifest_file.read_text(encoding="utf-8"))
        if isinstance(raw_m, list):
            for item in raw_m:
                f_name = Path(item.get("file_path", "")).name
                if f_name:
                    manifest[f_name] = item
                if item.get("ticker"):
                    manifest[item["ticker"]] = item
        elif isinstance(raw_m, dict):
            manifest = raw_m

    all_chunks = []
    embedder = Embedder(model_name=settings.EMBEDDING_MODEL_NAME)

    filing_files = sorted(list(raw_dir.glob("*.htm*")) + list(raw_dir.glob("*.pdf")))
    logger.info("Chunking %d filings with chunk_size=%d, overlap=%d...", len(filing_files), chunk_size, overlap)

    for f_path in filing_files:
        meta = manifest.get(f_path.name, {})
        ticker = meta.get("ticker", f_path.name.split("_")[0])
        company = meta.get("company_name", ticker)
        fy = int(meta.get("fiscal_year", 2024))
        source_url = meta.get("source_url", f"https://www.sec.gov/Archives/{f_path.name}")

        sections = parse_file(f_path, ticker=ticker, fiscal_year=fy)
        chunks = chunk_sections(
            sections,
            company=company,
            source_url=source_url,
            chunk_size=chunk_size,
            overlap=overlap,
        )
        all_chunks.extend(chunks)

    logger.info("Generated %d chunks for chunk_size=%d", len(all_chunks), chunk_size)

    # Build BM25
    bm25 = BM25Index(k1=settings.BM25_K1, b=settings.BM25_B)
    corpus_texts = [c.text for c in all_chunks]
    chunk_ids = [c.chunk_id for c in all_chunks]
    bm25.fit(corpus_texts, chunk_ids=chunk_ids)
    bm25.save(temp_dir / "bm25.pkl")

    # Build FAISS Dense (automatically creates faiss.index and chunks.jsonl)
    dense_index = DenseIndex.build(all_chunks, embedder)
    dense_index.save(temp_dir)

    retriever = Retriever(index_dir=temp_dir, auto_load=True)
    return len(all_chunks), retriever


def run_ablation() -> None:
    questions = load_gold_questions(GOLD_FILE)
    answerable_q = [q for q in questions if q.get("type") != "unanswerable"]

    # Load baseline chunks for text comparison
    base_meta_path = settings.INDEX_DIR / "chunks.jsonl"
    base_chunks = {}
    if base_meta_path.is_file():
        with base_meta_path.open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    item = json.loads(line)
                    base_chunks[item["chunk_id"]] = item

    results = []

    # 1. Baseline Chunk Size 1000 (Existing index)
    logger.info("Evaluating Baseline chunk_size=1000...")
    base_retriever = Retriever(index_dir=settings.INDEX_DIR, auto_load=True)
    recalls_1000 = []
    mrrs_1000 = []
    t_start = time.perf_counter()
    for q in answerable_q:
        ticker = q.get("tickers", [None])[0] if q.get("tickers") else None
        fy = q.get("fiscal_year")
        hits = base_retriever.search(
            query=q["question"],
            k=settings.TOP_K_FINAL,
            mode="hybrid",
            rerank=True,
            ticker=ticker,
            fiscal_year=fy,
        )
        ret_cids = [h.chunk.chunk_id for h in hits]
        recalls_1000.append(compute_recall_at_k(ret_cids, q.get("gold_chunk_ids", []), k=5))
        mrrs_1000.append(compute_mrr(ret_cids, q.get("gold_chunk_ids", [])))

    base_lat = (time.perf_counter() - t_start) / len(answerable_q) * 1000.0
    results.append({
        "chunk_size": 1000,
        "chunk_count": len(base_chunks),
        "recall5": round(float(pd.Series(recalls_1000).mean()), 4),
        "mrr": round(float(pd.Series(mrrs_1000).mean()), 4),
        "latency_ms": round(base_lat, 1),
    })

    # 2. Chunk Size 500 and 1500 in temporary directories
    for c_size, c_overlap in [(500, 75), (1500, 200)]:
        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_path = Path(tmp_dir)
            total_chunks, temp_retriever = build_temporary_index(
                raw_dir=settings.RAW_DIR,
                temp_dir=temp_path,
                chunk_size=c_size,
                overlap=c_overlap,
            )

            recalls = []
            mrrs = []
            t_eval_start = time.perf_counter()
            for q in answerable_q:
                gold_ids = q.get("gold_chunk_ids", [])
                gold_texts = [base_chunks[gid]["text"] for gid in gold_ids if gid in base_chunks]
                gold_items = [base_chunks[gid]["item"] for gid in gold_ids if gid in base_chunks]
                ticker = q.get("tickers", [None])[0] if q.get("tickers") else None
                fy = q.get("fiscal_year")

                hits = temp_retriever.search(
                    query=q["question"],
                    k=settings.TOP_K_FINAL,
                    mode="hybrid",
                    rerank=True,
                    ticker=ticker,
                    fiscal_year=fy,
                )

                # Check relevance: same ticker/fy/item and overlapping text with gold chunks
                relevant_ranks = []
                for rank_idx, h in enumerate(hits, 1):
                    is_rel = False
                    for g_txt, g_itm in zip(gold_texts, gold_items):
                        if h.chunk.item == g_itm and (g_txt[:100] in h.chunk.text or h.chunk.text[:100] in g_txt):
                            is_rel = True
                            break
                    if is_rel:
                        relevant_ranks.append(rank_idx)

                rec = 1.0 if any(r <= 5 for r in relevant_ranks) else 0.0
                mrr = (1.0 / relevant_ranks[0]) if relevant_ranks else 0.0
                recalls.append(rec)
                mrrs.append(mrr)

            eval_lat = (time.perf_counter() - t_eval_start) / len(answerable_q) * 1000.0
            results.append({
                "chunk_size": c_size,
                "chunk_count": total_chunks,
                "recall5": round(float(pd.Series(recalls).mean()), 4),
                "mrr": round(float(pd.Series(mrrs).mean()), 4),
                "latency_ms": round(eval_lat, 1),
            })

    ablation_df = pd.DataFrame(results).sort_values("chunk_size")
    ablation_md = ablation_df.to_markdown(index=False)
    print("\n" + "=" * 80)
    print(" CHUNK SIZE ABLATION RESULTS (Config D: Hybrid + Rerank) ")
    print("=" * 80)
    print(ablation_md)
    print("=" * 80 + "\n")

    # Append ablation table to evals/results/results.md
    res_md_path = settings.BASE_DIR / "evals" / "results" / "results.md"
    current_content = res_md_path.read_text(encoding="utf-8") if res_md_path.is_file() else ""
    updated_content = current_content + f"\n\n## Chunk Size Ablation (Config D - Retrieval Metrics Only)\n\n{ablation_md}\n"
    res_md_path.write_text(updated_content, encoding="utf-8")
    logger.info("Updated %s with chunk size ablation table.", res_md_path)


if __name__ == "__main__":
    run_ablation()
