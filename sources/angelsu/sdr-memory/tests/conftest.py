"""Shared fixtures for sdr-memory tests."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture
def tmp_db(tmp_path: Path) -> Path:
    """Return a temporary database path inside pytest's tmp directory."""
    return tmp_path / "test_memory.db"
