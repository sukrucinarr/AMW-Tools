# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Shared pytest fixtures.

Production has a single Bedrock backend. To keep tests offline, we
auto-apply a session fixture that swaps the cached LLM + Embedder
singletons for deterministic fakes. Any test that explicitly injects
its own LLM/Embedder overrides this.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from skillevo.core.config import Config, set_config
from skillevo.llm import client as llm_client_mod
from skillevo.llm import embedding as llm_embed_mod
from skillevo.storage.sqlite_store import SQLiteStorage
from tests._helpers.llm import HashEmbedder, StubLLMClient


@pytest.fixture(autouse=True)
def _offline_llm_singletons():
    """Replace the module-level Bedrock singletons with offline fakes
    for every test. Tests that want the real path can explicitly call
    ``reset_llm_client()`` and inject their own."""
    llm_client_mod._client = StubLLMClient()
    llm_embed_mod._embedder = HashEmbedder()
    yield
    llm_client_mod._client = None
    llm_embed_mod._embedder = None


@pytest.fixture()
def tmp_config(tmp_path: Path) -> Config:
    cfg = Config(
        repo_root=tmp_path,
        skills_dir=tmp_path / "skills",
        meta_skills_dir=tmp_path / "meta_skills",
        db_path=tmp_path / "skillevo.db",
    )
    set_config(cfg)
    return cfg


@pytest.fixture()
def storage(tmp_config: Config) -> SQLiteStorage:
    return SQLiteStorage(tmp_config.db_path)
