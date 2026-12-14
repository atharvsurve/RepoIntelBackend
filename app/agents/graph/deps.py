"""Dependency injection container for LangGraph node functions.

Builds ``LLMClient``, ``ToolRunner``, ``RunTracer``, ``AppContext``, and the five
stateless agent instances once per run so nodes remain thin, testable functions.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from app.agents.analyst import AnalystAgent
from app.agents.baseline import make_run_tracer
from app.agents.planner import PlannerAgent
from app.agents.retriever import RetrieverAgent
from app.agents.router import RouterAgent
from app.agents.verifier import VerifierAgent
from app.config import Settings
from app.context.tokens import TokenCounter
from app.llm import LLMClient
from app.models.context import ContextPackage
from app.observability import RunTracer
from app.runtime import AppContext
from app.tools import RepoTools, ToolRunner


@dataclass
class Deps:
    """Shared per-run dependencies injected into LangGraph nodes via closure."""

    repo_root: Path
    settings: Settings
    llm: LLMClient
    tool_runner: ToolRunner
    tracer: RunTracer
    counter: TokenCounter
    app_context: AppContext
    router: RouterAgent
    planner: PlannerAgent
    retriever: RetrieverAgent
    analyst: AnalystAgent
    verifier: VerifierAgent
    start_time_s: float = field(default_factory=time.perf_counter)
    cassette_path: str | None = None
    base_pkg: ContextPackage | None = None


def build_deps(
    repo_root: Path | str,
    llm: LLMClient,
    settings: Settings,
    *,
    run_id: str,
    tracer: RunTracer | None = None,
    cassette_path: str | None = None,
    app_context: AppContext | None = None,
    start_time_s: float | None = None,
) -> Deps:
    """Construct all shared run dependencies once for a graph invocation."""
    root = Path(repo_root).resolve()
    t0 = start_time_s if start_time_s is not None else time.perf_counter()
    active_tracer = tracer or make_run_tracer(root, settings, run_id)
    counter = TokenCounter(settings.tiktoken_encoding)
    app_ctx = app_context or AppContext(settings)
    tools = RepoTools(root, settings, app_context=app_ctx)
    tool_runner = ToolRunner(tools, settings, tracer=active_tracer, start_time_s=t0)

    return Deps(
        repo_root=root,
        settings=settings,
        llm=llm,
        tool_runner=tool_runner,
        tracer=active_tracer,
        counter=counter,
        app_context=app_ctx,
        router=RouterAgent(
            llm, counter=counter, tracer=active_tracer, temperature=settings.llm_temperature
        ),
        planner=PlannerAgent(
            llm, counter=counter, tracer=active_tracer, temperature=settings.llm_temperature
        ),
        retriever=RetrieverAgent(
            llm,
            tool_runner,
            counter=counter,
            tracer=active_tracer,
            temperature=settings.llm_temperature,
            max_loop_steps=settings.retriever_max_loop_steps,
            soft_limit_ratio=settings.budget_soft_limit_ratio,
            analyst_reserve_ratio=settings.agent_token_shares.get("analyst", 0.35),
        ),
        analyst=AnalystAgent(
            llm,
            counter=counter,
            tracer=active_tracer,
            temperature=settings.llm_temperature,
            evidence_token_cap=settings.per_call_context_budget,
        ),
        verifier=VerifierAgent(
            llm,
            counter=counter,
            tracer=active_tracer,
            temperature=settings.llm_temperature,
            evidence_token_cap=settings.per_call_context_budget,
        ),
        start_time_s=t0,
        cassette_path=cassette_path,
    )
