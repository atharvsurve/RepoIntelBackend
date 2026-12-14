"""Request and response schemas for ask/review runs, evidence, and traces."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class CreateRunRequest(BaseModel):
    """Request payload for starting an ask or review run (no secrets/URLs accepted)."""

    task_type: Literal["ask", "review"] = "ask"
    query: str = Field(min_length=1, max_length=4000)
    mode: Literal["baseline", "multiagent"] = "multiagent"
    engine: Literal["langgraph"] = "langgraph"
    provider: Literal["ollama", "gemini", "openrouter"] | None = None
    budget_tokens: int | None = Field(default=None, ge=500, le=100_000)
    allow_cloud: bool = False


class RunResponse(BaseModel):
    """Summary representation of a run."""

    id: str
    repository_id: str
    owner_id: str
    task_type: str
    query: str
    mode: str
    engine: str
    provider: str
    cloud_used: bool
    status: str
    stop_reason: str | None = None
    verified: bool = False
    verification_status: str = "UNVERIFIED"
    tokens_total: int = 0
    tokens_by_agent: dict[str, int] = Field(default_factory=dict)
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    job_id: str | None = None
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None


class RunDetailResponse(RunResponse):
    """Full run detail including answer, claims, findings, and excluded context items."""

    answer: str = ""
    claims: list[dict[str, Any]] = Field(default_factory=list)
    findings: list[dict[str, Any]] = Field(default_factory=list)
    excluded_or_summarized: list[dict[str, Any]] = Field(default_factory=list)
    error_detail: str = ""


class EvidenceItemResponse(BaseModel):
    """Single source-anchored evidence snippet."""

    evidence_id: str
    file_path: str
    start_line: int
    end_line: int
    qualified_name: str | None = None
    symbol_type: str | None = None
    score: float = 0.0
    content: str
    source_tool: str = "base_context"
    sub_question: str = ""


class TraceResponse(BaseModel):
    """Recorded span list for a run."""

    run_id: str
    spans: list[dict[str, Any]]
