"""RunTracer managing nested spans, timings, secret redaction, and sink export.

Tracks parent-child span nesting automatically via a stack and updates contextvars
so every structured log line and nested engine operation shares correlation IDs.
"""

from __future__ import annotations

import contextvars
import logging
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from app.observability.errors import classify_exception
from app.observability.logging_json import (
    get_correlation_context,
    redact_attributes,
    reset_trace_context,
    set_trace_context,
)
from app.observability.models import RunMetrics, Span, SpanKind, SpanStatus
from app.observability.sink import SpanExporter

logger = logging.getLogger(__name__)

_ACTIVE_TRACER: contextvars.ContextVar[RunTracer | None] = contextvars.ContextVar(
    "repointel_active_tracer", default=None
)


def new_id(prefix: str = "") -> str:
    """Generate a compact unique identifier."""
    raw = uuid.uuid4().hex[:12]
    return f"{prefix}{raw}" if prefix else raw


def get_active_tracer() -> RunTracer | None:
    """Return the active ``RunTracer`` bound to the current execution context."""
    return _ACTIVE_TRACER.get()


@contextmanager
def active_span(
    name: str,
    kind: SpanKind,
    tracer: RunTracer | None = None,
    **initial_attrs: Any,
) -> Iterator[dict[str, Any]]:
    """Open a nested span on ``tracer`` (or the active ContextVar tracer), or no-op safely."""
    target = tracer or get_active_tracer()
    if target is None or not target.enabled:
        attrs: dict[str, Any] = dict(initial_attrs)
        yield attrs
        return
    with target.span(name, kind, **initial_attrs) as attrs:
        yield attrs


class RunTracer:
    """Tracks hierarchical spans and metrics for a single agentic run."""

    def __init__(
        self,
        run_id: str | None = None,
        exporters: list[SpanExporter] | None = None,
        *,
        enabled: bool = True,
    ) -> None:
        self.run_id = run_id or new_id("run_")
        self.exporters = exporters or []
        self.enabled = enabled
        self._stack: list[str] = []
        self.spans: list[Span] = []

    @contextmanager
    def span(
        self,
        name: str,
        kind: SpanKind,
        **initial_attrs: Any,
    ) -> Iterator[dict[str, Any]]:
        """Time a block as a child of the active span and export it on exit."""
        if not self.enabled:
            attrs: dict[str, Any] = dict(initial_attrs)
            yield attrs
            return

        span_id = new_id("sp_")
        parent_id = self._stack[-1] if self._stack else None
        attrs = dict(initial_attrs)
        corr = get_correlation_context()
        if corr["request_id"] and "http_request_id" not in attrs:
            attrs["http_request_id"] = corr["request_id"]

        self._stack.append(span_id)
        tokens = set_trace_context(self.run_id, span_id)
        tracer_tok = _ACTIVE_TRACER.set(self)
        t0 = time.perf_counter()
        start_iso = datetime.now(UTC).isoformat()
        status: SpanStatus = "ok"

        try:
            yield attrs
        except Exception as exc:
            status = "error"
            attrs["error_type"] = type(exc).__name__
            attrs["error_category"] = classify_exception(exc).value
            attrs["error_message"] = str(exc)
            raise
        finally:
            duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            end_iso = datetime.now(UTC).isoformat()
            self._stack.pop()
            _ACTIVE_TRACER.reset(tracer_tok)
            reset_trace_context(tokens)

            recorded = Span(
                run_id=self.run_id,
                span_id=span_id,
                parent_id=parent_id,
                name=name,
                kind=kind,
                start_time=start_iso,
                end_time=end_iso,
                duration_ms=duration_ms,
                status=status,
                attributes=redact_attributes(attrs),
            )
            self.spans.append(recorded)
            for exporter in self.exporters:
                try:
                    exporter.export_span(recorded)
                except Exception as exp_exc:  # noqa: BLE001
                    logger.warning(
                        "SpanExporter %s failed (isolated): %s",
                        type(exporter).__name__,
                        type(exp_exc).__name__,
                    )

    def record_run_metrics(self, metrics: RunMetrics) -> None:
        """Persist final run summary metrics to all configured exporters."""
        if not self.enabled:
            return
        for exporter in self.exporters:
            try:
                exporter.export_run_metrics(metrics)
            except Exception as exp_exc:  # noqa: BLE001
                logger.warning(
                    "SpanExporter %s metrics failed (isolated): %s",
                    type(exporter).__name__,
                    type(exp_exc).__name__,
                )
