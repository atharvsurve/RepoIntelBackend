"""Observability span wrapper and cloud-tracing guard for LangGraph nodes.

Provides ``traced_node`` so every graph node executes inside one structured span
matching legacy trace schemas, plus ``enforce_no_cloud_tracing`` to block
accidental LangSmith/LangChain hosted tracing at startup.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from typing import Any

from app.agents.graph.deps import Deps
from app.agents.graph.state import GraphState

_AGENT_NODES = frozenset({"router", "planner", "retriever", "analyst", "verifier"})
_GUARDRAIL_NODES = frozenset({"input_guard", "output_guard"})
_TRACING_BOOL_VARS = ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2")
_TRACING_KEY_VARS = ("LANGSMITH_API_KEY", "LANGCHAIN_API_KEY")


def enforce_no_cloud_tracing(allow_cloud: bool) -> None:
    """Refuse to run if LangSmith/LangChain tracing env vars are active without opt-in."""
    if allow_cloud:
        return
    active: list[str] = []
    for name in _TRACING_BOOL_VARS:
        val = os.environ.get(name, "").strip().lower()
        if val in {"1", "true", "yes", "on"}:
            active.append(name)
    for name in _TRACING_KEY_VARS:
        if os.environ.get(name, "").strip():
            active.append(name)
    if active:
        vars_str = ", ".join(active)
        raise RuntimeError(
            f"Hosted LangSmith/LangChain tracing env vars ({vars_str}) are set, "
            "but cloud tracing is blocked by default. Unset them or pass --allow-cloud."
        )


def traced_node(
    node_name: str,
    fn: Callable[[GraphState, Deps], dict[str, Any]],
) -> Callable[[GraphState, Deps], dict[str, Any]]:
    """Wrap a graph node in a single ``RunTracer`` span with standard attributes."""
    if node_name in _GUARDRAIL_NODES:
        kind = "guardrail"
        span_name = f"guardrail:{node_name}"
    elif node_name in _AGENT_NODES:
        kind = "agent"
        span_name = f"agent:{node_name}"
    else:
        kind = "agent"
        span_name = f"node:{node_name}"

    def _wrapped(state: GraphState, deps: Deps) -> dict[str, Any]:
        t0 = time.perf_counter()
        attrs: dict[str, Any] = {"run_id": state.run_id, "agent": node_name}
        if node_name in state.prompt_versions:
            attrs["prompt_version"] = state.prompt_versions[node_name]
        with deps.tracer.span(span_name, kind, **attrs) as sp:  # type: ignore[arg-type]
            out = fn(state, deps)
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            agent_toks = out.get("agent_tokens", state.agent_tokens)
            p_vers = out.get("prompt_versions", state.prompt_versions)
            sp["latency_ms"] = elapsed_ms
            sp["tokens"] = agent_toks.get(node_name, 0)
            sp["cost_usd"] = out.get("cost_usd", state.cost_usd)
            if node_name in p_vers:
                sp["prompt_name"] = node_name
                sp["prompt_version"] = p_vers[node_name]
            if node_name == "verifier":
                sp["retries"] = out.get("verifier_attempts", state.verifier_attempts)
            return out

    return _wrapped
