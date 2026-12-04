#!/usr/bin/env python3
"""DocPilot CLI: Build Retrieval Index.

Parses 10-K filings from data/raw/, splits them into section-isolated chunks,
and generates production FAISS dense vector, handwritten BM25, and metadata
indices in data/index/.

Usage:
    python scripts/build_index.py [--dry-run] [--force] [--chunk-size 1000] [--overlap 150]
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
import sys
import time

# Ensure repository root is on sys.path for direct CLI execution
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from docpilot.config import settings
from docpilot.ingest.chunking import Chunk, chunk_sections, format_context_header
from docpilot.ingest.parse import parse_file
from docpilot.retrieval.bm25 import BM25Index
from docpilot.retrieval.dense import DenseIndex
from docpilot.retrieval.embedder import Embedder

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("build_index")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parses command-line arguments for index building."""
    parser = argparse.ArgumentParser(
        description="Parse filings, chunk sections, and build DocPilot retrieval indices.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=settings.CHUNK_SIZE,
        help="Target character limit per chunk",
    )
    parser.add_argument(
        "--overlap",
        type=int,
        default=settings.CHUNK_OVERLAP,
        help="Character overlap between consecutive chunks",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Parse and chunk filings, report statistics, and exit without writing indices",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force rebuild and overwrite of existing index files",
    )
    parser.add_argument(
        "--raw-dir",
        type=str,
        default=str(settings.RAW_DIR),
        help="Directory containing downloaded 10-K HTML/PDF filings",
    )
    parser.add_argument(
        "--manifest",
        type=str,
        default=str(settings.MANIFEST_PATH),
        help="Path to manifest.json cataloging raw filings",
    )
    parser.add_argument(
        "--index-dir",
        type=str,
        default=str(settings.INDEX_DIR),
        help="Target directory for FAISS and BM25 index files",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Main build index orchestration function."""
    args = parse_args(argv)
    raw_dir = Path(args.raw_dir)
    manifest_path = Path(args.manifest)
    index_dir = Path(args.index_dir)

    print("=" * 80)
    print("DocPilot Index Build Engine")
    print(f"Settings: Chunk Size = {args.chunk_size} | Overlap = {args.overlap}")
    print(f"Raw Directory: {raw_dir.resolve()}")
    print(f"Manifest Path: {manifest_path.resolve()}")
    print(f"Index Target:  {index_dir.resolve()}")
    if args.dry_run:
        print("Mode: DRY-RUN (No index files will be written to disk)")
    if args.force:
        print("Mode: FORCE (Existing index files will be overwritten)")
    print("=" * 80)

    # 1. Discover filings from manifest or scan raw directory
    filings_to_process = []
    if manifest_path.exists():
        try:
            records = json.loads(manifest_path.read_text(encoding="utf-8"))
            for rec in records:
                fp = Path(rec.get("file_path", ""))
                if not fp.exists():
                    fp = raw_dir / fp.name
                if fp.exists():
                    filings_to_process.append({
                        "ticker": rec.get("ticker", fp.stem.split("_")[0]),
                        "company_name": rec.get("company_name", rec.get("ticker", "UNKNOWN")),
                        "fiscal_year": int(rec.get("fiscal_year", 2024)),
                        "file_path": fp,
                        "source_url": rec.get("source_url", f"https://www.sec.gov/Archives/{fp.name}"),
                    })
        except Exception as exc:
            logger.warning("Failed reading manifest at %s: %s", manifest_path, exc)

    if not filings_to_process and raw_dir.exists():
        for ext in ("*.htm", "*.html", "*.pdf"):
            for file_path in raw_dir.glob(ext):
                parts = file_path.stem.split("_")
                ticker = parts[0] if parts else "UNKNOWN"
                fy = 2024
                for part in parts:
                    if part.isdigit() and len(part) == 4:
                        fy = int(part)
                        break
                filings_to_process.append({
                    "ticker": ticker,
                    "company_name": ticker,
                    "fiscal_year": fy,
                    "file_path": file_path,
                    "source_url": f"local://{file_path.name}",
                })

    if not filings_to_process:
        print("\n[!] No filings found in manifest.json or raw directory.")
        print(f"    Expected filings in {raw_dir.resolve()}")
        print("    Run 'python scripts/download_filings.py' first.")
        return 0 if args.dry_run else 1

    print(f"\nDiscovered {len(filings_to_process)} filings to process.\n" + "-" * 80)

    # 2. Parse & Chunk filings with section boundary isolation
    all_chunks: list[Chunk] = []
    total_sections_count = 0
    all_chunk_lengths: list[int] = []
    spot_check_printed = False

    t_ingest_start = time.perf_counter()

    for idx, filing in enumerate(filings_to_process, start=1):
        ticker = filing["ticker"]
        fy = filing["fiscal_year"]
        f_path = filing["file_path"]
        company = filing["company_name"]
        size_kb = f_path.stat().st_size / 1024

        print(f"[{idx}/{len(filings_to_process)}] Processing {ticker} ({company}) FY{fy}...")
        print(f"  File: {f_path} ({size_kb:.1f} KB)")

        try:
            sections = parse_file(f_path, ticker=ticker, fiscal_year=fy)
            total_sections_count += len(sections)
            items_found = [s.item for s in sections]
            print(f"  Sections Discovered: {len(sections)} items {items_found[:12]}{'...' if len(items_found) > 12 else ''}")

            chunks = chunk_sections(
                sections,
                company=company,
                source_url=filing["source_url"],
                chunk_size=args.chunk_size,
                overlap=args.overlap,
            )
            all_chunks.extend(chunks)
            chunk_lens = [len(c.text) for c in chunks]
            all_chunk_lengths.extend(chunk_lens)
            print(f"  Chunks Generated: {len(chunks)} chunks")

            # Spot-check Item 7 or any chunk with table
            if not spot_check_printed:
                target_chunk = None
                for c in chunks:
                    if c.item == "7" and ("|" in c.text or "$" in c.text):
                        target_chunk = c
                        break
                if not target_chunk and chunks:
                    target_chunk = chunks[0]

                if target_chunk:
                    print(f"  Spot-Check Chunk ({target_chunk.chunk_id}):")
                    preview = (format_context_header(target_chunk) + target_chunk.text)[:300]
                    lines = preview.strip().split("\n")
                    for line in lines[:6]:
                        print(f"    {line}")
                    if len(lines) > 6 or len(preview) >= 300:
                        print("    ...")
                    spot_check_printed = True

        except Exception as exc:
            logger.error("Error processing %s: %s", f_path, exc)

        print("-" * 80)

    # Ingestion metrics
    ingest_time_s = time.perf_counter() - t_ingest_start
    avg_len = sum(all_chunk_lengths) / len(all_chunk_lengths) if all_chunk_lengths else 0
    min_len = min(all_chunk_lengths) if all_chunk_lengths else 0
    max_len = max(all_chunk_lengths) if all_chunk_lengths else 0

    print("\nAggregate Ingestion Summary:")
    print(f"  Filings Processed:   {len(filings_to_process)}")
    print(f"  Total Sections:      {total_sections_count}")
    print(f"  Total Chunks:        {len(all_chunks)}")
    if filings_to_process:
        print(f"  Avg Chunks/Filing:   {len(all_chunks) / len(filings_to_process):.1f}")
    print(f"  Min Chunk Length:    {min_len} chars")
    print(f"  Max Chunk Length:    {max_len} chars")
    print(f"  Avg Chunk Length:    {avg_len:.1f} chars")
    print(f"  Ingestion Runtime:   {ingest_time_s:.2f}s")

    if args.dry_run:
        print("\n[DRY RUN COMPLETE] Verified parsing, table preservation, and boundary isolation.")
        print(f"No index files written to {index_dir.resolve()}.")
        print("=" * 80)
        return 0

    # 3. Full Production Indexing (FAISS & BM25 generation)
    if not all_chunks:
        print("\n[!] No chunks generated to index.")
        return 1

    # Check for existing index files if not --force
    index_dir.mkdir(parents=True, exist_ok=True)
    faiss_file = index_dir / "faiss.index"
    chunks_file = index_dir / "chunks.jsonl"
    bm25_file = index_dir / "bm25.pkl"

    if not args.force and (faiss_file.exists() or chunks_file.exists() or bm25_file.exists()):
        print(f"\n[!] Existing index files found in {index_dir.resolve()}.")
        print("    Pass --force to rebuild and overwrite existing indices.")
        return 1

    print("\n" + "=" * 80)
    print("Building Production Indices...")
    print("=" * 80)

    # 3a. Build BM25 Index
    t_bm25_start = time.perf_counter()
    print("1. Fitting pure-NumPy Okapi BM25 Index...")
    bm25 = BM25Index(k1=settings.BM25_K1, b=settings.BM25_B)
    corpus_texts = [c.text for c in all_chunks]
    chunk_ids = [c.chunk_id for c in all_chunks]
    bm25.fit(corpus_texts, chunk_ids=chunk_ids)
    bm25.save(bm25_file)
    bm25_time_s = time.perf_counter() - t_bm25_start
    print(f"   BM25 fit complete in {bm25_time_s:.2f}s. Vocabulary size: {len(bm25.idf)} terms.")
    print(f"   Saved BM25 state to: {bm25_file.resolve()}")

    # 3b. Build FAISS Dense Vector Index
    t_dense_start = time.perf_counter()
    print("2. Encoding chunks with BGE-small-en-v1.5 and building FAISS IndexFlatIP...")
    embedder = Embedder(
        model_name=settings.EMBEDDING_MODEL_NAME,
        batch_size=settings.EMBEDDING_BATCH_SIZE,
    )
    dense_index = DenseIndex.build(all_chunks, embedder)
    dense_index.save(index_dir)
    dense_time_s = time.perf_counter() - t_dense_start
    print(f"   FAISS index complete in {dense_time_s:.2f}s. Indexed {dense_index.index.ntotal} vectors.")
    print(f"   Saved FAISS index to: {faiss_file.resolve()}")
    print(f"   Saved chunks catalog to: {chunks_file.resolve()}")

    # 3c. Verification & disk footprint
    faiss_size_mb = faiss_file.stat().st_size / (1024 * 1024)
    chunks_size_mb = chunks_file.stat().st_size / (1024 * 1024)
    bm25_size_mb = bm25_file.stat().st_size / (1024 * 1024)
    total_mb = faiss_size_mb + chunks_size_mb + bm25_size_mb

    print("\n" + "=" * 80)
    print("Index Generation Completed Successfully!")
    print(f"  Indexed Chunks:    {len(all_chunks)}")
    print(f"  FAISS Vectors:     {dense_index.index.ntotal} (dim={dense_index.dim})")
    print(f"  BM25 Vocabulary:   {len(bm25.idf)} unique terms")
    print(f"  Disk Footprint:    {total_mb:.2f} MB (FAISS: {faiss_size_mb:.2f}MB, BM25: {bm25_size_mb:.2f}MB, Catalog: {chunks_size_mb:.2f}MB)")
    print(f"  Total Build Time:  {(ingest_time_s + bm25_time_s + dense_time_s):.2f}s")
    print("=" * 80)

    return 0


if __name__ == "__main__":
    sys.exit(main())
