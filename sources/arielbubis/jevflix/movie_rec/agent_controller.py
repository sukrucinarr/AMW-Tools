"""Stage 3 orchestration: Observe -> Retrieve -> Judge -> Act.

    user request
      -> retrieve_top_k (FAISS)
      -> Jev constraint parse (runtime bucket / gore aversion / specificity)
      -> hard filter candidates in code
      -> Jev Choice over candidates
      -> confidence gate
           >= threshold : fast path  -> LLM explanation
           <  threshold : fallback   -> System 2 LLM (recommend or clarify)
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from typing import Literal, Sequence

from pydantic import BaseModel, Field

from movie_rec.data_loader import Movie
from movie_rec.jev_client import (
    TASTE_INSTRUCTIONS,
    GORE_KEY,
    MATCH_EXISTS_KEY,
    RECOMMENDATION_KEY,
    RUNTIME_BUCKETS,
    RUNTIME_KEY,
    SPECIFIC_KEY,
    JevClient,
    JevResponse,
    build_constraint_questions,
    build_recommendation_questions,
    parse_candidate_label,
)
from movie_rec.llm_generator import Generator, TemplateGenerator
from movie_rec.vector_index import MovieVectorIndex

GRAPHIC_GENRES = {"Horror"}
GRAPHIC_KEYWORDS = {"gore", "gory", "slasher", "torture", "splatter", "cannibal", "mutilation", "dismemberment"}


class UserConstraints(BaseModel):
    """Explicit criteria chosen in the UI. Anything set here overrides what Jev infers from text."""

    max_runtime: int | None = None
    avoid_graphic: bool | None = None  # None = let Jev decide from the request text
    genres: list[str] = Field(default_factory=list)  # keep movies matching ANY of these
    min_rating: float | None = None

    def is_empty(self) -> bool:
        return self.max_runtime is None and self.avoid_graphic is None and not self.genres and self.min_rating is None


class Constraints(BaseModel):
    max_runtime: int | None = None
    avoid_graphic: bool = False
    request_is_specific: bool = True
    genres: list[str] = Field(default_factory=list)
    min_rating: float | None = None
    raw: dict[str, float] = Field(default_factory=dict)

    def merged_with(self, user: UserConstraints | None) -> "Constraints":
        if user is None or user.is_empty():
            return self
        return self.model_copy(
            update={
                "max_runtime": user.max_runtime if user.max_runtime is not None else self.max_runtime,
                "avoid_graphic": user.avoid_graphic if user.avoid_graphic is not None else self.avoid_graphic,
                "genres": list(user.genres),
                "min_rating": user.min_rating,
                # explicit criteria make the request specific enough to act on
                "request_is_specific": True if not user.is_empty() else self.request_is_specific,
            }
        )


class Timings(BaseModel):
    retrieval_ms: float = 0.0
    jev_constraints_ms: float = 0.0
    jev_recommendation_ms: float = 0.0
    generation_ms: float = 0.0
    total_ms: float = 0.0


class Recommendation(BaseModel):
    status: Literal["recommended", "clarify", "no_match"]
    path: Literal["fast", "system2", "none"]
    user_request: str
    movie: Movie | None = None
    confidence: float = 0.0
    message: str
    constraints: Constraints
    shortlist: list[tuple[str, float]] = Field(default_factory=list)  # (title, probability)
    liked_titles: list[str] = Field(default_factory=list)  # set when recommending from a taste profile
    candidates_retrieved: int = 0
    candidates_after_filter: int = 0
    timings: Timings = Field(default_factory=Timings)


def _is_graphic(movie: Movie) -> bool:
    if GRAPHIC_GENRES & set(movie.genres):
        return True
    return any(k in GRAPHIC_KEYWORDS for k in (kw.lower() for kw in movie.keywords))


def apply_hard_constraints(candidates: Sequence[Movie], constraints: Constraints) -> list[Movie]:
    out = []
    for m in candidates:
        if constraints.max_runtime is not None and m.runtime is not None and m.runtime > constraints.max_runtime:
            continue
        if constraints.avoid_graphic and _is_graphic(m):
            continue
        if constraints.genres and not (set(constraints.genres) & set(m.genres)):
            continue
        if constraints.min_rating is not None and (m.vote_average or 0.0) < constraints.min_rating:
            continue
        out.append(m)
    return out


def parse_constraints(response: JevResponse) -> Constraints:
    runtime_ans = response.choice(RUNTIME_KEY)
    gore = response.noul(GORE_KEY)
    specific = response.noul(SPECIFIC_KEY)
    # Only enforce a runtime cap when Jev is reasonably sure one was requested.
    max_runtime = RUNTIME_BUCKETS.get(runtime_ans.choice) if runtime_ans.confidence >= 0.5 else None
    return Constraints(
        max_runtime=max_runtime,
        avoid_graphic=gore.noul >= 0.6,
        request_is_specific=specific.noul >= 0.4,
        raw={
            f"runtime:{runtime_ans.choice}": runtime_ans.confidence,
            "avoid_graphic": gore.noul,
            "request_is_specific": specific.noul,
        },
    )


class AgentController:
    def __init__(
        self,
        index: MovieVectorIndex,
        jev: JevClient,
        generator: Generator | None = None,
        retrieval_k: int = 100,
        confidence_threshold: float = 0.80,
        max_options: int = 250,
        shortlist_size: int = 5,
        taste_confidence_threshold: float = 0.30,
    ):
        self.index = index
        self.jev = jev
        self.generator = generator or TemplateGenerator()
        self.retrieval_k = retrieval_k
        self.confidence_threshold = confidence_threshold
        # Taste-profile picks spread probability over many valid answers; a lower gate keeps them on the fast path.
        self.taste_confidence_threshold = taste_confidence_threshold
        self.max_options = max_options
        self.shortlist_size = shortlist_size
        self._by_id = {m.movie_id: m for m in index.movies}
        self.last_jev_responses: list[JevResponse] = []  # populated per recommend() for telemetry/eval

    def recommend(self, user_request: str, user_constraints: UserConstraints | None = None) -> Recommendation:
        """Free-text request -> recommendation."""
        return self._decide(
            user_request=user_request,
            retrieve=lambda: self.index.retrieve_top_k(user_request, self.retrieval_k),
            user_constraints=user_constraints or UserConstraints(),
        )

    def recommend_from_likes(
        self,
        liked_ids: list[int],
        extra_text: str = "",
        user_constraints: UserConstraints | None = None,
    ) -> Recommendation:
        """Taste-profile request: 'I love these films, what next?' Optional free-text note steers it."""
        liked = [self._by_id[i] for i in liked_ids if i in self._by_id]
        if not liked:
            raise ValueError("no known movies in liked_ids")
        # Jev sees compact descriptions of the liked films, not just titles, so it can match on tone/themes.
        liked_state = [m.short_summary(max_overview_chars=140) for m in liked]
        return self._decide(
            user_request=extra_text,
            retrieve=lambda: self.index.retrieve_similar_to(liked_ids, self.retrieval_k, extra_text=extra_text),
            user_constraints=user_constraints or UserConstraints(),
            extra_state={"liked_movies": liked_state},
            instructions=TASTE_INSTRUCTIONS,
            liked_titles=[m.title for m in liked],
            # A taste profile is itself a specific request even when the note is empty.
            assume_specific=True,
            threshold=self.taste_confidence_threshold,
        )

    def _decide(
        self,
        *,
        user_request: str,
        retrieve,
        user_constraints: UserConstraints,
        extra_state: dict | None = None,
        instructions: str | None = None,
        liked_titles: list[str] | None = None,
        assume_specific: bool = False,
        threshold: float | None = None,
    ) -> Recommendation:
        t0 = time.perf_counter()
        threshold = self.confidence_threshold if threshold is None else threshold
        timings = Timings()
        constraint_text = user_request.strip()

        # 1 + 2. Retrieve and parse constraints (Jev, raw text only) - independent, run in parallel.
        with ThreadPoolExecutor(max_workers=2) as pool:
            retrieval_fut = pool.submit(retrieve)
            constraint_fut = (
                pool.submit(self.jev.evaluate, {"user_request": constraint_text}, build_constraint_questions())
                if constraint_text
                else None
            )
            retrieval = retrieval_fut.result()
            constraint_resp = constraint_fut.result() if constraint_fut else None
        timings.retrieval_ms = retrieval.latency_ms
        candidates = [c.movie for c in retrieval.candidates]
        if constraint_resp is not None:
            timings.jev_constraints_ms = constraint_resp.latency_ms
            constraints = parse_constraints(constraint_resp)
        else:
            constraints = Constraints()
        constraints = constraints.merged_with(user_constraints)
        if assume_specific:
            constraints = constraints.model_copy(update={"request_is_specific": True})

        filtered = apply_hard_constraints(candidates, constraints)
        if not filtered:
            # Constraints wiped everything; fall back to unfiltered so Jev can still weigh in.
            filtered = candidates

        # 3. Judge (Jev Choice over candidates)
        state: dict = {"hard_constraints": constraints.model_dump(exclude={"raw"})}
        if constraint_text:
            state["user_request"] = constraint_text
        if extra_state:
            state.update(extra_state)
        if not user_constraints.is_empty():
            state["user_selected_criteria"] = user_constraints.model_dump(exclude_none=True)
        questions = (
            build_recommendation_questions(filtered, max_options=self.max_options, instructions=instructions)
            if instructions
            else build_recommendation_questions(filtered, max_options=self.max_options)
        )
        rec_resp = self.jev.evaluate(state, questions)
        timings.jev_recommendation_ms = rec_resp.latency_ms
        self.last_jev_responses = [r for r in (constraint_resp, rec_resp) if r is not None]
        user_request = user_request or retrieval.query
        choice = rec_resp.choice(RECOMMENDATION_KEY)
        match_exists = rec_resp.noul(MATCH_EXISTS_KEY)

        shortlist_pairs = [(self._by_id[parse_candidate_label(lbl)], p) for lbl, p in choice.top_n(self.shortlist_size)]
        shortlist = [(m.title, p) for m, p in shortlist_pairs]

        base = dict(
            user_request=user_request,
            confidence=choice.confidence,
            constraints=constraints,
            shortlist=shortlist,
            liked_titles=liked_titles or [],
            candidates_retrieved=len(candidates),
            candidates_after_filter=len(filtered),
        )

        # 4. Gate
        if not match_exists.is_yes and choice.confidence < threshold:
            timings.total_ms = (time.perf_counter() - t0) * 1000
            return Recommendation(
                status="no_match",
                path="none",
                message=(
                    "I couldn't find anything in the catalog that fits all of that. "
                    "Want to relax one of the constraints?"
                ),
                timings=timings,
                **base,
            )

        g0 = time.perf_counter()
        if choice.confidence >= threshold and constraints.request_is_specific:
            winner = self._by_id[parse_candidate_label(choice.choice)]
            explanation = self.generator.explain_recommendation(user_request, winner, choice.confidence)
            timings.generation_ms = (time.perf_counter() - g0) * 1000
            timings.total_ms = (time.perf_counter() - t0) * 1000
            return Recommendation(status="recommended", path="fast", movie=winner, message=explanation.text, timings=timings, **base)

        # 5. Fallback: System 2
        decision = self.generator.system2_fallback(user_request, shortlist_pairs)
        timings.generation_ms = (time.perf_counter() - g0) * 1000
        timings.total_ms = (time.perf_counter() - t0) * 1000
        if decision.action == "recommend" and decision.movie_id in self._by_id:
            return Recommendation(
                status="recommended", path="system2", movie=self._by_id[decision.movie_id], message=decision.message, timings=timings, **base
            )
        return Recommendation(status="clarify", path="system2", message=decision.message, timings=timings, **base)
