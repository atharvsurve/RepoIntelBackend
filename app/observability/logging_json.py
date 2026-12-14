"""Structured JSON logging with ContextVar run_id/span_id propagation and redaction.

Ensures every log record during an agent run carries trace correlation IDs while
stripping any accidental secret tokens before emission.
"""

from __future__ import annotations

import contextvars
import json
import logging
from datetime import UTC, datetime
from typing import Any

from app.repository.safeguards import redact_sensitive_text

_CURRENT_RUN_ID: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "repointel_run_id", default=None
)
_CURRENT_SPAN_ID: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "repointel_span_id", default=None
)


def get_trace_context() -> tuple[str | None, str | None]:
    """Return active ``(run_id, span_id)`` from contextvars."""
    return _CURRENT_RUN_ID.get(), _CURRENT_SPAN_ID.get()


def set_trace_context(
    run_id: str | None, span_id: str | None
) -> tuple[contextvars.Token[str | None], contextvars.Token[str | None]]:
    """Bind ``run_id`` and ``span_id`` for the active execution context."""
    return _CURRENT_RUN_ID.set(run_id), _CURRENT_SPAN_ID.set(span_id)


def reset_trace_context(
    tokens: tuple[contextvars.Token[str | None], contextvars.Token[str | None]],
) -> None:
    """Restore previous ``run_id`` and ``span_id`` contextvar tokens."""
    _CURRENT_RUN_ID.reset(tokens[0])
    _CURRENT_SPAN_ID.reset(tokens[1])


def redact_attributes(value: Any) -> Any:
    """Recursively redact sensitive strings inside dicts, lists, and scalar values."""
    if isinstance(value, str):
        return redact_sensitive_text(value)
    if isinstance(value, dict):
        return {k: redact_attributes(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_attributes(v) for v in value]
    return value


class JsonTraceFormatter(logging.Formatter):
    """Formats log records as single-line JSON including run_id, span_id, and redaction."""

    def format(self, record: logging.LogRecord) -> str:
        run_id, span_id = get_trace_context()
        payload = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "run_id": run_id,
            "span_id": span_id,
            "message": redact_sensitive_text(record.getMessage()),
        }
        return json.dumps(payload, ensure_ascii=True)
