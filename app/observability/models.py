"""Pydantic span and run-metrics models for agentic observability.

Defines the wire format persisted to SQLite ``spans`` / ``run_summaries`` and JSONL
trace files so runs can be inspected, aggregated, and replayed offline.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

SpanKind = Literal[
    "run",
    "agent",
    "llm_call",
    "tool_call",
    "guardrail",
    "retrieval",
    "context",
    "indexing",
    "http",
]
SpanStatus = Literal["ok", "error"]


class Span(BaseModel):
    """Single timed execution unit inside a run tree."""

    run_id: str
    span_id: str
    parent_id: str | None = None
    name: str
    kind: SpanKind
    start_time: str
    end_time: str
    duration_ms: float = Field(ge=0.0)
    status: SpanStatus = "ok"
    attributes: dict[str, Any] = Field(default_factory=dict)


class RunMetrics(BaseModel):
    """Aggregate summary recorded at the end of every baseline or multi-agent run."""

    run_id: str
    task: str
    mode: str
    stop_reason: str
    total_latency_ms: float = Field(default=0.0, ge=0.0)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    cost_usd: float = Field(default=0.0, ge=0.0)
    tool_calls: int = Field(default=0, ge=0)
    retries: int = Field(default=0, ge=0)
    verifier_outcome: str = "not_run"
    cassette_path: str | None = None
    created_at: str = ""
