"""Environment-backed configuration for the recommendation pipeline."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseModel):
    # TypeSafe Jev
    typesafe_api_key: str | None = Field(default_factory=lambda: os.getenv("TYPESAFE_API_KEY"))
    typesafe_base_url: str = Field(
        default_factory=lambda: os.getenv("TYPESAFE_BASE_URL", "https://api.typesafe.ai")
    )
    jev_model: str = Field(default_factory=lambda: os.getenv("JEV_MODEL", "jev-latest"))

    # Generative LLM (Anthropic SDK reads ANTHROPIC_API_KEY itself)
    anthropic_api_key: str | None = Field(default_factory=lambda: os.getenv("ANTHROPIC_API_KEY"))
    llm_model: str = Field(default_factory=lambda: os.getenv("LLM_MODEL", "claude-opus-5"))

    # Data + index paths
    movies_csv: Path = Field(
        default_factory=lambda: Path(os.getenv("MOVIES_CSV", PROJECT_ROOT / "dateset" / "tmdb_5000_movies.csv"))
    )
    credits_csv: Path = Field(
        default_factory=lambda: Path(os.getenv("CREDITS_CSV", PROJECT_ROOT / "dateset" / "tmdb_5000_credits.csv"))
    )
    index_dir: Path = Field(default_factory=lambda: Path(os.getenv("INDEX_DIR", PROJECT_ROOT / "artifacts")))
    embedding_model: str = Field(
        default_factory=lambda: os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
    )

    # Pipeline knobs
    retrieval_mode: str = Field(default_factory=lambda: os.getenv("RETRIEVAL_MODE", "hybrid"))  # hybrid | dense | bm25
    retrieval_k: int = Field(default_factory=lambda: int(os.getenv("RETRIEVAL_K", "200")))
    confidence_threshold: float = Field(
        default_factory=lambda: float(os.getenv("CONFIDENCE_THRESHOLD", "0.65"))
    )
    max_jev_options: int = 250  # hard API limit is 255; keep headroom


def get_settings() -> Settings:
    return Settings()
