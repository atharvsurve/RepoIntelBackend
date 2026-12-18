"""Structured JSON logging with ContextVar correlation propagation and redaction.

Ensures every log record carries run_id, span_id, request_id, operation, and
error_category while stripping any accidental secret tokens before emission.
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
_CURRENT_REQUEST_ID: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "repointel_request_id", default=None
)
_CURRENT_OPERATION: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "repointel_operation", default=None
)
_CURRENT_ERROR_CATEGORY: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "repointel_error_category", default=None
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


def get_correlation_context() -> dict[str, str | None]:
    """Return active HTTP/task correlation attributes from contextvars."""
    return {
        "request_id": _CURRENT_REQUEST_ID.get(),
        "run_id": _CURRENT_RUN_ID.get(),
        "span_id": _CURRENT_SPAN_ID.get(),
        "operation": _CURRENT_OPERATION.get(),
        "error_category": _CURRENT_ERROR_CATEGORY.get(),
    }


def set_correlation_context(
    *,
    request_id: str | None = None,
    operation: str | None = None,
    error_category: str | None = None,
) -> tuple[
    contextvars.Token[str | None],
    contextvars.Token[str | None],
    contextvars.Token[str | None],
]:
    """Bind HTTP correlation fields into thread/task-isolated contextvars."""
    return (
        _CURRENT_REQUEST_ID.set(request_id),
        _CURRENT_OPERATION.set(operation),
        _CURRENT_ERROR_CATEGORY.set(error_category),
    )


def reset_correlation_context(
    tokens: tuple[
        contextvars.Token[str | None],
        contextvars.Token[str | None],
        contextvars.Token[str | None],
    ],
) -> None:
    """Restore correlation contextvars."""
    _CURRENT_REQUEST_ID.reset(tokens[0])
    _CURRENT_OPERATION.reset(tokens[1])
    _CURRENT_ERROR_CATEGORY.reset(tokens[2])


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
    """Formats log records as single-line JSON with correlation IDs and redaction."""

    def format(self, record: logging.LogRecord) -> str:
        corr = get_correlation_context()
        payload = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "request_id": corr["request_id"],
            "run_id": corr["run_id"],
            "trace_id": corr["run_id"],
            "span_id": corr["span_id"],
            "operation": corr["operation"],
            "error_category": corr["error_category"],
            "message": redact_sensitive_text(record.getMessage()),
        }
        return json.dumps(payload, ensure_ascii=True)
