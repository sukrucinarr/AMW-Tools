"""Stage 2: TypeSafe Jev (System One) client.

Wire format (https://docs.typesafe.ai/api.md):

    POST https://api.typesafe.ai/v1/systemone
    Authorization: Bearer <TYPESAFE_API_KEY>
    {
      "model": "jev-latest",
      "state": <string | object | array of strings>,
      "questions": {
        "<key>": {"type": "choice", "instructions": "...", "criteria": {"<label>": <desc>}},
        "<key>": {"type": "noul",   "instructions": "...", "criteria": {"true": ..., "false": ...}},
        "<key>": {"type": "score",  "instructions": "...", "criteria": [<level0>, <level1>, ...]}
      }
    }

Response: {"model": "...", "answers": {"<key>": {...}}, "usage": {...}}
"""

from __future__ import annotations

import time
from typing import Any, Literal, Mapping, Sequence

import httpx
from pydantic import BaseModel, Field, field_validator, model_validator

from movie_rec.data_loader import Movie

JSONContent = str | dict[str, Any] | list[Any] | None

MAX_CHOICE_OPTIONS = 255  # hard limit enforced by the TypeSafe API
DEFAULT_MAX_OPTIONS = 250  # our own headroom so payload generation never brushes the limit


# --------------------------------------------------------------------------- #
# Question primitives
# --------------------------------------------------------------------------- #


class ChoiceQuestion(BaseModel):
    type: Literal["choice"] = "choice"
    instructions: JSONContent = None
    criteria: dict[str, JSONContent]

    @field_validator("criteria")
    @classmethod
    def _check_options(cls, v: dict[str, JSONContent]) -> dict[str, JSONContent]:
        if not v:
            raise ValueError("Choice needs at least one option")
        if len(v) > MAX_CHOICE_OPTIONS:
            raise ValueError(f"Choice supports at most {MAX_CHOICE_OPTIONS} options, got {len(v)}")
        return v


class NoulCriteria(BaseModel):
    true: JSONContent = None
    false: JSONContent = None


class NoulQuestion(BaseModel):
    type: Literal["noul"] = "noul"
    instructions: JSONContent = None
    criteria: NoulCriteria | None = None


class ScoreQuestion(BaseModel):
    type: Literal["score"] = "score"
    instructions: JSONContent = None
    criteria: list[JSONContent]

    @field_validator("criteria")
    @classmethod
    def _check_levels(cls, v: list[JSONContent]) -> list[JSONContent]:
        if not 2 <= len(v) <= 10:
            raise ValueError(f"Score needs 2-10 ordered levels, got {len(v)}")
        return v


Question = ChoiceQuestion | NoulQuestion | ScoreQuestion


class JevRequest(BaseModel):
    model: str = "jev-latest"
    state: str | dict[str, Any] | list[str]
    questions: dict[str, Question]

    @field_validator("questions")
    @classmethod
    def _non_empty(cls, v: dict[str, Question]) -> dict[str, Question]:
        if not v:
            raise ValueError("at least one question required")
        return v


# --------------------------------------------------------------------------- #
# Answer primitives
# --------------------------------------------------------------------------- #


class ChoiceAnswer(BaseModel):
    type: Literal["choice"] = "choice"
    choice: str
    confidence: float = Field(ge=0.0, le=1.0)
    probabilities: dict[str, float] = Field(default_factory=dict)

    def top_n(self, n: int = 5) -> list[tuple[str, float]]:
        return sorted(self.probabilities.items(), key=lambda kv: kv[1], reverse=True)[:n]


class NoulAnswer(BaseModel):
    type: Literal["noul"] = "noul"
    noul: float = Field(ge=0.0, le=1.0)

    @property
    def is_yes(self) -> bool:
        return self.noul >= 0.5


class ScoreAnswer(BaseModel):
    type: Literal["score"] = "score"
    score: float
    confidence: float = Field(ge=0.0, le=1.0)
    legend: dict[str, JSONContent] = Field(default_factory=dict)
    probabilities: dict[str, float] = Field(default_factory=dict)


class Usage(BaseModel):
    input_tokens: int | None = None
    output_tokens: int | None = None


class JevResponse(BaseModel):
    model: str | None = None
    answers: dict[str, ChoiceAnswer | NoulAnswer | ScoreAnswer]
    usage: Usage | None = None
    latency_ms: float = 0.0

    @model_validator(mode="before")
    @classmethod
    def _infer_answer_types(cls, data: Any) -> Any:
        """Tolerate responses that omit ``type`` on answer objects."""
        if isinstance(data, dict) and isinstance(data.get("answers"), dict):
            for ans in data["answers"].values():
                if isinstance(ans, dict) and "type" not in ans:
                    if "noul" in ans:
                        ans["type"] = "noul"
                    elif "score" in ans:
                        ans["type"] = "score"
                    elif "choice" in ans:
                        ans["type"] = "choice"
        return data

    def choice(self, key: str) -> ChoiceAnswer:
        ans = self.answers[key]
        if not isinstance(ans, ChoiceAnswer):
            raise TypeError(f"answer {key!r} is {ans.type}, expected choice")
        return ans

    def noul(self, key: str) -> NoulAnswer:
        ans = self.answers[key]
        if not isinstance(ans, NoulAnswer):
            raise TypeError(f"answer {key!r} is {ans.type}, expected noul")
        return ans

    def score(self, key: str) -> ScoreAnswer:
        ans = self.answers[key]
        if not isinstance(ans, ScoreAnswer):
            raise TypeError(f"answer {key!r} is {ans.type}, expected score")
        return ans


class JevError(RuntimeError):
    def __init__(self, status_code: int, body: str):
        super().__init__(f"TypeSafe API error {status_code}: {body[:500]}")
        self.status_code = status_code
        self.body = body


