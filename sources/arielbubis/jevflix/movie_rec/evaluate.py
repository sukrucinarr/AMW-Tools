"""Offline evaluation: pipeline WITH Jev vs WITHOUT Jev on a synthetic query set.

Systems compared
  A  retrieval_only    FAISS top-1, no constraint handling                    (no Jev)
  B  retrieval_regex   FAISS + regex runtime/gore parse + hard filter, top-1   (no Jev)
  C  retrieval_jev     full pipeline: FAISS -> Jev constraints -> Jev Choice   (Jev)

Query set
  Sample well-known movies (vote_count >= min_votes), build a natural-language request from
  genres + keywords + a random runtime / gore constraint. Target = source movie. Caveat: queries
  are derived from the target's own metadata, so absolute hit rates are optimistic; the
  comparison between systems on identical queries is what matters.

Metrics per system
  hit@1, hit@5, constraint_violation_rate, mean/p95 latency, Jev token usage.
"""

from __future__ import annotations

import json
import random
import re
import statistics
import time
from collections import Counter
from pathlib import Path
from typing import Sequence

from pydantic import BaseModel, Field

from movie_rec.agent_controller import AgentController, Constraints, apply_hard_constraints, _is_graphic
from movie_rec.data_loader import Movie
from movie_rec.vector_index import MovieVectorIndex

# --------------------------------------------------------------------------- #
# Query set
# --------------------------------------------------------------------------- #

RUNTIME_PHRASES: dict[int | None, list[str]] = {
    90: ["under 90 minutes", "something short, 90 minutes tops", "no longer than an hour and a half"],
    120: ["under two hours", "under 120 minutes", "nothing over 2 hours"],
    150: ["under two and a half hours", "not longer than 150 minutes"],
    None: ["", "", "length doesn't matter"],
}
GORE_PHRASES = ["nothing too gory", "not too violent or graphic", "no gore please", "family-friendly violence level"]
OPENERS = ["Looking for a", "I want a", "Recommend me a", "In the mood for a", "Any good"]
# TMDB tagging noise that no human would type
JUNK_KEYWORDS = {"aftercreditsstinger", "duringcreditsstinger", "independent film", "woman director", "3d", "imax"}


class EvalQuery(BaseModel):
    query: str
    target_id: int
    target_title: str
    max_runtime: int | None = None
    avoid_graphic: bool = False


def build_query_set(
    movies: Sequence[Movie],
    n: int = 50,
    seed: int = 42,
    min_votes: int = 300,
    distinctive: bool = False,
    max_keyword_df: int = 20,
) -> list[EvalQuery]:
    """``distinctive=True`` reduces label ambiguity at the source: only keywords that occur in at most
    ``max_keyword_df`` films are used (so the query points at few films), and targets with a franchise
    twin in the catalog (same base title) are skipped."""
    rng = random.Random(seed)
    pool = [m for m in movies if (m.vote_count or 0) >= min_votes and m.genres and len(m.keywords) >= 2 and m.runtime]
    rng.shuffle(pool)
    keyword_df: Counter[str] = Counter(k.lower() for m in movies for k in m.keywords)
    base_counts: Counter[str] = Counter(base_title(m.title) for m in movies)
    out: list[EvalQuery] = []
    for m in pool:
        if len(out) >= n:
            break
        if distinctive and base_counts[base_title(m.title)] > 1:
            continue  # franchise twin exists; the query could never separate them
        # pick a runtime cap the target actually satisfies (so the target is a valid answer)
        caps = [c for c in (90, 120, 150) if m.runtime <= c]
        cap = rng.choice(caps + [None]) if caps else None
        avoid = rng.random() < 0.4 and not _is_graphic(m)
        genres = " ".join(g.lower() for g in m.genres[:2])
        usable = [k for k in m.keywords if k.lower() not in JUNK_KEYWORDS]
        if distinctive:
            usable = [k for k in usable if keyword_df[k.lower()] <= max_keyword_df]
        if len(usable) < 2:
            continue
        kws = rng.sample(usable, k=min(3, len(usable)))
        parts = [f"{rng.choice(OPENERS)} {genres} movie about {', '.join(kws)}"]
        if m.top_cast and rng.random() < 0.3:
            parts.append(f"starring {m.top_cast[0]}")
        rp = rng.choice(RUNTIME_PHRASES[cap])
        if rp:
            parts.append(rp)
        if avoid:
            parts.append(rng.choice(GORE_PHRASES))
        query = ", ".join(parts) + "."
        out.append(EvalQuery(query=query, target_id=m.movie_id, target_title=m.title, max_runtime=cap, avoid_graphic=avoid))
    return out


