"""Tests for Step 1: project configuration and logging."""

from __future__ import annotations

import logging

from app.config import Settings, get_settings
from app.logging_config import configure_logging, get_logger


def test_default_settings_values() -> None:
    settings = Settings()
    assert settings.db_filename == "index.db"
    assert settings.respect_gitignore is True
    assert settings.respect_agentignore is True
    assert 0.0 <= settings.token_safety_margin <= 0.5
    assert settings.rrf_k == 60


def test_settings_env_override(monkeypatch: object) -> None:
    import pytest

    assert isinstance(monkeypatch, pytest.MonkeyPatch)
    monkeypatch.setenv("REPOINTEL_LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("REPOINTEL_CONTEXT_TOKEN_BUDGET", "4096")
    settings = get_settings()
    assert settings.log_level == "DEBUG"
    assert settings.context_token_budget == 4096


def test_logging_configuration() -> None:
    logger = configure_logging("WARNING")
    assert logger.level == logging.WARNING
    child = get_logger("scanner")
    assert child.name == "app.scanner"
