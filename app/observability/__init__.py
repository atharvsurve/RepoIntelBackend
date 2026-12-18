"""Observability package: spans, Prometheus metrics, OTLP export, and JSON logging."""

from app.observability.errors import ErrorCategory, classify_exception
from app.observability.logging_json import (
    JsonTraceFormatter,
    get_correlation_context,
    get_trace_context,
    redact_attributes,
    reset_correlation_context,
    set_correlation_context,
    set_trace_context,
)
from app.observability.models import RunMetrics, Span, SpanKind, SpanStatus
from app.observability.otel import OtlpSpanExporter
from app.observability.prometheus import ObservabilityMetrics, get_metrics_registry
from app.observability.sink import (
    SpanExporter,
    SQLiteAndJsonlSink,
    format_span_tree,
    list_runs,
    load_run_spans,
)
from app.observability.tracer import RunTracer, active_span, get_active_tracer, new_id

__all__ = [
    "ErrorCategory",
    "JsonTraceFormatter",
    "ObservabilityMetrics",
    "OtlpSpanExporter",
    "RunMetrics",
    "RunTracer",
    "SQLiteAndJsonlSink",
    "Span",
    "SpanExporter",
    "SpanKind",
    "SpanStatus",
    "active_span",
    "classify_exception",
    "format_span_tree",
    "get_active_tracer",
    "get_correlation_context",
    "get_metrics_registry",
    "get_trace_context",
    "list_runs",
    "load_run_spans",
    "new_id",
    "redact_attributes",
    "reset_correlation_context",
    "set_correlation_context",
    "set_trace_context",
]
