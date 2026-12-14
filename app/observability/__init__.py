"""Observability package: spans, SQLite/JSONL export, and structured JSON logging."""

from app.observability.logging_json import (
    JsonTraceFormatter,
    get_trace_context,
    redact_attributes,
    set_trace_context,
)
from app.observability.models import RunMetrics, Span, SpanKind, SpanStatus
from app.observability.sink import (
    SpanExporter,
    SQLiteAndJsonlSink,
    format_span_tree,
    list_runs,
    load_run_spans,
)
from app.observability.tracer import RunTracer, new_id

__all__ = [
    "JsonTraceFormatter",
    "RunMetrics",
    "RunTracer",
    "SQLiteAndJsonlSink",
    "Span",
    "SpanExporter",
    "SpanKind",
    "SpanStatus",
    "format_span_tree",
    "get_trace_context",
    "list_runs",
    "load_run_spans",
    "new_id",
    "redact_attributes",
    "set_trace_context",
]
