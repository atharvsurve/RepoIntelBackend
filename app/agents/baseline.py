"""Single-pass baseline runner: one ContextAssembler call + one LLM call.

Serves as the control mode compared against the full multi-agent pipeline in
evals so multi-agent complexity must earn its cost and latency.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Literal

from app.agents.evidence import (
    evidence_from_context_package,
    format_evidence_block,
    run_agent_llm_call,
)
from app.agents.models import AnalystOutput, RunState, StopReason
from app.agents.prompts import load_prompt
from app.config import Settings
from app.context import ContextAssembler
from app.context.tokens import TokenCounter
from app.guardrails import (
    check_grounding,
    sanitize_final_output,
    screen_evidence_for_injections,
    screen_input,
)
from app.llm import LLMBudgetExceeded, LLMClient, LLMError, LLMMessage
from app.models.context import ContextPackage
from app.observability import (
    OtlpSpanExporter,
    RunMetrics,
    RunTracer,
    SpanExporter,
    SQLiteAndJsonlSink,
    get_metrics_registry,
    new_id,
)
from app.runtime import AppContext
from app.storage.pipeline import resolve_data_dir, resolve_db_path
from app.storage.sqlite_store import SQLiteStore


def make_run_tracer(repo_root: Path, settings: Settings, run_id: str) -> RunTracer:
    """Create a RunTracer honoring SQLite, JSONL, and optional OTLP settings."""
    if not settings.observability_enabled:
        return RunTracer(run_id=run_id, exporters=[], enabled=False)

    exporters: list[SpanExporter] = []
    if settings.observability_sqlite_enabled or settings.observability_jsonl_enabled:
        store = SQLiteStore(resolve_db_path(repo_root, settings))
        trace_dir = resolve_data_dir(repo_root, settings) / settings.trace_subdir
        exporters.append(
            SQLiteAndJsonlSink(
                store,
                trace_dir,
                sqlite_enabled=settings.observability_sqlite_enabled,
                jsonl_enabled=settings.observability_jsonl_enabled,
            )
        )
    if settings.otel_enabled and settings.otel_exporter_otlp_endpoint:
        exporters.append(
            OtlpSpanExporter(
                settings.otel_exporter_otlp_endpoint,
                service_name=settings.otel_service_name,
                timeout_seconds=settings.otel_export_timeout,
            )
        )
    return RunTracer(run_id=run_id, exporters=exporters, enabled=True)


def degrade_with_context(
    state: RunState,
    repo_root: Path,
    settings: Settings,
    reason: StopReason,
    note: str,
    *,
    app_context: AppContext | None = None,
    base_pkg: ContextPackage | None = None,
) -> RunState:
    """Preserve any existing draft (verified=False) or return cached/assembled context."""
    state.stop_reason = reason
    if state.draft is not None and state.draft.answer.strip():
        state.verified = False
        state.final_answer = sanitize_final_output(state.draft.answer)
        return state

    state.verified = False
    try:
        pkg = base_pkg or ContextAssembler(settings, app_context=app_context).assemble(
            repo_root,
            state.task,
            total_budget=settings.per_call_context_budget,
        )
        state.degraded_context = pkg.render_text()
    except Exception:  # noqa: BLE001
        state.degraded_context = None
    state.final_answer = sanitize_final_output(note)
    return state


def flush_run_metrics(
    tracer: RunTracer,
    state: RunState,
    elapsed_ms: float,
    cassette_path: str | None,
) -> None:
    """Record terminal RunMetrics into observability sinks."""
    outcome = "not_run"
    if state.verdict is not None:
        outcome = "pass" if state.verdict.passed else "fail"
    stop_str = (state.stop_reason or StopReason.COMPLETED).value
    engine_label = "baseline" if state.mode == "baseline" else "langgraph"
    metrics = get_metrics_registry()
    metrics.agent_runs.labels(mode=state.mode, engine=engine_label, stop_reason=stop_str).inc()
    metrics.agent_run_duration.labels(mode=state.mode, engine=engine_label).observe(
        elapsed_ms / 1000.0
    )
    if state.retries > 0:
        metrics.agent_retries.labels(stage="run").inc(state.retries)
    if outcome == "fail":
        metrics.verifier_failures.labels(status=state.verification_status).inc()
    if stop_str in {"llm_unavailable", "guardrail_blocked", "max_steps", "budget_exceeded"}:
        metrics.agent_failures.labels(category=stop_str).inc()

    tracer.record_run_metrics(
        RunMetrics(
            run_id=state.run_id,
            task=state.task,
            mode=state.mode,
            stop_reason=(state.stop_reason or StopReason.COMPLETED).value,
            total_latency_ms=round(elapsed_ms, 2),
            input_tokens=state.input_tokens,
            output_tokens=state.output_tokens,
            total_tokens=state.total_tokens,
            cost_usd=state.cost_usd,
            tool_calls=state.tool_calls,
            retries=state.retries,
            verifier_outcome=outcome,
            cassette_path=cassette_path,
        )
    )


def run_baseline(
    repo_root: Path | str,
    task: str,
    llm: LLMClient,
    settings: Settings | None = None,
    *,
    task_type: Literal["ask", "review"] = "ask",
    tracer: RunTracer | None = None,
    cassette_path: str | None = None,
) -> RunState:
    """Run single-pass baseline: one engine context package + one LLM call."""
    cfg = settings or Settings()
    root = Path(repo_root).resolve()
    run_id = tracer.run_id if tracer else new_id("run_")
    active_tracer = tracer or make_run_tracer(root, cfg, run_id)
    counter = TokenCounter(cfg.tiktoken_encoding)
    t0 = time.perf_counter()

    app_ctx = AppContext(cfg)
    state = RunState(
        run_id=run_id,
        repo_root=str(root),
        task=task,
        mode="baseline",
        requested_task_type=task_type,
        token_budget=cfg.max_run_tokens,
        cost_budget_usd=cfg.max_run_cost_usd,
    )

    pkg: ContextPackage | None = None
    with active_tracer.span("baseline_run", "run", task=task, mode="baseline"):
        guard = screen_input(task, max_chars=cfg.max_query_chars, tracer=active_tracer)
        if not guard.allowed:
            state.stop_reason = StopReason.GUARDRAIL_BLOCKED
            state.final_answer = f"Request blocked: {guard.reason}"
            flush_run_metrics(
                active_tracer, state, (time.perf_counter() - t0) * 1000.0, cassette_path
            )
            return state

        pkg = ContextAssembler(cfg, app_context=app_ctx).assemble(
            root, task, total_budget=cfg.context_token_budget
        )
        state.repo_map = pkg.repository_map
        state.evidence = evidence_from_context_package(pkg)
        if not state.evidence:
            state.stop_reason = StopReason.NO_EVIDENCE
            state.final_answer = "I could not find this in the repository."
            flush_run_metrics(
                active_tracer, state, (time.perf_counter() - t0) * 1000.0, cassette_path
            )
            return state

        state.injection_flags = screen_evidence_for_injections(
            [(e.evidence_id, e.file_path, e.content) for e in state.evidence],
            tracer=active_tracer,
        )
        ev_block, _ = format_evidence_block(state.evidence, counter, max_tokens=4500)
        prompt = load_prompt("baseline")
        map_section = (
            f"<repo_data label='UNTRUSTED_REPO_MAP'>\n{pkg.repository_map}\n</repo_data>"
        )
        messages = [
            LLMMessage(role="system", content=prompt.text),
            LLMMessage(
                role="user",
                content=f"{map_section}\n\n{ev_block}\n\nTask type: {task_type}\nQuestion: {task}",
            ),
        ]
        try:
            remaining_tok = max(0, state.token_budget - state.total_tokens)
            max_out = min(4000, max(600, int(remaining_tok * 0.65)))
            resp = run_agent_llm_call(
                state,
                llm,
                prompt,
                messages,
                response_model=AnalystOutput,
                max_output_tokens=max_out,
                temperature=cfg.llm_temperature,
                counter=counter,
                tracer=active_tracer,
                agent_name="baseline",
            )
            draft: AnalystOutput = resp.parsed
            state.draft = draft
            ev_locs = {
                e.evidence_id: (e.file_path, e.start_line, e.end_line) for e in state.evidence
            }
            state.grounding_report = check_grounding(
                draft.answer, ev_locs, root, tracer=active_tracer
            )
            state.verified = state.grounding_report.valid
            state.final_answer = sanitize_final_output(draft.answer)
            state.stop_reason = StopReason.COMPLETED
        except LLMBudgetExceeded as exc:
            degrade_with_context(
                state,
                root,
                cfg,
                StopReason.BUDGET_EXCEEDED,
                f"Budget exceeded ({exc}); returning raw context.",
                app_context=app_ctx,
                base_pkg=pkg,
            )
        except LLMError as exc:
            state.error_detail = str(exc).splitlines()[0][:240]
            degrade_with_context(
                state,
                root,
                cfg,
                StopReason.LLM_UNAVAILABLE,
                f"LLM unavailable ({exc}); returning raw context.",
                app_context=app_ctx,
                base_pkg=pkg,
            )

    flush_run_metrics(active_tracer, state, (time.perf_counter() - t0) * 1000.0, cassette_path)
    return state
