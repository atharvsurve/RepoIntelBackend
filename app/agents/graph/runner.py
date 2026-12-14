"""Execution and resume entrypoints for the LangGraph multi-agent engine.

Supports ``run_graph()``, ``resume_graph()`` via SQLite checkpointing,
``stream_mode="updates"`` progress callbacks, cloud-tracing guards, and
graceful error-to-``StopReason`` mapping.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from langgraph.errors import GraphRecursionError

from app.agents.baseline import degrade_with_context, flush_run_metrics
from app.agents.evidence import cancel_scope, reset_cancel_check, set_cancel_check
from app.agents.graph.build import build_multiagent_graph
from app.agents.graph.checkpoint import open_checkpoint_saver, touch_checkpoint_run
from app.agents.graph.deps import Deps, build_deps
from app.agents.graph.state import GraphState, append_str, merge_evidence, to_run_state
from app.agents.graph.tracing import enforce_no_cloud_tracing
from app.agents.models import RunState, StopReason
from app.config import Settings
from app.llm import LLMClient, LLMRateLimit, LLMTimeout, LLMUnavailable
from app.observability import RunTracer, new_id
from app.runtime import AppContext

logger = logging.getLogger(__name__)
StreamCallback = Callable[[str, dict[str, Any]], None]


def format_stream_progress(node_name: str, update: dict[str, Any], max_steps: int) -> str:
    """Format a concise one-line progress update for CLI streaming."""
    if node_name == "retriever":
        step = update.get("step_count", "?")
        return f"retrieving step {step} of {max_steps}..."
    if node_name == "verifier":
        verdict = update.get("verdict")
        if verdict is not None:
            return f"verifier done (status={verdict.verification_status})"
    return f"{node_name} done"


def _apply_update(state: GraphState, update: dict[str, Any]) -> GraphState:
    data = state.model_dump()
    for key, val in update.items():
        if key == "evidence":
            data["evidence"] = [
                e.model_dump()
                for e in merge_evidence(state.evidence, list(val))
            ]
        elif key == "scratchpad":
            data["scratchpad"] = append_str(state.scratchpad, list(val))
        else:
            data[key] = val
    return GraphState.model_validate(data)


def _execute_stream(
    graph: Any,
    graph_input: GraphState | None,
    config: dict[str, Any],
    deps: Deps,
    base_state: GraphState,
    *,
    stream_callback: StreamCallback | None,
    has_checkpointer: bool,
) -> RunState:
    current = base_state
    try:
        for chunk in graph.stream(graph_input, config=config, stream_mode="updates"):
            if not isinstance(chunk, dict):
                continue
            for node_name, update in chunk.items():
                if isinstance(update, dict):
                    current = _apply_update(current, update)
                if stream_callback is not None:
                    stream_callback(node_name, update if isinstance(update, dict) else {})
        if has_checkpointer:
            snap = graph.get_state(config)
            if snap is not None and snap.values:
                return to_run_state(snap.values)
        return to_run_state(current)
    except GraphRecursionError:
        reason = StopReason.MAX_STEPS
        note = "Maximum graph recursion limit reached."
        err_detail = ""
        logger.warning("Run %s degraded (%s): %s", base_state.run_id, reason.value, note)
    except (LLMTimeout, LLMRateLimit, LLMUnavailable) as exc:
        reason = StopReason.LLM_UNAVAILABLE
        note = f"LLM unavailable ({exc}); returning engine context."
        err_detail = str(exc).splitlines()[0][:240]
        logger.warning("Run %s degraded (%s): %s", base_state.run_id, reason.value, err_detail)

    if has_checkpointer:
        snap = graph.get_state(config)
        if snap is not None and snap.values:
            fallback = to_run_state(snap.values)
        else:
            fallback = to_run_state(current)
    else:
        fallback = to_run_state(current)

    if err_detail:
        fallback.error_detail = err_detail
    degrade_with_context(
        fallback,
        deps.repo_root,
        deps.settings,
        reason,
        note,
        app_context=deps.app_context,
        base_pkg=deps.base_pkg,
    )
    elapsed_ms = (time.perf_counter() - deps.start_time_s) * 1000.0
    flush_run_metrics(deps.tracer, fallback, elapsed_ms, deps.cassette_path)
    return fallback


def run_graph(
    repo_root: Path | str,
    task: str,
    llm: LLMClient,
    settings: Settings | None = None,
    *,
    task_type: Literal["ask", "review"] = "ask",
    tracer: RunTracer | None = None,
    cassette_path: str | None = None,
    max_steps: int = 8,
    app_context: AppContext | None = None,
    checkpointer: Any = None,
    use_checkpointing: bool = True,
    stream_callback: StreamCallback | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> RunState:
    """Execute the LangGraph multi-agent pipeline and return ``RunState``."""
    cfg = settings or Settings()
    enforce_no_cloud_tracing(cfg.allow_cloud)
    root = Path(repo_root).resolve()
    run_id = tracer.run_id if tracer else new_id("run_")
    t0 = time.perf_counter()

    deps = build_deps(
        root,
        llm,
        cfg,
        run_id=run_id,
        tracer=tracer,
        cassette_path=cassette_path,
        app_context=app_context,
        start_time_s=t0,
    )

    conn = None
    active_cp = checkpointer
    if active_cp is None and use_checkpointing:
        active_cp, conn = open_checkpoint_saver(root, cfg)
        touch_checkpoint_run(conn, run_id)

    try:
        graph = build_multiagent_graph(deps, checkpointer=active_cp)
        initial = GraphState(
            run_id=run_id,
            repo_root=str(root),
            task=task,
            mode="multiagent",
            requested_task_type=task_type,
            max_steps=max_steps,
            token_budget=cfg.max_run_tokens,
            cost_budget_usd=cfg.max_run_cost_usd,
            verifier_max_attempts=cfg.verifier_max_attempts,
            budget_soft_limit_ratio=cfg.budget_soft_limit_ratio,
        )
        recursion_limit = max(cfg.langgraph_recursion_limit, max_steps * 4)
        config: dict[str, Any] = {
            "recursion_limit": recursion_limit,
            "configurable": {"thread_id": run_id},
        }
        cancel_tok = set_cancel_check(cancel_check)
        try:
            with deps.tracer.span(
                "multiagent_run", "run", task=task, mode="multiagent", engine="langgraph"
            ):
                return _execute_stream(
                    graph,
                    initial,
                    config,
                    deps,
                    initial,
                    stream_callback=stream_callback,
                    has_checkpointer=active_cp is not None,
                )
        finally:
            reset_cancel_check(cancel_tok)
    finally:
        if conn is not None:
            conn.close()


def resume_graph(
    repo_root: Path | str,
    run_id: str,
    llm: LLMClient,
    settings: Settings | None = None,
    *,
    cassette_path: str | None = None,
    tracer: RunTracer | None = None,
    app_context: AppContext | None = None,
    checkpointer: Any = None,
    stream_callback: StreamCallback | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> RunState:
    """Resume a previously checkpointed LangGraph run by ``run_id``."""
    cfg = settings or Settings()
    enforce_no_cloud_tracing(cfg.allow_cloud)
    root = Path(repo_root).resolve()
    t0 = time.perf_counter()

    conn = None
    active_cp = checkpointer
    if active_cp is None:
        active_cp, conn = open_checkpoint_saver(root, cfg)

    try:
        config: dict[str, Any] = {"configurable": {"thread_id": run_id}}
        temp_deps = build_deps(
            root,
            llm,
            cfg,
            run_id=run_id,
            tracer=tracer,
            cassette_path=cassette_path,
            app_context=app_context,
            start_time_s=t0,
        )
        graph = build_multiagent_graph(temp_deps, checkpointer=active_cp)
        snap = graph.get_state(config)
        if snap is None or not snap.values:
            raise RuntimeError(f"No checkpoint found for run_id '{run_id}'.")

        saved = GraphState.model_validate(snap.values)
        if conn is not None:
            touch_checkpoint_run(conn, run_id)
        recursion_limit = max(cfg.langgraph_recursion_limit, saved.max_steps * 4)
        config["recursion_limit"] = recursion_limit

        with (
            temp_deps.tracer.span(
                "multiagent_resume",
                "run",
                task=saved.task,
                mode="multiagent",
                engine="langgraph",
            ),
            cancel_scope(cancel_check),
        ):
            return _execute_stream(
                graph,
                None,
                config,
                temp_deps,
                saved,
                stream_callback=stream_callback,
                has_checkpointer=True,
            )
    finally:
        if conn is not None:
            conn.close()
