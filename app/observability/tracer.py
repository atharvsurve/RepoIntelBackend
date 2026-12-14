"""RunTracer managing nested spans, timings, secret redaction, and sink export.

Tracks parent-child span nesting automatically via a stack and updates contextvars
so every structured log line during execution carries ``run_id`` and ``span_id``.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from app.observability.logging_json import (
    redact_attributes,
    reset_trace_context,
    set_trace_context,
)
from app.observability.models import RunMetrics, Span, SpanKind, SpanStatus
from app.observability.sink import SpanExporter


def new_id(prefix: str = "") -> str:
    """Generate a compact unique identifier."""
    raw = uuid.uuid4().hex[:12]
    return f"{prefix}{raw}" if prefix else raw


class RunTracer:
    """Tracks hierarchical spans and metrics for a single agentic run."""

    def __init__(
        self,
        run_id: str | None = None,
        exporters: list[SpanExporter] | None = None,
    ) -> None:
        self.run_id = run_id or new_id("run_")
        self.exporters = exporters or []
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
        span_id = new_id("sp_")
        parent_id = self._stack[-1] if self._stack else None
        attrs: dict[str, Any] = dict(initial_attrs)
        self._stack.append(span_id)
        tokens = set_trace_context(self.run_id, span_id)
        t0 = time.perf_counter()
        start_iso = datetime.now(UTC).isoformat()
        status: SpanStatus = "ok"

        try:
            yield attrs
        except Exception as exc:
            status = "error"
            attrs["error_type"] = type(exc).__name__
            attrs["error_message"] = str(exc)
            raise
        finally:
            duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            end_iso = datetime.now(UTC).isoformat()
            self._stack.pop()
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
                exporter.export_span(recorded)

    def record_run_metrics(self, metrics: RunMetrics) -> None:
        """Flush final RunMetrics to all configured exporters."""
        for exporter in self.exporters:
            exporter.export_run_metrics(metrics)
