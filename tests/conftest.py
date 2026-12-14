"""Shared pytest fixtures for RepoIntel tests."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
os.environ.setdefault("OMP_NUM_THREADS", "1")
import numpy  # noqa: F401, E402, I001
import faiss  # noqa: F401, E402

from app.config import Settings  # noqa: E402


@pytest.fixture(autouse=True)
def _isolate_cloud_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent developer .env cloud keys from triggering live API calls during unit tests."""
    monkeypatch.setenv("PINECONE_API_KEY", "")
    monkeypatch.setenv("REPOINTEL_PINECONE_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("REPOINTEL_GEMINI_API_KEY", "")
    monkeypatch.setenv("GOOGLE_API_KEY", "")
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    monkeypatch.setenv("REPOINTEL_OPENROUTER_API_KEY", "")


@pytest.fixture
def tmp_settings(tmp_path: Path) -> Settings:
    """Return Settings isolated to a temporary directory."""
    return Settings(
        data_dir=tmp_path / ".repointel",
        log_level="DEBUG",
        embedding_provider="hash",
    )
