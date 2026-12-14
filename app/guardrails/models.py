"""Pydantic models for input screening, evidence injection flags, and grounding checks.

Defines typed boundaries shared by Guardrails, Agents, and the Eval harness.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class InputGuardResult(BaseModel):
    """Outcome of deterministic pre-router input screening."""

    allowed: bool
    reason: str = ""
    flags: list[str] = Field(default_factory=list)
    sanitized_task: str = ""


class InjectionFlag(BaseModel):
    """Flag raised when repository text contains instruction-like injection patterns."""

    evidence_id: str
    file_path: str
    pattern_label: str
    excerpt: str


class GroundingReport(BaseModel):
    """Deterministic verification of cited evidence IDs, file line ranges, and claim coverage."""

    valid: bool
    verified_citations: int = 0
    missing_evidence_ids: list[str] = Field(default_factory=list)
    invalid_locations: list[str] = Field(default_factory=list)
    uncited_claims: list[str] = Field(default_factory=list)
