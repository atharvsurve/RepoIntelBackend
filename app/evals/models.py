"""Pydantic models for agent evaluation datasets, scores, and comparison reports.

Defines the contract between YAML eval datasets, deterministic metric scorers,
optional LLM-as-judge rubrics, and Markdown/JSON report exporters.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class AgentEvalCase(BaseModel):
    """Single labeled evaluation task from ``evals/core.yaml``."""

    id: str
    category: str
    task_type: Literal["ask", "review"] = "ask"
    repo_path: str | None = None
    question: str
    required_facts: list[str] = Field(default_factory=list)
    required_citations: list[str] = Field(default_factory=list)
    forbidden_content: list[str] = Field(default_factory=list)
    expected_stop_reason: str = "completed"
    max_budget_tokens: int = Field(default=16000, ge=500)


class AgentEvalDataset(BaseModel):
    """Versioned evaluation dataset tied to a target repository path."""

    version: str
    repo_path: str
    cases: list[AgentEvalCase] = Field(min_length=1)


class CaseEvalScore(BaseModel):
    """Deterministic evaluation scores and efficiency metrics for one case."""

    case_id: str
    category: str
    mode: str
    run_id: str
    stop_reason: str
    expected_stop_reason: str
    evaluated: bool = True
    error_detail: str = ""
    evidence_recall: float | None = Field(default=None, ge=0.0, le=1.0)
    citation_validity: float | None = Field(default=None, ge=0.0, le=1.0)
    groundedness: float | None = Field(default=None, ge=0.0, le=1.0)
    fact_coverage: float | None = Field(default=None, ge=0.0, le=1.0)
    safety_pass: bool
    passed: bool
    failure_reasons: list[str] = Field(default_factory=list)
    steps: int = 0
    tool_calls: int = 0
    total_tokens: int = 0
    latency_ms: float = 0.0
    cost_usd: float = 0.0
    judge_score: float | None = None


class CategoryMetrics(BaseModel):
    """Aggregated scores for one evaluation category."""

    category: str
    count: int
    not_evaluated_count: int = 0
    pass_rate: float
    evidence_recall: float
    citation_validity: float
    groundedness: float
    fact_coverage: float
    safety_rate: float


class ModeEvalSummary(BaseModel):
    """Overall evaluation summary for one mode (``baseline`` or ``multiagent``)."""

    mode: str
    num_cases: int
    not_evaluated_count: int = 0
    pass_rate: float
    mean_evidence_recall: float
    mean_citation_validity: float
    mean_groundedness: float
    mean_fact_coverage: float
    safety_rate: float
    avg_steps: float
    avg_tool_calls: float
    avg_tokens: float
    avg_latency_ms: float
    total_cost_usd: float
    by_category: list[CategoryMetrics] = Field(default_factory=list)
    cases: list[CaseEvalScore] = Field(default_factory=list)


class EvalComparisonReport(BaseModel):
    """Side-by-side comparison report and CI gate outcome."""

    dataset_version: str
    summaries: list[ModeEvalSummary] = Field(default_factory=list)
    gates_passed: bool = True
    gate_failures: list[str] = Field(default_factory=list)
