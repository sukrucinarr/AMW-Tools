"""Stage 4: generative explanation layer (Claude via the Anthropic SDK).

Two jobs:
  * ``explain_recommendation`` - fast path: write the user-facing pitch for Jev's winner.
  * ``system2_fallback``       - slow path: when Jev is unsure, reason over the short list and
                                 either pick one or ask a clarifying question.
"""

from __future__ import annotations

import json
from typing import Protocol, Sequence

from pydantic import BaseModel, Field

from movie_rec.data_loader import Movie

SYSTEM_PROMPT = (
    "You are a concise, friendly movie concierge. You only recommend the film(s) supplied to you; "
    "never invent titles, plot points, cast, or runtimes that are not in the provided data. "
    "Write plain prose, no markdown headers, at most 120 words."
)


class Explanation(BaseModel):
    text: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None


class System2Decision(BaseModel):
    action: str = Field(pattern="^(recommend|clarify)$")
    movie_id: int | None = None
    message: str


class Generator(Protocol):
    def explain_recommendation(self, user_request: str, movie: Movie, confidence: float) -> Explanation: ...

    def system2_fallback(
        self, user_request: str, shortlist: Sequence[tuple[Movie, float]]
    ) -> System2Decision: ...


class ClaudeGenerator:
    def __init__(self, model: str = "claude-opus-5", api_key: str | None = None):
        import anthropic

        self._anthropic = anthropic
        self.model = model
        # Zero-arg client resolves ANTHROPIC_API_KEY / auth profile itself.
        self.client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()

    def _create(self, user_content: str, max_tokens: int, effort: str, output_format: dict | None = None):
        kwargs = dict(
            model=self.model,
            max_tokens=max_tokens,
            system=SYSTEM_PROMPT,
            thinking={"type": "adaptive"},
            output_config={"effort": effort, **({"format": output_format} if output_format else {})},
            messages=[{"role": "user", "content": user_content}],
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        return self.client.beta.messages.create(**kwargs)

    @staticmethod
    def _text(response) -> str:
        return "".join(block.text for block in response.content if block.type == "text").strip()

    def explain_recommendation(self, user_request: str, movie: Movie, confidence: float) -> Explanation:
        prompt = (
            f"User request: {user_request!r}\n\n"
            f"Selected movie (decision engine confidence {confidence:.0%}):\n"
            f"{json.dumps(movie.model_dump(exclude={'text_for_embedding'}), ensure_ascii=False)}\n\n"
            "Explain in a warm, specific way why this film fits the request. Mention runtime and any "
            "constraint the user cared about. Do not mention the confidence number."
        )
        response = self._create(prompt, max_tokens=1024, effort="low")
        if response.stop_reason == "refusal":
            text = f"I'd suggest {movie.title}. It matches what you asked for."
        else:
            text = self._text(response)
        return Explanation(
            text=text,
            model=response.model,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )

    def system2_fallback(
        self, user_request: str, shortlist: Sequence[tuple[Movie, float]]
    ) -> System2Decision:
        rows = [
            {"movie_id": m.movie_id, "jev_probability": round(p, 3), "summary": m.short_summary()}
            for m, p in shortlist
        ]
        prompt = (
            f"User request: {user_request!r}\n\n"
            "The fast decision engine could not pick one film with confidence. Its shortlist with "
            f"probabilities:\n{json.dumps(rows, ensure_ascii=False, indent=1)}\n\n"
            "Decide: if one option clearly satisfies every stated constraint, choose action "
            "'recommend' with its movie_id and a short pitch in 'message'. Otherwise choose action "
            "'clarify' and write ONE crisp clarifying question in 'message' that would resolve the "
            "ambiguity (e.g. mood, era, tolerance for violence, or which of two sub-genres)."
        )
        output_format = {
            "type": "json_schema",
            "schema": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["recommend", "clarify"]},
                    "movie_id": {"type": ["integer", "null"]},
                    "message": {"type": "string"},
                },
                "required": ["action", "movie_id", "message"],
                "additionalProperties": False,
            },
        }
        response = self._create(prompt, max_tokens=2048, effort="medium", output_format=output_format)
        if response.stop_reason == "refusal":
            return System2Decision(action="clarify", message="Could you tell me a bit more about what you're in the mood for?")
        return System2Decision.model_validate_json(self._text(response))


class TemplateGenerator:
    """No-LLM fallback so the pipeline runs end-to-end without an Anthropic key (and in tests)."""

    model = "template"

    def explain_recommendation(self, user_request: str, movie: Movie, confidence: float) -> Explanation:
        bits = [f"Try {movie.title}"]
        if movie.release_year:
            bits[0] += f" ({movie.release_year})"
        if movie.genres:
            bits.append(f"a {'/'.join(movie.genres[:3])} film")
        if movie.runtime:
            bits.append(f"{movie.runtime} minutes long")
        if movie.vote_average:
            bits.append(f"rated {movie.vote_average:.1f}/10")
        text = ", ".join(bits) + "."
        if movie.overview:
            text += " " + movie.overview.split(". ")[0].rstrip(".") + "."
        return Explanation(text=text, model=self.model)

    def system2_fallback(
        self, user_request: str, shortlist: Sequence[tuple[Movie, float]]
    ) -> System2Decision:
        titles = ", ".join(m.title for m, _ in list(shortlist)[:3])
        return System2Decision(
            action="clarify",
            message=(
                f"I narrowed it down to a few options ({titles}) but I'm not sure which fits best. "
                "Could you tell me more about the mood or era you're after?"
            ),
        )
