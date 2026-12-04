"""Centralized Configuration and Settings for DocPilot.

This module provides a unified Pydantic Settings class that loads configuration
from environment variables, .env file, and system defaults. It manages corpus
filesystem paths, SEC EDGAR fair-access rate limits, retrieval hyperparameters,
and the token pricing table for LLM usage tracking.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

# Ensure .env is loaded into process environment if present
load_dotenv()

# Detect pydantic-settings availability (Pydantic v2 requirement)
try:
    from pydantic_settings import BaseSettings, SettingsConfigDict
    _HAS_PYDANTIC_SETTINGS = True
except ImportError:
    from pydantic import BaseModel as BaseSettings  # type: ignore
    SettingsConfigDict = None  # type: ignore
    _HAS_PYDANTIC_SETTINGS = False


# Base directory of the docpilot repository (parent of docpilot package)
BASE_DIR: Path = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Central configuration for DocPilot application components."""

    if _HAS_PYDANTIC_SETTINGS:
        model_config = SettingsConfigDict(
            env_file=".env",
            env_file_encoding="utf-8",
            extra="ignore",
        )

    # ==========================================================================
    # Project & Corpus Filesystem Paths
    # ==========================================================================
    PROJECT_NAME: str = "DocPilot"
    BASE_DIR: Path = BASE_DIR
    DATA_DIR: Path = BASE_DIR / "data"
    RAW_DIR: Path = BASE_DIR / "data" / "raw"
    INDEX_DIR: Path = BASE_DIR / "data" / "index"
    MANIFEST_PATH: Path = BASE_DIR / "data" / "raw" / "manifest.json"
    FAISS_INDEX_PATH: Path = BASE_DIR / "data" / "index" / "faiss.index"
    CHUNKS_PATH: Path = BASE_DIR / "data" / "index" / "chunks.jsonl"
    BM25_PATH: Path = BASE_DIR / "data" / "index" / "bm25.pkl"
    CHAT_DB_PATH: Path = BASE_DIR / "data" / "chats.db"

    # ==========================================================================
    # LLM & OpenRouter Settings
    # ==========================================================================
    OPENROUTER_API_KEY: str = ""
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    OPENROUTER_DECISIONS_URL: str = "https://openrouter.ai/api/alpha/decisions"
    OPENROUTER_MODEL: str = "openai/gpt-4o-mini"
    JEV_ROUTER_MODEL: str = "~typesafe/jev-latest"
    JUDGE_MODEL: str = "openai/gpt-4o-mini"
    LLM_TEMPERATURE: float = 0.0
    LLM_MAX_TOKENS: int = 1500

    # ==========================================================================
    # SEC EDGAR Access & Rate Limits
    # SEC EDGAR Fair Access policy limits requests to <= 10 req/s.
    # ==========================================================================
    SEC_USER_AGENT: str = ""
    SEC_RATE_LIMIT: float = 10.0  # Maximum requests per second
    SEC_REQUEST_INTERVAL: float = 0.12  # Minimum seconds between requests (safety buffer)
    SEC_TIMEOUT: float = 30.0
    SEC_MAX_RETRIES: int = 3
    SEC_BACKOFF_FACTOR: float = 0.5

    # ==========================================================================
    # Embedding & Re-ranking Models
    # ==========================================================================
    EMBEDDING_MODEL_NAME: str = "BAAI/bge-small-en-v1.5"
    EMBEDDING_DIMENSION: int = 384
    EMBEDDING_BATCH_SIZE: int = 64
    BGE_QUERY_PREFIX: str = "Represent this sentence for searching relevant passages: "
    RERANK_MODEL_NAME: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    RERANK_BATCH_SIZE: int = 32

    # ==========================================================================
    # Section-Aware Chunking Defaults
    # ==========================================================================
    CHUNK_SIZE: int = 1000
    CHUNK_OVERLAP: int = 150

    # ==========================================================================
    # Hybrid Retrieval Defaults
    # ==========================================================================
    BM25_K1: float = 1.5
    BM25_B: float = 0.75
    RRF_K: int = 60
    TOP_K_RETRIEVAL: int = 50
    TOP_K_RERANK: int = 30
    TOP_K_FINAL: int = 5

    # ==========================================================================
    # API & UI Service Settings
    # ==========================================================================
    API_HOST: str = "0.0.0.0"
    API_PORT: int = 8000
    API_LOG_LEVEL: str = "INFO"
    DOCPILOT_API_URL: str = "http://localhost:8000"

    def __init__(self, **kwargs: Any) -> None:
        """Initialize settings, supporting environment variable loading on fallback."""
        if not _HAS_PYDANTIC_SETTINGS:
            # Populate fields from os.environ when BaseSettings is not available
            field_keys = {
                "OPENROUTER_API_KEY",
                "OPENROUTER_BASE_URL",
                "OPENROUTER_MODEL",
                "JUDGE_MODEL",
                "SEC_USER_AGENT",
                "API_HOST",
                "API_LOG_LEVEL",
                "DOCPILOT_API_URL",
            }
            for key in field_keys:
                val = os.getenv(key)
                if val is not None and key not in kwargs:
                    kwargs[key] = val
            if "DOCPILOT_DATA_DIR" in os.environ and "DATA_DIR" not in kwargs:
                data_dir = Path(os.environ["DOCPILOT_DATA_DIR"])
                kwargs["DATA_DIR"] = data_dir
                kwargs["RAW_DIR"] = data_dir / "raw"
                kwargs["INDEX_DIR"] = data_dir / "index"
                kwargs["MANIFEST_PATH"] = data_dir / "raw" / "manifest.json"
                kwargs["FAISS_INDEX_PATH"] = data_dir / "index" / "faiss.index"
                kwargs["CHUNKS_PATH"] = data_dir / "index" / "chunks.jsonl"
                kwargs["BM25_PATH"] = data_dir / "index" / "bm25.pkl"
        super().__init__(**kwargs)

    def validate_sec_user_agent(self) -> str:
        """Validate that SEC_USER_AGENT satisfies SEC EDGAR fair access policy.

        Returns:
            The validated user agent string.

        Raises:
            ValueError: If SEC_USER_AGENT is not configured or uses placeholder text.
        """
        ua = self.SEC_USER_AGENT.strip()
        invalid_markers = [
            "",
            "yourname@example.com",
            "name@domain.com",
            "example.com",
        ]
        if not ua or any(marker in ua.lower() for marker in invalid_markers) or "@" not in ua:
            raise ValueError(
                "Error: SEC_USER_AGENT environment variable is required by SEC EDGAR fair access policy. "
                "Please set it in .env (e.g., 'DocPilot research yourname@example.com')."
            )
        return ua


