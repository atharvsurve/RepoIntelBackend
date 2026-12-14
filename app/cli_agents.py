"""CLI handlers for ``ask``, ``review``, ``eval``, and ``trace`` commands.

Keeps ``app/main.py`` compact by isolating multi-agent runner setup, cloud/local
LLM selection, cassette replay, and eval gate exit codes here.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any, Literal

from app.agents import RunState, run_baseline
from app.agents.graph import format_stream_progress, prune_checkpoints, resume_graph, run_graph
from app.config import Settings
from app.evals import format_eval_markdown, run_eval_suite
from app.llm import (
    GeminiClient,
    LLMClient,
    LLMUnavailable,
    OllamaClient,
    OpenRouterClient,
    RecordReplayClient,
)
from app.observability import format_span_tree, list_runs, load_run_spans
from app.storage.pipeline import resolve_db_path
from app.storage.sqlite_store import SQLiteStore


def build_llm_client(
    provider: str,
    settings: Settings,
    *,
    allow_cloud: bool = False,
    cassette: Path | None = None,
    replay_only: bool = False,
) -> LLMClient:
    """Instantiate the requested LLMClient (Ollama, Gemini, or Replay Cassette)."""
    if provider == "cassette":
        if cassette is None:
            raise LLMUnavailable("--cassette path is required when --provider cassette is used")
        return RecordReplayClient(cassette, inner=None, replay_only=True)

    inner: LLMClient
    effective_cloud = allow_cloud or settings.allow_cloud
    if provider == "gemini":
        inner = GeminiClient(settings, allow_cloud=effective_cloud)
    elif provider == "openrouter":
        inner = OpenRouterClient(settings, allow_cloud=effective_cloud)
    elif provider == "ollama":
        inner = OllamaClient(settings)
    else:
        raise LLMUnavailable(f"Unsupported LLM provider '{provider}'")

    if cassette is not None:
        return RecordReplayClient(cassette, inner=inner, replay_only=replay_only)
    return inner


def handle_ask_or_review(
    *,
    repo_root: Path,
    query: str,
    task_type: Literal["ask", "review"],
    mode: Literal["baseline", "multiagent"],
    engine: Literal["langgraph"] = "langgraph",
    provider: str,
    budget: int | None,
    allow_cloud: bool,
    cassette: Path | None,
    as_json: bool,
    settings: Settings,
) -> int:
    """Execute ``ask`` or ``review`` in baseline or multiagent mode and print output."""
    cfg = settings
    if budget is not None:
        cfg = cfg.model_copy(update={"max_run_tokens": budget})

    t_start = time.perf_counter()
    try:
        llm = build_llm_client(
            provider,
            cfg,
            allow_cloud=allow_cloud,
            cassette=cassette,
        )
        cassette_str = str(cassette) if cassette else None
        if mode == "baseline":
            state: RunState = run_baseline(
                repo_root, query, llm, cfg, task_type=task_type, cassette_path=cassette_str
            )
        else:
            cb = (
                None
                if as_json
                else lambda n, u: print(
                    f"[progress] {format_stream_progress(n, u, 8)}",
                    file=sys.stderr,
                )
            )
            state = run_graph(
                repo_root,
                query,
                llm,
                cfg,
                task_type=task_type,
                cassette_path=cassette_str,
                stream_callback=cb,
            )
    except (LLMUnavailable, RuntimeError) as exc:
        print(f"Error: {exc}")
        return 1

    elapsed_ms = (time.perf_counter() - t_start) * 1000.0
    if as_json:
        print(state.model_dump_json(indent=2))
    else:
        print(state.final_answer)
        if state.degraded_context:
            print("\n--- FALLBACK CONTEXT PACKAGE ---\n")
            print(state.degraded_context)
        per_agent = ", ".join(f"{k}={v}" for k, v in state.agent_tokens.items()) or "none"
        err_note = f" error={state.error_detail!r}" if state.error_detail else ""
        print(
            f"\n[run_id={state.run_id} mode={state.mode} stop_reason={state.stop_reason} "
            f"verified={state.verified} tokens={state.total_tokens} ({per_agent}) "
            f"cost=${state.cost_usd:.5f} time={elapsed_ms:.1f}ms{err_note}]"
        )
    return 0


def handle_eval_command(
    *,
    mode: Literal["baseline", "multiagent", "langgraph", "both", "all"],
    dataset: Path,
    provider: str | None,
    allow_cloud: bool,
    cassettes_dir: Path,
    report_dir: Path,
    settings: Settings,
) -> int:
    """Run offline or live eval suite, print Markdown report, and gate exit code."""
    llm_by_mode: dict[str, LLMClient] | None = None
    if provider is not None:
        try:
            client = build_llm_client(provider, settings, allow_cloud=allow_cloud)
        except LLMUnavailable as exc:
            print(f"Error: {exc}")
            return 1
        llm_by_mode = {"baseline": client, "multiagent": client, "langgraph": client}

    report = run_eval_suite(
        dataset,
        mode=mode,
        settings=settings,
        llm_by_mode=llm_by_mode,
        cassettes_dir=cassettes_dir,
        report_dir=report_dir,
    )
    print(format_eval_markdown(report))
    return 0 if report.gates_passed else 1


def handle_trace_command(
    *,
    repo_root: Path,
    action: str | None,
    run_id: str | None,
    limit: int,
    settings: Settings,
) -> int:
    """Handle ``trace list``, ``trace show <run_id>``, and ``trace replay <run_id>``."""
    store = SQLiteStore(resolve_db_path(repo_root, settings))

    if action == "list":
        runs = list_runs(store, limit=limit)
        if not runs:
            print("No recorded runs found.")
            return 0
        for r in runs:
            print(
                f"{r.run_id} | {r.mode:<10} | {r.stop_reason:<21} | "
                f"tokens={r.total_tokens:<6} | cost=${r.cost_usd:.4f} | "
                f"{r.total_latency_ms:.1f}ms | {r.task[:50]}"
            )
        return 0

    if action == "show":
        if not run_id:
            print("Error: run_id is required for `trace show <run_id>`")
            return 1
        spans = load_run_spans(store, run_id)
        print(format_span_tree(spans))
        return 0

    if action == "replay":
        if not run_id:
            print("Error: run_id is required for `trace replay <run_id>`")
            return 1
        runs = [r for r in list_runs(store, limit=200) if r.run_id == run_id]
        if not runs:
            print(f"Error: run '{run_id}' not found in SQLite run_summaries.")
            return 1
        target = runs[0]
        if not target.cassette_path or not Path(target.cassette_path).is_file():
            print(f"Error: no cassette recorded for run '{run_id}'.")
            return 1
        client = RecordReplayClient(target.cassette_path, inner=None, replay_only=True)
        task_type: Literal["ask", "review"] = (
            "review" if target.task.lower().startswith("review") else "ask"
        )
        if target.mode == "baseline":
            replayed = run_baseline(
                repo_root,
                target.task,
                client,
                settings,
                task_type=task_type,
                cassette_path=target.cassette_path,
            )
        else:
            replayed = run_graph(
                repo_root,
                target.task,
                client,
                settings,
                task_type=task_type,
                cassette_path=target.cassette_path,
                use_checkpointing=False,
            )
        print(
            json.dumps(
                {
                    "original_run_id": run_id,
                    "replayed_run_id": replayed.run_id,
                    "stop_reason": replayed.stop_reason,
                    "final_answer": replayed.final_answer,
                },
                indent=2,
            )
        )
        return 0

    print("Error: specify `list`, `show <run_id>`, `replay <run_id>`, or `--symbol <name>`.")
    return 1


def _print_run_output(state: RunState, elapsed_ms: float, as_json: bool) -> None:
    if as_json:
        print(state.model_dump_json(indent=2))
        return
    print(state.final_answer)
    if state.degraded_context:
        print("\n--- FALLBACK CONTEXT PACKAGE ---\n")
        print(state.degraded_context)
    per_agent = ", ".join(f"{k}={v}" for k, v in state.agent_tokens.items()) or "none"
    err_note = f" error={state.error_detail!r}" if state.error_detail else ""
    print(
        f"\n[run_id={state.run_id} mode={state.mode} stop_reason={state.stop_reason} "
        f"verified={state.verified} tokens={state.total_tokens} ({per_agent}) "
        f"cost=${state.cost_usd:.5f} time={elapsed_ms:.1f}ms{err_note}]"
    )


def handle_resume_command(
    *,
    repo_root: Path,
    run_id: str,
    provider: str,
    allow_cloud: bool,
    cassette: Path | None,
    as_json: bool,
    settings: Settings,
) -> int:
    """Resume a checkpointed LangGraph run by ``run_id``."""
    t_start = time.perf_counter()
    try:
        llm = build_llm_client(provider, settings, allow_cloud=allow_cloud, cassette=cassette)
        cassette_str = str(cassette) if cassette else None
        cb: Any = (
            None
            if as_json
            else lambda n, u: print(
                f"[progress] {format_stream_progress(n, u, 8)}",
                file=sys.stderr,
            )
        )
        state = resume_graph(
            repo_root,
            run_id,
            llm,
            settings,
            cassette_path=cassette_str,
            stream_callback=cb,
        )
    except (LLMUnavailable, RuntimeError) as exc:
        print(f"Error: {exc}")
        return 1
    _print_run_output(state, (time.perf_counter() - t_start) * 1000.0, as_json)
    return 0


def handle_runs_command(
    *,
    repo_root: Path,
    action: str,
    older_than: float,
    settings: Settings,
) -> int:
    """Handle ``runs prune --older-than <days>``."""
    if action == "prune":
        pruned = prune_checkpoints(repo_root, settings, older_than_days=older_than)
        print(f"Pruned {pruned} checkpoint thread(s) older than {older_than} day(s).")
        return 0
    print(f"Error: unsupported runs action '{action}'.")
    return 1


def handle_api_key_command(
    *,
    action: str,
    name: str | None,
    scopes: str | None,
    owner_id: str | None,
    key_id: str | None,
    settings: Settings,
) -> int:
    """Handle ``api-key create|list|revoke`` against the app SQLite database."""
    from app.infra.api_keys import ApiKeyRepository
    from app.infra.db import AppDatabase, resolve_app_db_path

    repo = ApiKeyRepository(AppDatabase(resolve_app_db_path(settings)))
    if action == "create":
        if not name:
            print("Error: --name is required for `api-key create`.")
            return 1
        scope_list = [s.strip() for s in (scopes or "read,write").split(",") if s.strip()]
        rec, raw = repo.create_key(name=name, scopes=scope_list, owner_id=owner_id)
        print(
            json.dumps(
                {
                    "id": rec.id,
                    "name": rec.name,
                    "owner_id": rec.owner_id,
                    "scopes": list(rec.scopes),
                    "key_prefix": rec.key_prefix,
                    "api_key": raw,
                },
                indent=2,
            )
        )
        return 0
    if action == "list":
        rows = [
            {
                "id": k.id,
                "name": k.name,
                "owner_id": k.owner_id,
                "scopes": list(k.scopes),
                "key_prefix": k.key_prefix,
                "revoked_at": k.revoked_at,
                "created_at": k.created_at,
            }
            for k in repo.list_keys()
        ]
        print(json.dumps(rows, indent=2))
        return 0
    if action == "revoke":
        if not key_id:
            print("Error: --id is required for `api-key revoke`.")
            return 1
        ok = repo.revoke_key(key_id)
        print(f"Revoked {key_id}: {ok}")
        return 0 if ok else 1
    print(f"Error: unsupported api-key action '{action}'.")
    return 1