def save_query_set(queries: Sequence[EvalQuery], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(q.model_dump_json() for q in queries) + "\n", encoding="utf-8")


def load_query_set(path: Path) -> list[EvalQuery]:
    return [EvalQuery.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


# --------------------------------------------------------------------------- #
# Miss classification (used by analyze.py)
# --------------------------------------------------------------------------- #

_SEQUEL_RE = re.compile(
    r"\s*(:.*|-\s.*|\bpart\s+\w+\b.*|\b(?:ii|iii|iv|v|vi|\d+)\b.*|\band the\b.*|\breturns\b.*|\bresurrection\b.*)$",
    re.I,
)


def base_title(title: str) -> str:
    """'Scream 3' -> 'scream', 'Nanny McPhee and the Big Bang' -> 'nanny mcphee', 'The Hangover Part II' -> 'the hangover'."""
    t = title.strip().lower()
    stripped = _SEQUEL_RE.sub("", t).strip()
    return stripped or t


def query_keywords(query: str) -> list[str]:
    """Keywords a synthetic query was built from ('... movie about k1, k2, k3, <constraints>'). [] for natural queries."""
    if " about " not in query:
        return []
    tail = query.split(" about ", 1)[1]
    return [k.strip().rstrip(".").lower() for k in tail.split(",")[:3] if k.strip()]


def classify_miss(query: str, target: Movie, pick: Movie, top5_ids: Sequence[int]) -> str:
    """twin  - pick shares >=2 of the query's keywords with the target, or has the same base title
    near  - target sits at rank 2-3 of the shortlist
    blind - anything else (the judge had no usable signal)"""
    if base_title(pick.title) == base_title(target.title):
        return "twin"
    qk = set(query_keywords(query))
    if qk:
        pick_kw = {k.lower() for k in pick.keywords}
        if len(qk & pick_kw) >= 2:
            return "twin"
    else:
        shared = {k.lower() for k in pick.keywords} & {k.lower() for k in target.keywords}
        if len(shared) >= 3:
            return "twin"
    if target.movie_id in list(top5_ids)[:3]:
        return "near"
    return "blind"


# --------------------------------------------------------------------------- #
# No-Jev baselines
# --------------------------------------------------------------------------- #

_RUNTIME_RE = re.compile(
    r"(?:under|less than|no longer than|not longer than|nothing over|tops|max(?:imum)?)\D{0,20}?(\d{2,3})\s*(?:min|minutes)?"
    r"|(\d{2,3})\s*(?:min|minutes)\s*(?:tops|max)"
    r"|under\s+(?:two|2)\s*(?:and a half\s*)?hours?"
    r"|(?:an? )?hour and a half"
)
_GORE_RE = re.compile(r"(nothing|not) too (gory|violent|graphic)|no gore|family[- ]friendly", re.I)


def regex_constraints(query: str) -> Constraints:
    q = query.lower()
    max_rt: int | None = None
    m = _RUNTIME_RE.search(q)
    if m:
        num = m.group(1) or m.group(2)
        if num:
            max_rt = int(num)
        elif "two and a half" in m.group(0):
            max_rt = 150
        elif "hour and a half" in m.group(0):
            max_rt = 90
        else:
            max_rt = 120
    avoid = bool(_GORE_RE.search(q))
    return Constraints(max_runtime=max_rt, avoid_graphic=avoid)


class SystemResult(BaseModel):
    system: str
    query: str
    target_id: int
    top1_id: int | None
    top5_ids: list[int]
    latency_ms: float
    violated: bool
    path: str = "n/a"
    confidence: float | None = None
    jev_input_tokens: int = 0
    jev_output_tokens: int = 0
    target_in_topk: bool | None = None  # retrieval recall@k (system A only)


def _violates(movie: Movie | None, q: EvalQuery) -> bool:
    if movie is None:
        return False
    if q.max_runtime is not None and movie.runtime is not None and movie.runtime > q.max_runtime:
        return True
    return q.avoid_graphic and _is_graphic(movie)


def run_retrieval_only(index: MovieVectorIndex, q: EvalQuery, k: int) -> SystemResult:
    t0 = time.perf_counter()
    res = index.retrieve_top_k(q.query, k=k)
    ids = [c.movie.movie_id for c in res.candidates]
    top1 = res.candidates[0].movie if res.candidates else None
    return SystemResult(
        system="A_retrieval_only", query=q.query, target_id=q.target_id, top1_id=ids[0] if ids else None,
        top5_ids=ids[:5], latency_ms=(time.perf_counter() - t0) * 1000, violated=_violates(top1, q),
        target_in_topk=q.target_id in ids,
    )


def run_retrieval_regex(index: MovieVectorIndex, q: EvalQuery, k: int) -> SystemResult:
    t0 = time.perf_counter()
    res = index.retrieve_top_k(q.query, k=k)
    cons = regex_constraints(q.query)
    filtered = apply_hard_constraints([c.movie for c in res.candidates], cons) or [c.movie for c in res.candidates]
    ids = [m.movie_id for m in filtered]
    return SystemResult(
        system="B_retrieval_regex", query=q.query, target_id=q.target_id, top1_id=ids[0] if ids else None,
        top5_ids=ids[:5], latency_ms=(time.perf_counter() - t0) * 1000, violated=_violates(filtered[0] if filtered else None, q),
    )


def run_jev_pipeline(controller: AgentController, index: MovieVectorIndex, q: EvalQuery) -> SystemResult:
    by_title = {m.title: m.movie_id for m in index.movies}
    rec = controller.recommend(q.query)
    top5 = [by_title[t] for t, _ in rec.shortlist if t in by_title]
    top1 = rec.movie.movie_id if rec.movie else (top5[0] if top5 else None)
    usage_in = usage_out = 0
    for resp in getattr(controller, "last_jev_responses", []):
        if resp.usage:
            usage_in += resp.usage.input_tokens or 0
            usage_out += resp.usage.output_tokens or 0
    top1_movie = next((m for m in index.movies if m.movie_id == top1), None)
    return SystemResult(
        system="C_retrieval_jev", query=q.query, target_id=q.target_id, top1_id=top1, top5_ids=top5,
        latency_ms=rec.timings.total_ms, violated=_violates(top1_movie, q), path=rec.path,
        confidence=rec.confidence, jev_input_tokens=usage_in, jev_output_tokens=usage_out,
    )


# --------------------------------------------------------------------------- #
# Aggregation
# --------------------------------------------------------------------------- #


class SystemSummary(BaseModel):
    system: str
    n: int
    hit_at_1: float
    hit_at_5: float
    constraint_violation_rate: float
    mean_latency_ms: float
    p95_latency_ms: float
    fast_path_rate: float | None = None
    mean_confidence: float | None = None
    jev_tokens_total: int = 0
    failures: int = 0
    recall_at_k: float | None = None


def summarize(results: Sequence[SystemResult]) -> SystemSummary:
    n = len(results)
    lat = sorted(r.latency_ms for r in results)
    p95 = lat[min(n - 1, int(0.95 * n))] if n else 0.0
    conf = [r.confidence for r in results if r.confidence is not None]
    paths = [r.path for r in results if r.path != "n/a"]
    return SystemSummary(
        system=results[0].system if results else "?",
        n=n,
        hit_at_1=sum(r.top1_id == r.target_id for r in results) / n if n else 0.0,
        hit_at_5=sum(r.target_id in r.top5_ids for r in results) / n if n else 0.0,
        constraint_violation_rate=sum(r.violated for r in results) / n if n else 0.0,
        mean_latency_ms=statistics.fmean(lat) if n else 0.0,
        p95_latency_ms=p95,
        fast_path_rate=(sum(p == "fast" for p in paths) / len(paths)) if paths else None,
        mean_confidence=statistics.fmean(conf) if conf else None,
        jev_tokens_total=sum(r.jev_input_tokens + r.jev_output_tokens for r in results),
        recall_at_k=(sum(bool(r.target_in_topk) for r in results) / n) if n and results[0].target_in_topk is not None else None,
    )


def format_table(summaries: Sequence[SystemSummary]) -> str:
    cols = ["system", "n", "hit@1", "hit@5", "recall@k", "violation", "mean ms", "p95 ms", "fast%", "conf", "jev tok"]
    rows = [cols]
    for s in summaries:
        rows.append([
            s.system, str(s.n), f"{s.hit_at_1:.1%}", f"{s.hit_at_5:.1%}",
            "-" if s.recall_at_k is None else f"{s.recall_at_k:.1%}", f"{s.constraint_violation_rate:.1%}",
            f"{s.mean_latency_ms:.0f}", f"{s.p95_latency_ms:.0f}",
            "-" if s.fast_path_rate is None else f"{s.fast_path_rate:.0%}",
            "-" if s.mean_confidence is None else f"{s.mean_confidence:.2f}",
            str(s.jev_tokens_total),
        ])
    widths = [max(len(r[i]) for r in rows) for i in range(len(cols))]
    return "\n".join("  ".join(cell.ljust(w) for cell, w in zip(r, widths)) for r in rows)
