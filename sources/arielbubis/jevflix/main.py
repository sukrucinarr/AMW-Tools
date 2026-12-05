"""CLI entry point: build/load the index, run the hybrid pipeline for a request.

    python main.py "fast-paced sci-fi heist under 120 minutes, nothing too gory"
    python main.py --no-llm "..."          # skip Claude, use template explanations
    python main.py --rebuild-index         # force re-embedding
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys

from movie_rec.agent_controller import AgentController
from movie_rec.config import get_settings
from movie_rec.data_loader import load_movies
from movie_rec.jev_client import JevClient
from movie_rec.llm_generator import ClaudeGenerator, TemplateGenerator
from movie_rec.vector_index import MovieVectorIndex, SentenceTransformerEmbedder


def build_controller(no_llm: bool = False, rebuild_index: bool = False) -> AgentController:
    s = get_settings()
    if not s.typesafe_api_key:
        sys.exit("TYPESAFE_API_KEY not set (see .env.example)")

    if rebuild_index and s.index_dir.exists():
        shutil.rmtree(s.index_dir)

    catalog = load_movies(s.movies_csv, s.credits_csv)
    mode = s.retrieval_mode  # type: ignore[assignment]
    index = MovieVectorIndex.load_or_build(s.index_dir, catalog, SentenceTransformerEmbedder(s.embedding_model), mode=mode)
    jev = JevClient(api_key=s.typesafe_api_key, base_url=s.typesafe_base_url, model=s.jev_model)

    if no_llm or not s.anthropic_api_key:
        generator = TemplateGenerator()
    else:
        generator = ClaudeGenerator(model=s.llm_model)

    return AgentController(
        index=index,
        jev=jev,
        generator=generator,
        retrieval_k=s.retrieval_k,
        confidence_threshold=s.confidence_threshold,
        max_options=s.max_jev_options,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Jevflix - hybrid movie recommendation engine")
    parser.add_argument("request", nargs="*", help="natural-language movie request")
    parser.add_argument("--no-llm", action="store_true", help="skip Claude; use template explanations")
    parser.add_argument("--rebuild-index", action="store_true")
    parser.add_argument("--json", action="store_true", help="emit full Recommendation as JSON")
    args = parser.parse_args()

    controller = build_controller(no_llm=args.no_llm, rebuild_index=args.rebuild_index)
    request = " ".join(args.request) or "Looking for a fast-paced sci-fi heist movie under 120 minutes, nothing too gory"

    rec = controller.recommend(request)

    if args.json:
        print(json.dumps(rec.model_dump(), indent=2, default=str))
        return

    print(f"\nRequest : {rec.user_request}")
    print(f"Status  : {rec.status} via {rec.path} path (confidence {rec.confidence:.2f})")
    if rec.movie:
        print(f"Movie   : {rec.movie.title} ({rec.movie.release_year}) - {rec.movie.runtime} min")
    print(f"\n{rec.message}\n")
    print("Shortlist:")
    for title, p in rec.shortlist:
        print(f"  {p:5.1%}  {title}")
    c = rec.constraints
    print(f"\nConstraints: max_runtime={c.max_runtime} avoid_graphic={c.avoid_graphic} specific={c.request_is_specific}")
    print(f"Candidates : {rec.candidates_retrieved} retrieved -> {rec.candidates_after_filter} after hard filter")
    t = rec.timings
    print(
        f"Latency    : retrieval {t.retrieval_ms:.0f} ms | jev constraints {t.jev_constraints_ms:.0f} ms | "
        f"jev recommend {t.jev_recommendation_ms:.0f} ms | generation {t.generation_ms:.0f} ms | total {t.total_ms:.0f} ms"
    )


if __name__ == "__main__":
    main()
