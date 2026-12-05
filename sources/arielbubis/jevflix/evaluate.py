"""Compare the pipeline with and without Jev on a synthetic query set.

    python evaluate.py                    # 50 queries, all three systems (needs TYPESAFE_API_KEY for C)
    python evaluate.py --n 20 --no-jev    # baselines only, fully offline
    python evaluate.py --queries eval/queries.jsonl --out eval/results.json

Writes eval/queries.jsonl (reusable, seeded) and eval/results.json (per-query + summary).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from movie_rec.agent_controller import AgentController
from movie_rec.config import PROJECT_ROOT, get_settings
from movie_rec.data_loader import load_movies
from movie_rec.evaluate import (
    SystemResult,
    build_query_set,
    format_table,
    load_query_set,
    run_jev_pipeline,
    run_retrieval_only,
    run_retrieval_regex,
    save_query_set,
    summarize,
)
from movie_rec.jev_client import JevClient, JevError
from movie_rec.llm_generator import TemplateGenerator
from movie_rec.vector_index import MovieVectorIndex, SentenceTransformerEmbedder


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--k", type=int, default=None, help="retrieval k (default from settings)")
    ap.add_argument("--queries", type=Path, default=PROJECT_ROOT / "eval" / "queries.jsonl")
    ap.add_argument("--out", type=Path, default=PROJECT_ROOT / "eval" / "results.json")
    ap.add_argument("--regen", action="store_true", help="regenerate query set even if file exists")
    ap.add_argument("--no-jev", action="store_true", help="skip system C (no API calls)")
    ap.add_argument("--mode", choices=["hybrid", "dense", "bm25"], default=None, help="retrieval mode (default from settings)")
    ap.add_argument(
        "--distinctive",
        action="store_true",
        help="build the synthetic set from rare keywords and skip franchise twins; writes eval/queries_v2.jsonl unless --queries given",
    )
    args = ap.parse_args()
    if args.distinctive and args.queries == PROJECT_ROOT / "eval" / "queries.jsonl":
        args.queries = PROJECT_ROOT / "eval" / "queries_v2.jsonl"

    s = get_settings()
    k = args.k or s.retrieval_k
    mode = args.mode or s.retrieval_mode
    catalog = load_movies(s.movies_csv, s.credits_csv)
    index = MovieVectorIndex.load_or_build(s.index_dir, catalog, SentenceTransformerEmbedder(s.embedding_model), mode=mode)

    if args.queries.exists() and not args.regen:
        queries = load_query_set(args.queries)[: args.n]
    else:
        queries = build_query_set(catalog, n=args.n, seed=args.seed, distinctive=args.distinctive)
        save_query_set(queries, args.queries)
    print(f"{len(queries)} queries  (k={k}, retrieval={mode})\n")

    results: dict[str, list[SystemResult]] = {"A": [], "B": [], "C": []}
    for q in queries:
        results["A"].append(run_retrieval_only(index, q, k))
        results["B"].append(run_retrieval_regex(index, q, k))

    failures = 0
    if not args.no_jev:
        if not s.typesafe_api_key:
            sys.exit("TYPESAFE_API_KEY not set; rerun with --no-jev for baselines only")
        jev = JevClient(api_key=s.typesafe_api_key, base_url=s.typesafe_base_url, model=s.jev_model)
        controller = AgentController(index, jev, TemplateGenerator(), retrieval_k=k, confidence_threshold=s.confidence_threshold)
        for i, q in enumerate(queries, 1):
            try:
                r = run_jev_pipeline(controller, index, q)
            except JevError as e:
                failures += 1
                print(f"  [{i}] Jev error {e.status_code}: {e.body[:160]}", file=sys.stderr)
                continue
            results["C"].append(r)
            hit = "HIT " if r.top1_id == q.target_id else "miss"
            print(f"  [{i:>3}] {hit} {r.path:<7} conf={r.confidence:.2f} {r.latency_ms:6.0f}ms  {q.target_title}")
        print()

    summaries = [summarize(v) for v in results.values() if v]
    for sm in summaries:
        if sm.system.startswith("C"):
            sm.failures = failures
    print(format_table(summaries))
    if failures:
        print(f"\nJev failures: {failures}")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(
            {"summary": [sm.model_dump() for sm in summaries], "results": {k_: [r.model_dump() for r in v] for k_, v in results.items()}},
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\nwrote {args.out}")


if __name__ == "__main__":
    main()