# ==============================================================================
# Token Pricing Table (USD per token) for OpenRouter Models
# Used to calculate query cost in evals, API telemetry, and UI.
# ==============================================================================
MODEL_PRICES: dict[str, dict[str, float]] = {
    "openai/gpt-4o-mini": {
        "prompt_token_usd": 0.150 / 1_000_000,       # $0.15 per 1M input tokens
        "completion_token_usd": 0.600 / 1_000_000,   # $0.60 per 1M output tokens
    },
    "openai/gpt-4o": {
        "prompt_token_usd": 2.500 / 1_000_000,       # $2.50 per 1M input tokens
        "completion_token_usd": 10.000 / 1_000_000,  # $10.00 per 1M output tokens
    },
    "anthropic/claude-3.5-sonnet": {
        "prompt_token_usd": 3.000 / 1_000_000,       # $3.00 per 1M input tokens
        "completion_token_usd": 15.000 / 1_000_000,  # $15.00 per 1M output tokens
    },
    "meta-llama/llama-3.1-8b-instruct": {
        "prompt_token_usd": 0.055 / 1_000_000,       # $0.055 per 1M input tokens
        "completion_token_usd": 0.055 / 1_000_000,   # $0.055 per 1M output tokens
    },
    "meta-llama/llama-3.3-70b-instruct": {
        "prompt_token_usd": 0.120 / 1_000_000,       # $0.12 per 1M input tokens
        "completion_token_usd": 0.300 / 1_000_000,   # $0.30 per 1M output tokens
    },
    "default": {
        "prompt_token_usd": 0.150 / 1_000_000,
        "completion_token_usd": 0.600 / 1_000_000,
    },
}


def calculate_cost(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """Calculate the estimated USD cost of an LLM completion call.

    Args:
        model: Model identifier string (e.g. 'openai/gpt-4o-mini').
        prompt_tokens: Number of prompt/input tokens.
        completion_tokens: Number of completion/output tokens.

    Returns:
        Estimated cost in USD rounded to 8 decimal places.
    """
    prices = MODEL_PRICES.get(model, MODEL_PRICES["default"])
    cost = (prompt_tokens * prices["prompt_token_usd"]) + (completion_tokens * prices["completion_token_usd"])
    return round(cost, 8)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached singleton accessor for application settings."""
    return Settings()


# Default module-level settings instance for convenience
settings: Settings = get_settings()
