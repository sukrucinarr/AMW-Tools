"""Load, merge and clean the TMDB 5000 movies + credits dataset."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import BaseModel, Field

TOP_CAST_N = 3
MAX_KEYWORDS = 10


class Movie(BaseModel):
    movie_id: int
    title: str
    overview: str = ""
    genres: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    top_cast: list[str] = Field(default_factory=list)
    director: str | None = None
    runtime: int | None = None
    vote_average: float | None = None
    vote_count: int | None = None
    release_year: int | None = None
    text_for_embedding: str = ""

    def short_summary(self, max_overview_chars: int = 220, max_keywords: int = 8) -> str:
        """Compact one-line description for Jev criteria / LLM prompts."""
        overview = self.overview[:max_overview_chars].rstrip()
        if len(self.overview) > max_overview_chars:
            overview += "..."
        parts = [self.title]
        if self.release_year:
            parts[0] += f" ({self.release_year})"
        if self.genres:
            parts.append("Genres: " + ", ".join(self.genres))
        if self.runtime:
            parts.append(f"Runtime: {self.runtime} min")
        if self.vote_average is not None:
            parts.append(f"Rating: {self.vote_average:.1f}/10")
        if self.top_cast:
            parts.append("Starring: " + ", ".join(self.top_cast))
        if self.director:
            parts.append(f"Director: {self.director}")
        if self.keywords:
            # Retrieval matches on these; the judge must see the same evidence.
            parts.append("Keywords: " + ", ".join(self.keywords[:max_keywords]))
        if overview:
            parts.append(overview)
        return ". ".join(parts)


def parse_json_names(raw: Any, limit: int | None = None) -> list[str]:
    """Parse a stringified JSON list of {"name": ...} dicts into a list of names."""
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return []
    try:
        items = json.loads(raw) if isinstance(raw, str) else raw
    except (json.JSONDecodeError, TypeError):
        return []
    if not isinstance(items, list):
        return []
    names = [str(item["name"]).strip() for item in items if isinstance(item, dict) and item.get("name")]
    return names[:limit] if limit else names


def parse_director(raw: Any) -> str | None:
    """First crew member with job == Director from the stringified crew JSON."""
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return None
    try:
        crew = json.loads(raw) if isinstance(raw, str) else raw
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(crew, list):
        return None
    for member in crew:
        if isinstance(member, dict) and member.get("job") == "Director" and member.get("name"):
            return str(member["name"]).strip()
    return None


def build_embedding_text(
    title: str,
    genres: list[str],
    overview: str,
    keywords: list[str],
    top_cast: list[str],
    director: str | None = None,
    release_year: int | None = None,
) -> str:
    text = (
        f"Title: {title}. "
        f"Genres: {', '.join(genres) or 'Unknown'}. "
        f"Summary: {overview or 'No summary available.'} "
        f"Keywords: {', '.join(keywords) or 'None'}. "
        f"Starring: {', '.join(top_cast) or 'Unknown'}."
    )
    if director:
        text += f" Directed by {director}."
    if release_year:
        text += f" Released {release_year}."
    return text


def _safe_int(value: Any) -> int | None:
    try:
        if value is None or pd.isna(value):
            return None
        return int(value)
    except (TypeError, ValueError):
        return None


def _safe_float(value: Any) -> float | None:
    try:
        if value is None or pd.isna(value):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def load_and_merge(movies_csv: Path, credits_csv: Path) -> pd.DataFrame:
    movies = pd.read_csv(movies_csv)
    credits = pd.read_csv(credits_csv)
    credits = credits.rename(columns={"movie_id": "id"}).drop(columns=["title"], errors="ignore")
    merged = movies.merge(credits, on="id", how="left")
    merged = merged.drop_duplicates(subset="id").reset_index(drop=True)
    return merged


def dataframe_to_movies(df: pd.DataFrame) -> list[Movie]:
    movies: list[Movie] = []
    for row in df.itertuples(index=False):
        title = str(getattr(row, "title", "") or "").strip()
        if not title:
            continue
        overview = getattr(row, "overview", "")
        overview = "" if not isinstance(overview, str) else overview.strip()
        genres = parse_json_names(getattr(row, "genres", None))
        keywords = parse_json_names(getattr(row, "keywords", None), limit=MAX_KEYWORDS)
        top_cast = parse_json_names(getattr(row, "cast", None), limit=TOP_CAST_N)
        director = parse_director(getattr(row, "crew", None))
        release_date = getattr(row, "release_date", None)
        release_year = None
        if isinstance(release_date, str) and len(release_date) >= 4 and release_date[:4].isdigit():
            release_year = int(release_date[:4])
        movies.append(
            Movie(
                movie_id=int(row.id),
                title=title,
                overview=overview,
                genres=genres,
                keywords=keywords,
                top_cast=top_cast,
                director=director,
                runtime=_safe_int(getattr(row, "runtime", None)),
                vote_average=_safe_float(getattr(row, "vote_average", None)),
                vote_count=_safe_int(getattr(row, "vote_count", None)),
                release_year=release_year,
                text_for_embedding=build_embedding_text(
                    title, genres, overview, keywords, top_cast, director, release_year
                ),
            )
        )
    return movies


def load_movies(movies_csv: Path, credits_csv: Path) -> list[Movie]:
    return dataframe_to_movies(load_and_merge(movies_csv, credits_csv))


if __name__ == "__main__":
    from movie_rec.config import get_settings

    s = get_settings()
    catalog = load_movies(s.movies_csv, s.credits_csv)
    print(f"Loaded {len(catalog)} movies")
    print(catalog[0].text_for_embedding)
