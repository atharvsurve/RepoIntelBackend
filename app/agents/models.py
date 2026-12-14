"""Shared Pydantic models and RunState for the Phase 2 multi-agent pipeline.

Agents never call each other directly; every stage reads from and writes to
``RunState`` under the deterministic orchestrator loop.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from app.guardrails.models import GroundingReport, InjectionFlag

TaskClassification = Literal["ask", "review", "unanswerable", "unsafe"]
VerificationStatus = Literal["VERIFIED", "PARTIALLY_VERIFIED", "UNVERIFIED"]
PlanStepStatus = Literal["pending", "completed", "failed", "skipped"]


class StopReason(StrEnum):
    """Terminal reason explaining why a baseline or multi-agent run ended."""

    COMPLETED = "completed"
    BUDGET_EXCEEDED = "budget_exceeded"
    MAX_STEPS = "max_steps"
    VERIFIER_FAILED_TWICE = "verifier_failed_twice"
    GUARDRAIL_BLOCKED = "guardrail_blocked"
    LLM_UNAVAILABLE = "llm_unavailable"
    NO_EVIDENCE = "no_evidence"


class EvidenceItem(BaseModel):
    """Single source-anchored snippet in the shared evidence pack."""

    evidence_id: str
    file_path: str
    start_line: int = Field(default=1, ge=1)
    end_line: int = Field(default=1, ge=1)
    qualified_name: str | None = None
    symbol_type: str | None = None
    score: float = 0.0
    content: str
    source_tool: str = "base_context"
    note: str = ""
    sub_question: str = ""
    sub_questions: list[str] = Field(default_factory=list)


class RouterOutput(BaseModel):
    """Structured output returned by RouterAgent."""

    task_type: TaskClassification
    token_budget: int = Field(default=16000, ge=2000, le=50000)
    reason: str = ""


class PlanStep(BaseModel):
    """One concrete retrieval step created by PlannerAgent."""

    step_id: str = ""
    objective: str
    tool_hint: str
    query_or_symbol: str
    sub_question: str = ""
    status: PlanStepStatus = "pending"
    evidence_ids: list[str] = Field(default_factory=list)
    note: str = ""


class PlannerOutput(BaseModel):
    """Structured retrieval plan (2 to 5 concrete steps)."""

    sub_questions: list[str] = Field(default_factory=list)
    steps: list[PlanStep] = Field(min_length=1, max_length=6)


class RetrieverAction(BaseModel):
    """Single JSON action emitted by RetrieverAgent in its bounded tool loop."""

    reason: str
    action: Literal["tool", "finish"]
    tool: str = ""
    args: dict[str, Any] = Field(default_factory=dict)


class AnalystClaim(BaseModel):
    """Individual claim paired with the evidence IDs that support it."""

    statement: str
    evidence_ids: list[str] = Field(default_factory=list)


class ReviewFinding(BaseModel):
    """Structured defect, risk, or improvement finding produced for review tasks."""

    title: str
    severity: Literal["critical", "high", "medium", "low", "info"] = "medium"
    category: str = "bug"
    file_path: str = ""
    line_range: str = ""
    affected_method: str = ""
    evidence_ids: list[str] = Field(default_factory=list)
    explanation: str = ""
    impact: str = ""
    suggested_fix: str = ""
    confidence: Literal["high", "medium", "low"] = "medium"
    finding_kind: Literal["confirmed_defect", "potential_risk", "improvement"] = "potential_risk"


class AnalystOutput(BaseModel):
    """Structured answer draft produced by AnalystAgent (or baseline)."""

    answer: str
    claims: list[AnalystClaim] = Field(default_factory=list)
    findings: list[ReviewFinding] = Field(default_factory=list)
    not_found: bool = False
    answered_sub_questions: list[str] = Field(default_factory=list)
    sub_question_gaps: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)


class VerifierOutput(BaseModel):
    """Structured verification result returned by VerifierAgent."""

    passed: bool = False
    verification_status: VerificationStatus = "UNVERIFIED"
    unsupported_claims: list[str] = Field(default_factory=list)
    answered_sub_questions: list[str] = Field(default_factory=list)
    unanswered_sub_questions: list[str] = Field(default_factory=list)
    evidence_sufficient: bool = True
    feedback: str = ""

    @model_validator(mode="before")
    @classmethod
    def _coerce_llm_fields(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        if out.get("feedback") is None:
            out["feedback"] = ""
        for list_field in (
            "unsupported_claims",
            "answered_sub_questions",
            "unanswered_sub_questions",
        ):
            if out.get(list_field) is None:
                out[list_field] = []
        vs = out.get("verification_status")
        if isinstance(vs, str):
            norm = vs.strip().upper().replace(" ", "_")
            if norm in ("VERIFIED", "PARTIALLY_VERIFIED", "UNVERIFIED"):
                out["verification_status"] = norm
            else:
                out["verification_status"] = "UNVERIFIED"
        if "passed" not in out and "verification_status" in out:
            out["passed"] = out["verification_status"] in ("VERIFIED", "PARTIALLY_VERIFIED")
        return out


class RunState(BaseModel):
    """Complete mutable state passed sequentially through the orchestrator."""

    run_id: str
    repo_root: str
    task: str
    mode: Literal["baseline", "multiagent"] = "multiagent"
    requested_task_type: Literal["ask", "review"] = "ask"

    route: RouterOutput | None = None
    repo_map: str = ""
    plan: PlannerOutput | None = None
    evidence: list[EvidenceItem] = Field(default_factory=list)
    scratchpad: list[str] = Field(default_factory=list)
    injection_flags: list[InjectionFlag] = Field(default_factory=list)
    draft: AnalystOutput | None = None
    verdict: VerifierOutput | None = None
    grounding_report: GroundingReport | None = None
    final_answer: str = ""
    degraded_context: str | None = None

    step_count: int = 0
    max_steps: int = 8
    tool_calls: int = 0
    llm_calls: int = 0
    retries: int = 0
    verifier_attempts: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    cost_usd: float = 0.0
    token_budget: int = 24000
    cost_budget_usd: float = 0.25
    verified: bool = False
    verification_status: VerificationStatus = "UNVERIFIED"
    agent_tokens: dict[str, int] = Field(default_factory=dict)
    agent_latencies_ms: dict[str, float] = Field(default_factory=dict)
    temperature_effective: float | None = None
    error_detail: str = ""
    stop_reason: StopReason | None = None
    prompt_versions: dict[str, str] = Field(default_factory=dict)
