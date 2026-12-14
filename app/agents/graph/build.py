"""Builds and compiles the LangGraph ``StateGraph`` for RepoIntel multi-agent runs.

Wires all nodes with ``traced_node`` observability wrappers, per-node transient
``RetryPolicy``, pure conditional edges, optional SQLite checkpointer, and Mermaid export.
"""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import RetryPolicy

from app.agents.graph.deps import Deps
from app.agents.graph.nodes import (
    analyst_node,
    base_context_node,
    degrade_node,
    finalize_node,
    input_guard_node,
    output_guard_node,
    planner_node,
    prefetch_node,
    retriever_node,
    router_node,
    verifier_node,
)
from app.agents.graph.routing import (
    route_after_analyst,
    route_after_any,
    route_after_retriever,
    route_after_verifier,
)
from app.agents.graph.state import GraphState
from app.agents.graph.tracing import traced_node
from app.llm import LLMRateLimit, LLMTimeout, LLMUnavailable


def is_transient_llm_error(exc: BaseException) -> bool:
    """Return True only for transient LLM transport/availability errors."""
    return isinstance(
        exc,
        (LLMTimeout, LLMRateLimit, LLMUnavailable, TimeoutError, ConnectionError),
    )


def default_llm_retry_policy(*, max_attempts: int = 3) -> RetryPolicy:
    """Exponential backoff + jitter retry policy for transient LLM errors only."""
    return RetryPolicy(
        initial_interval=0.1,
        backoff_factor=2.0,
        max_interval=4.0,
        max_attempts=max_attempts,
        jitter=True,
        retry_on=is_transient_llm_error,
    )


def _wire_graph(
    deps: Deps | None,
    *,
    retry_policy: RetryPolicy | None = None,
    checkpointer: Any = None,
) -> CompiledStateGraph[GraphState, Any, Any, Any]:
    builder: StateGraph[GraphState, Any, Any, Any] = StateGraph(GraphState)
    policy = retry_policy or default_llm_retry_policy()

    def _wrap(name: str, fn: Any) -> Any:
        if deps is None:
            return lambda s: {}
        wrapped = traced_node(name, fn)
        return lambda s: wrapped(s, deps)

    builder.add_node("input_guard", _wrap("input_guard", input_guard_node))
    builder.add_node("router", _wrap("router", router_node), retry_policy=policy)
    builder.add_node("base_context", _wrap("base_context", base_context_node))
    builder.add_node("planner", _wrap("planner", planner_node), retry_policy=policy)
    builder.add_node("prefetch", _wrap("prefetch", prefetch_node))
    builder.add_node("retriever", _wrap("retriever", retriever_node), retry_policy=policy)
    builder.add_node("analyst", _wrap("analyst", analyst_node), retry_policy=policy)
    builder.add_node("verifier", _wrap("verifier", verifier_node), retry_policy=policy)
    builder.add_node("output_guard", _wrap("output_guard", output_guard_node))
    builder.add_node("degrade", _wrap("degrade", degrade_node))
    builder.add_node("finalize", _wrap("finalize", finalize_node))

    builder.add_edge(START, "input_guard")
    builder.add_conditional_edges(
        "input_guard", route_after_any, {"continue": "router", "degrade": "degrade"}
    )
    builder.add_conditional_edges(
        "router", route_after_any, {"continue": "base_context", "degrade": "degrade"}
    )
    builder.add_edge("base_context", "planner")
    builder.add_conditional_edges(
        "planner", route_after_any, {"continue": "prefetch", "degrade": "degrade"}
    )
    builder.add_edge("prefetch", "retriever")
    builder.add_conditional_edges(
        "retriever",
        route_after_retriever,
        {"retriever": "retriever", "analyst": "analyst", "degrade": "degrade"},
    )
    builder.add_conditional_edges(
        "analyst",
        route_after_analyst,
        {"verifier": "verifier", "output_guard": "output_guard", "degrade": "degrade"},
    )
    builder.add_conditional_edges(
        "verifier",
        route_after_verifier,
        {"analyst": "analyst", "output_guard": "output_guard", "degrade": "degrade"},
    )
    builder.add_edge("output_guard", "finalize")
    builder.add_edge("degrade", "finalize")
    builder.add_edge("finalize", END)

    return builder.compile(checkpointer=checkpointer)


def build_multiagent_graph(
    deps: Deps,
    *,
    checkpointer: Any = None,
    retry_policy: RetryPolicy | None = None,
) -> CompiledStateGraph[GraphState, Any, Any, Any]:
    """Construct and compile the multi-agent ``StateGraph``."""
    return _wire_graph(deps, retry_policy=retry_policy, checkpointer=checkpointer)


def export_graph_mermaid() -> str:
    """Render the compiled ``StateGraph`` topology as a Mermaid flowchart."""
    compiled = _wire_graph(None)
    return compiled.get_graph().draw_mermaid()
