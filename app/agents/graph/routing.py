"""Pure conditional-edge routing functions for the LangGraph multi-agent pipeline.

Each function reads only ``GraphState`` with zero side effects so every branch
is trivially unit-testable in isolation.
"""

from __future__ import annotations

from typing import Literal

from app.agents.graph.state import GraphState
from app.agents.models import StopReason

_TERMINAL_DEGRADE_REASONS = frozenset(
    {
        StopReason.BUDGET_EXCEEDED,
        StopReason.LLM_UNAVAILABLE,
        StopReason.GUARDRAIL_BLOCKED,
        StopReason.NO_EVIDENCE,
    }
)


def route_after_any(state: GraphState) -> Literal["continue", "degrade"]:
    """Route to ``degrade`` whenever a terminal error or guardrail stop reason is set."""
    if state.stop_reason in _TERMINAL_DEGRADE_REASONS:
        return "degrade"
    return "continue"


def route_after_retriever(state: GraphState) -> Literal["retriever", "analyst", "degrade"]:
    """Decide whether retrieval continues, proceeds to Analyst, or degrades."""
    if route_after_any(state) == "degrade" or not state.evidence:
        return "degrade"
    if state.stop_reason == StopReason.MAX_STEPS:
        return "analyst"

    soft_limit = int(state.token_budget * state.budget_soft_limit_ratio)
    has_pending = bool(state.plan and any(s.status == "pending" for s in state.plan.steps))
    recent = " ".join(state.scratchpad[-2:]).lower()
    stopped_intentionally = any(
        marker in recent
        for marker in ("finish", "blocked duplicate", "soft budget", "preserving remaining")
    )
    if (
        has_pending
        and state.step_count < state.max_steps
        and state.total_tokens < soft_limit
        and not stopped_intentionally
    ):
        return "retriever"
    return "analyst"


def route_after_analyst(state: GraphState) -> Literal["verifier", "output_guard", "degrade"]:
    """Route from Analyst to Verifier, soft-limit OutputGuard, or Degrade."""
    if route_after_any(state) == "degrade" or state.draft is None:
        return "degrade"
    soft_limit = int(state.token_budget * state.budget_soft_limit_ratio)
    if state.total_tokens >= soft_limit:
        return "output_guard"
    return "verifier"


def route_after_verifier(state: GraphState) -> Literal["analyst", "output_guard", "degrade"]:
    """Route from Verifier to retry Analyst, OutputGuard on pass, or Degrade on failure."""
    if route_after_any(state) == "degrade":
        return "degrade"
    if state.verdict is not None and state.verdict.passed:
        return "output_guard"
    if state.verifier_attempts < state.verifier_max_attempts:
        return "analyst"
    return "degrade"
