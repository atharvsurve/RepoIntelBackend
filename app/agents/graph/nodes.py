"""Thin LangGraph node wrappers calling existing RepoIntel agents and guardrails.

Each node receives ``GraphState`` + ``Deps``, delegates work to the existing
unchanged agent/helper, and returns only the modified state fields.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from app.agents.baseline import degrade_with_context, flush_run_metrics
from app.agents.evidence import check_run_cancelled, evidence_from_context_package
from app.agents.graph.deps import Deps
from app.agents.graph.state import GraphState, to_run_state
from app.agents.models import RunState, StopReason
from app.agents.retriever import prefetch_sub_questions
from app.context import ContextAssembler
from app.guardrails import sanitize_final_output, screen_evidence_for_injections, screen_input
from app.llm import (
    LLMBudgetExceeded,
    LLMError,
    LLMInvalidOutput,
    LLMRateLimit,
    LLMTimeout,
    LLMUnavailable,
)


def _clone_run_state(state: GraphState) -> RunState:
    return to_run_state(state).model_copy(deep=True)


def _check_node_budget(state: GraphState, deps: Deps) -> dict[str, Any] | None:
    """Enforce cooperative cancel, wall-clock, cost, and token limits at node boundaries."""
    check_run_cancelled()
    elapsed_s = time.perf_counter() - deps.start_time_s
    if elapsed_s > deps.settings.max_run_seconds:
        return {
            "stop_reason": StopReason.BUDGET_EXCEEDED,
            "degrade_note": f"Wall-clock limit exceeded ({elapsed_s:.1f}s).",
        }
    if state.total_tokens >= state.token_budget:
        return {
            "stop_reason": StopReason.BUDGET_EXCEEDED,
            "degrade_note": (
                f"Token budget exceeded ({state.total_tokens} >= {state.token_budget})."
            ),
        }
    if state.cost_budget_usd > 0 and state.cost_usd >= state.cost_budget_usd:
        return {
            "stop_reason": StopReason.BUDGET_EXCEEDED,
            "degrade_note": f"Cost budget exceeded (${state.cost_usd:.4f}).",
        }
    return None


def _run_agent_stage(
    state: GraphState,
    deps: Deps,
    stage: str,
    fn: Callable[[RunState], RunState],
) -> tuple[RunState | None, dict[str, Any] | None]:
    """Run an agent stage with node-boundary budget checks and error mapping.

    Transient LLM errors (``LLMTimeout``, ``LLMRateLimit``, ``LLMUnavailable``)
    are re-raised so LangGraph's per-node ``RetryPolicy`` can retry them.
    """
    budget_err = _check_node_budget(state, deps)
    if budget_err is not None:
        return None, budget_err

    t0 = time.perf_counter()
    work = _clone_run_state(state)
    try:
        updated = fn(work)
        elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
        latencies = dict(updated.agent_latencies_ms)
        latencies[stage] = round(latencies.get(stage, 0.0) + elapsed, 2)
        updated.agent_latencies_ms = latencies
        return updated, None
    except LLMBudgetExceeded as exc:
        elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
        latencies = dict(state.agent_latencies_ms)
        latencies[stage] = round(latencies.get(stage, 0.0) + elapsed, 2)
        return None, {
            "stop_reason": StopReason.BUDGET_EXCEEDED,
            "degrade_note": f"Budget exceeded ({exc}); returning engine context.",
            "agent_latencies_ms": latencies,
        }
    except (LLMTimeout, LLMRateLimit, LLMUnavailable):
        # Propagate transient errors for LangGraph RetryPolicy (runner degrades if exhausted)
        raise
    except (LLMInvalidOutput, LLMError) as exc:
        elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
        latencies = dict(state.agent_latencies_ms)
        latencies[stage] = round(latencies.get(stage, 0.0) + elapsed, 2)
        return None, {
            "stop_reason": StopReason.LLM_UNAVAILABLE,
            "error_detail": str(exc).splitlines()[0][:240],
            "degrade_note": f"LLM unavailable ({exc}); returning engine context.",
            "agent_latencies_ms": latencies,
        }


def input_guard_node(state: GraphState, deps: Deps) -> dict[str, Any]:
    """Screen user query for prompt injection or excessive length."""
    guard = screen_input(
        state.task, max_chars=deps.settings.max_query_chars, tracer=deps.tracer
    )
    if not guard.allowed:
        return {
            "stop_reason": StopReason.GUARDRAIL_BLOCKED,
            "final_answer": f"Request blocked: {guard.reason}",
            "degrade_note": f"Request blocked: {guard.reason}",
        }
    return {}


def router_node(state: GraphState, deps: Deps) -> dict[str, Any]:
    """Classify task type and enforce router-level guardrails."""
    updated, err = _run_agent_stage(state, deps, "router", deps.router.run)
    if err is not None:
        return err
    assert updated is not None
    return {
        "route": updated.route,
        "token_budget": updated.token_budget,
        "total_tokens": updated.total_tokens,
        "cost_usd": updated.cost_usd,
        "agent_tokens": updated.agent_tokens,
        "agent_latencies_ms": updated.agent_latencies_ms,
        "prompt_versions": updated.prompt_versions,
        "temperature_effective": updated.temperature_effective,
        "stop_reason": updated.stop_reason,
        "final_answer": updated.final_answer,
    }


def base_context_node(state: GraphState, deps: Deps) -> dict[str, Any]:
    """Assemble initial engine ContextPackage once without calling an LLM."""
    t0 = time.perf_counter()
    base_pkg = ContextAssembler(deps.settings, app_context=deps.app_context).assemble(
        deps.repo_root, state.task, total_budget=deps.settings.per_call_context_budget
    )
    deps.app_context.last_context_package = base_pkg
    deps.base_pkg = base_pkg
    ev = evidence_from_context_package(base_pkg)
    latencies = dict(state.agent_latencies_ms)
    latencies["base_context"] = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "repo_map": base_pkg.repository_map,
        "evidence": ev,
        "agent_latencies_ms": latencies,
    }


def planner_node(state: GraphState, deps: Deps) -> dict[str, Any]:
    """Decompose task into sub-questions and retrieval steps."""
    updated, err = _run_agent_stage(state, deps, "planner", deps.planner.run)
    if err is not None:
        return err
    assert updated is not None
    return {
        "plan": updated.plan,
        "total_tokens": updated.total_tokens,
        "cost_usd": updated.cost_usd,
        "agent_tokens": updated.agent_tokens,
        "agent_latencies_ms": updated.agent_latencies_ms,
        "prompt_versions": updated.prompt_versions,
        "stop_reason": updated.stop_reason,
    }


def prefetch_node(state: GraphState, deps: Deps) -> dict[str, Any]:
    """Deterministically prefetch or reuse evidence for planner sub-questions."""
    work = _clone_run_state(state)
    prev_pad = len(work.scratchpad)
    prefetch_sub_questions(work, deps.tool_runner)
    return {
        "plan": work.plan,
        "evidence": work.evidence,
        "scratchpad": work.scratchpad[prev_pad:],
        "tool_calls": work.tool_calls,
    }


def retriever_node(state: GraphState, deps: Deps) -> dict[str, Any]:
    """Execute bounded tool-based retrieval and screen evidence for injections."""
    prev_pad = len(state.scratchpad)
    updated, err = _run_agent_stage(state, deps, "retriever", deps.retriever.run)
    if err is not None:
        return err
    assert updated is not None
    flags = screen_evidence_for_injections(
        [(e.evidence_id, e.file_path, e.content) for e in updated.evidence],
        tracer=deps.tracer,
    )
    return {
        "plan": updated.plan,
        "evidence": updated.evidence,
        "scratchpad": updated.scratchpad[prev_pad:],
        "step_count": updated.step_count,
        "tool_calls": updated.tool_calls,
        "total_tokens": updated.total_tokens,
        "cost_usd": updated.cost_usd,
        "agent_tokens": updated.agent_tokens,
        "agent_latencies_ms": updated.agent_latencies_ms,
        "prompt_versions": updated.prompt_versions,
        "injection_flags": flags,
        "stop_reason": updated.stop_reason,
        "final_answer": updated.final_answer,
    }


def analyst_node(state: GraphState, deps: Deps) -> dict[str, Any]:
    """Synthesize evidence-cited answer or review draft."""
    updated, err = _run_agent_stage(state, deps, "analyst", deps.analyst.run)
    if err is not None:
        return err
    assert updated is not None
    return {
        "evidence": updated.evidence,
        "draft": updated.draft,
        "total_tokens": updated.total_tokens,
        "cost_usd": updated.cost_usd,
        "agent_tokens": updated.agent_tokens,
        "agent_latencies_ms": updated.agent_latencies_ms,
        "prompt_versions": updated.prompt_versions,
    }


def verifier_node(state: GraphState, deps: Deps) -> dict[str, Any]:
    """Audit draft against evidence spans and deterministic grounding rules."""
    updated, err = _run_agent_stage(state, deps, "verifier", deps.verifier.run)
    if err is not None:
        return err
    assert updated is not None
    return {
        "verdict": updated.verdict,
        "verification_status": updated.verification_status,
        "verifier_attempts": updated.verifier_attempts,
        "grounding_report": updated.grounding_report,
        "total_tokens": updated.total_tokens,
        "cost_usd": updated.cost_usd,
        "agent_tokens": updated.agent_tokens,
        "agent_latencies_ms": updated.agent_latencies_ms,
        "prompt_versions": updated.prompt_versions,
    }


def output_guard_node(state: GraphState, deps: Deps) -> dict[str, Any]:
    """Sanitize final answer and set verification flags on normal/soft-limit exit."""
    draft_text = state.draft.answer if state.draft is not None else state.final_answer
    soft_limit = int(state.token_budget * state.budget_soft_limit_ratio)
    if state.total_tokens >= soft_limit and state.verdict is None:
        return {
            "verified": False,
            "verification_status": "UNVERIFIED",
            "stop_reason": state.stop_reason or StopReason.COMPLETED,
            "final_answer": sanitize_final_output(draft_text),
        }
    v_status = state.verdict.verification_status if state.verdict else state.verification_status
    return {
        "verification_status": v_status,
        "verified": (v_status == "VERIFIED") and (state.stop_reason is None),
        "stop_reason": state.stop_reason or StopReason.COMPLETED,
        "final_answer": sanitize_final_output(draft_text),
    }


def degrade_node(state: GraphState, deps: Deps) -> dict[str, Any]:
    """Preserve any completed draft (verified=False) or return fallback engine context."""
    work = _clone_run_state(state)
    if work.stop_reason is None and (
        work.verdict is not None
        and not work.verdict.passed
        and work.verifier_attempts >= state.verifier_max_attempts
    ):
        draft_ans = work.draft.answer if work.draft else ""
        return {
            "verified": False,
            "verification_status": (
                work.verdict.verification_status if work.verdict else "UNVERIFIED"
            ),
            "stop_reason": StopReason.VERIFIER_FAILED_TWICE,
            "final_answer": sanitize_final_output(
                "Verification failed twice; returning unverified draft with warnings.\n\n"
                + draft_ans
            ),
        }

    reason = work.stop_reason or StopReason.NO_EVIDENCE
    if reason in {StopReason.GUARDRAIL_BLOCKED, StopReason.NO_EVIDENCE} and work.final_answer:
        return {"verified": False, "verification_status": "UNVERIFIED", "stop_reason": reason}

    degraded = degrade_with_context(
        work,
        deps.repo_root,
        deps.settings,
        reason,
        state.degrade_note or work.final_answer or "Unable to complete request.",
        app_context=deps.app_context,
        base_pkg=deps.base_pkg,
    )
    return {
        "stop_reason": degraded.stop_reason,
        "verified": False,
        "verification_status": "UNVERIFIED",
        "degraded_context": degraded.degraded_context,
        "final_answer": degraded.final_answer,
    }


def finalize_node(state: GraphState, deps: Deps) -> dict[str, Any]:
    """Flush RunMetrics to SQLite/JSONL observability sinks."""
    elapsed_ms = (time.perf_counter() - deps.start_time_s) * 1000.0
    flush_run_metrics(deps.tracer, to_run_state(state), elapsed_ms, deps.cassette_path)
    return {}