# --------------------------------------------------------------------------- #
# Payload builders for the movie use case
# --------------------------------------------------------------------------- #

RECOMMENDATION_KEY = "recommendation"
MATCH_EXISTS_KEY = "good_match_exists"
RUNTIME_KEY = "max_runtime"
GORE_KEY = "avoid_graphic_content"
SPECIFIC_KEY = "request_is_specific"

RUNTIME_BUCKETS: dict[str, int | None] = {
    "under_90_min": 90,
    "under_120_min": 120,
    "under_150_min": 150,
    "no_runtime_limit": None,
}


def candidate_label(movie: Movie) -> str:
    """Stable option label: TMDB id, parsed back by ``parse_candidate_label``."""
    return f"movie_{movie.movie_id}"


def parse_candidate_label(label: str) -> int:
    if not label.startswith("movie_"):
        raise ValueError(f"unexpected choice label {label!r}")
    return int(label.removeprefix("movie_"))


def build_constraint_questions() -> dict[str, Question]:
    """Questions that read hard constraints + specificity out of the raw user request."""
    return {
        RUNTIME_KEY: ChoiceQuestion(
            instructions="What is the strictest maximum runtime the user asked for?",
            criteria={
                "under_90_min": "User wants something short: 90 minutes or less.",
                "under_120_min": "User wants under two hours / about 120 minutes or less.",
                "under_150_min": "User wants under two and a half hours.",
                "no_runtime_limit": "User did not mention length, or explicitly does not care.",
            },
        ),
        GORE_KEY: NoulQuestion(
            instructions="Does the user want to avoid gory, graphic, or disturbing violence?",
            criteria=NoulCriteria(
                true="User says nothing too gory / violent / scary / disturbing, or asks for family-friendly.",
                false="User has no objection to graphic content or explicitly wants it.",
            ),
        ),
        SPECIFIC_KEY: NoulQuestion(
            instructions="Is the request specific enough (genre, mood, or constraints) to pick one movie?",
            criteria=NoulCriteria(
                true="Names at least a genre, theme, mood, reference film, or concrete constraint.",
                false="Vague, e.g. 'recommend a movie' or 'something good', with no preferences.",
            ),
        ),
    }


REQUEST_INSTRUCTIONS = (
    "Which single movie best satisfies the user's request, honouring every stated "
    "constraint (genre, pacing, runtime, content sensitivity)? Prefer well-rated films."
)
TASTE_INSTRUCTIONS = (
    "The state lists movies this person loves. Which single candidate would they most enjoy next? "
    "Match tone, themes, pacing and craft rather than surface genre; avoid direct sequels or remakes "
    "of the liked films unless nothing else fits; honour any extra notes and constraints."
)


def build_recommendation_questions(
    candidates: Sequence[Movie],
    max_options: int = DEFAULT_MAX_OPTIONS,
    instructions: str = REQUEST_INSTRUCTIONS,
) -> dict[str, Question]:
    """Choice over candidate movie ids + a Noul sanity check that a good match exists at all."""
    if not candidates:
        raise ValueError("no candidates")
    trimmed = list(candidates)[:max_options]
    criteria: dict[str, JSONContent] = {candidate_label(m): m.short_summary() for m in trimmed}
    return {
        RECOMMENDATION_KEY: ChoiceQuestion(instructions=instructions, criteria=criteria),
        MATCH_EXISTS_KEY: NoulQuestion(
            instructions="Does at least one candidate genuinely fit what this person is after?",
            criteria=NoulCriteria(
                true="One or more candidates match well.",
                false="All candidates are a stretch; the person would be disappointed.",
            ),
        ),
    }


def build_recommendation_request(
    user_request: str,
    candidates: Sequence[Movie],
    model: str = "jev-latest",
    max_options: int = DEFAULT_MAX_OPTIONS,
) -> JevRequest:
    return JevRequest(
        model=model,
        state={"user_request": user_request},
        questions=build_recommendation_questions(candidates, max_options=max_options),
    )


def build_constraint_request(user_request: str, model: str = "jev-latest") -> JevRequest:
    return JevRequest(model=model, state={"user_request": user_request}, questions=build_constraint_questions())


# --------------------------------------------------------------------------- #
# HTTP client
# --------------------------------------------------------------------------- #


class JevClient:
    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.typesafe.ai",
        model: str = "jev-latest",
        timeout: float = 30.0,
        max_retries: int = 3,
        transport: httpx.BaseTransport | None = None,
    ):
        if not api_key:
            raise ValueError("TYPESAFE_API_KEY is required")
        self.model = model
        self.max_retries = max_retries
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            timeout=timeout,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def evaluate(
        self, state: str | dict[str, Any] | list[str], questions: Mapping[str, Question]
    ) -> JevResponse:
        return self.send(JevRequest(model=self.model, state=state, questions=dict(questions)))

    def send(self, request: JevRequest) -> JevResponse:
        payload = request.model_dump(mode="json", exclude_none=True)
        start = time.perf_counter()
        response = self._post_with_retry(payload)
        latency_ms = (time.perf_counter() - start) * 1000
        parsed = JevResponse.model_validate(response.json())
        parsed.latency_ms = latency_ms
        return parsed

    def _post_with_retry(self, payload: dict[str, Any]) -> httpx.Response:
        delay = 0.5
        last: httpx.Response | None = None
        for attempt in range(self.max_retries + 1):
            resp = self._client.post("/v1/systemone", json=payload)
            if resp.status_code < 400:
                return resp
            last = resp
            if resp.status_code in (429, 529) or resp.status_code >= 500:
                if attempt < self.max_retries:
                    time.sleep(delay)
                    delay *= 2
                    continue
            break
        assert last is not None
        raise JevError(last.status_code, last.text)
