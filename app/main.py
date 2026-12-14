"""CLI entrypoint for RepoIntel engine and multi-agent commands."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.cli_agents import (
    handle_api_key_command,
    handle_ask_or_review,
    handle_eval_command,
    handle_resume_command,
    handle_runs_command,
    handle_trace_command,
)
from app.config import Settings
from app.context import ContextAssembler
from app.graph import build_dependency_graph, generate_repo_map, trace_symbol
from app.logging_config import configure_logging
from app.retrieval import RetrievalEngine
from app.storage.pipeline import (
    index_repository_incremental,
    resolve_db_path,
    resolve_vector_backend,
)
from app.storage.sqlite_store import SQLiteStore


def _add_vector_backend_flag(
    cmd: argparse.ArgumentParser,
    *,
    suppress_default: bool = True,
) -> None:
    cmd.add_argument(
        "--vector-backend",
        dest="vector_backend",
        default=argparse.SUPPRESS if suppress_default else None,
        choices=["auto", "pinecone", "faiss"],
        help="Vector storage backend (auto: Pinecone if allow_cloud & key set, else FAISS).",
    )


def _add_allow_cloud_flag(
    cmd: argparse.ArgumentParser,
    *,
    suppress_default: bool = True,
) -> None:
    cmd.add_argument(
        "--allow-cloud",
        dest="allow_cloud",
        action="store_true",
        default=argparse.SUPPRESS if suppress_default else False,
        help="Opt in to cloud LLM (Gemini) and cloud vector DB (Pinecone) calls.",
    )


def _add_agent_flags(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument("--repo", type=Path, default=Path("."), help="Path to target repository.")
    cmd.add_argument("--query", required=True, help="Question or review prompt.")
    cmd.add_argument("--mode", default="multiagent", choices=["baseline", "multiagent"])
    cmd.add_argument(
        "--engine",
        default="langgraph",
        choices=["langgraph"],
        help="Multi-agent orchestration engine (default: langgraph).",
    )
    cmd.add_argument(
        "--provider",
        dest="llm_provider",
        default="ollama",
        choices=["gemini", "openrouter", "ollama", "cassette"],
        help="LLM provider backend (default: ollama; pass --allow-cloud for gemini/openrouter).",
    )
    cmd.add_argument("--budget", type=int, default=None, help="Override run token budget.")
    _add_allow_cloud_flag(cmd)
    cmd.add_argument("--cassette", type=Path, default=None, help="Cassette JSON path.")
    cmd.add_argument("--json", action="store_true", help="Print full RunState JSON.")
    _add_vector_backend_flag(cmd)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="repointel",
        description="Local-first repository intelligence engine and multi-agent layer.",
    )
    parser.add_argument(
        "--log-level",
        default="WARNING",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
    )
    parser.add_argument(
        "--provider",
        dest="embed_provider",
        default=None,
        choices=["fastembed", "hash"],
        help="Override embedding provider backend.",
    )
    _add_vector_backend_flag(parser, suppress_default=False)
    _add_allow_cloud_flag(parser, suppress_default=False)
    sub = parser.add_subparsers(dest="command", required=True)

    idx = sub.add_parser("index", help="Scan, parse, chunk, and index a repository.")
    idx.add_argument("--repo", type=Path, required=True)
    idx.add_argument("--full", action="store_true")
    idx.add_argument("--no-vectors", action="store_true")
    _add_vector_backend_flag(idx)
    _add_allow_cloud_flag(idx)

    insp = sub.add_parser("inspect", help="Inspect indexed repository statistics and repo map.")
    insp.add_argument("--repo", type=Path, default=Path("."))

    srch = sub.add_parser("search", help="Search the indexed repository.")
    srch.add_argument("--query", required=True)
    srch.add_argument("--repo", type=Path, default=Path("."))
    srch.add_argument("--mode", default="rrf", choices=["rrf", "keyword", "semantic", "structural"])
    srch.add_argument("--limit", type=int, default=10)
    _add_vector_backend_flag(srch)
    _add_allow_cloud_flag(srch)

    trc = sub.add_parser("trace", help="Trace symbol dependencies or inspect/replay agent runs.")
    trc.add_argument("action", nargs="?", choices=["list", "show", "replay"])
    trc.add_argument("run_id", nargs="?")
    trc.add_argument("--symbol", default=None, help="Symbol name for dependency trace.")
    trc.add_argument("--repo", type=Path, default=Path("."))
    trc.add_argument("--limit", type=int, default=20)

    ctx = sub.add_parser("context", help="Assemble a token-budgeted context package (no LLM).")
    ctx.add_argument("--query", required=True)
    ctx.add_argument("--repo", type=Path, default=Path("."))
    ctx.add_argument("--budget", type=int, default=None)
    ctx.add_argument("--json", action="store_true")
    _add_vector_backend_flag(ctx)
    _add_allow_cloud_flag(ctx)

    _add_agent_flags(sub.add_parser("ask", help="Answer a question about the repository."))
    _add_agent_flags(sub.add_parser("review", help="Review a feature area with evidence."))

    res = sub.add_parser("resume", help="Resume a checkpointed LangGraph run by run_id.")
    res.add_argument("--run-id", required=True, help="Run/thread ID to resume.")
    res.add_argument("--repo", type=Path, default=Path("."), help="Path to target repository.")
    res.add_argument(
        "--provider",
        dest="llm_provider",
        default="ollama",
        choices=["gemini", "openrouter", "ollama", "cassette"],
    )
    _add_allow_cloud_flag(res)
    res.add_argument("--cassette", type=Path, default=None, help="Cassette JSON path.")
    res.add_argument("--json", action="store_true", help="Print full RunState JSON.")
    _add_vector_backend_flag(res)

    runs_cmd = sub.add_parser("runs", help="Manage local LangGraph checkpoint runs.")
    runs_sub = runs_cmd.add_subparsers(dest="runs_action", required=True)
    prune_cmd = runs_sub.add_parser("prune", help="Delete checkpoints older than N days.")
    prune_cmd.add_argument("--older-than", type=float, required=True, help="Retention in days.")
    prune_cmd.add_argument("--repo", type=Path, default=Path("."), help="Path to target repo.")

    ak_cmd = sub.add_parser("api-key", help="Manage API keys for the HTTP service.")
    ak_sub = ak_cmd.add_subparsers(dest="api_key_action", required=True)
    ak_create = ak_sub.add_parser("create", help="Create a new API key (shown once).")
    ak_create.add_argument("--name", required=True)
    ak_create.add_argument("--scopes", default="read,write")
    ak_create.add_argument("--owner", default=None)
    ak_sub.add_parser("list", help="List API keys.")
    ak_revoke = ak_sub.add_parser("revoke", help="Revoke an API key by ID.")
    ak_revoke.add_argument("--id", required=True, dest="key_id")

    ev = sub.add_parser("eval", help="Run agent evaluation suite (baseline vs multiagent).")
    ev.add_argument(
        "--mode",
        default="both",
        choices=["baseline", "multiagent", "langgraph", "both", "all"],
    )
    ev.add_argument("--dataset", type=Path, default=Path("evals/core.yaml"))
    ev.add_argument(
        "--provider",
        dest="llm_provider",
        default=None,
        choices=["ollama", "gemini", "openrouter"],
    )
    _add_allow_cloud_flag(ev)
    ev.add_argument("--cassettes-dir", type=Path, default=Path("evals/cassettes"))
    ev.add_argument("--report-dir", type=Path, default=Path("evals/reports"))
    _add_vector_backend_flag(ev)

    return parser


def main(argv: list[str] | None = None) -> int:
    """Run RepoIntel CLI."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    configure_logging(args.log_level)

    overrides: dict[str, object] = {"log_level": args.log_level}
    if args.embed_provider is not None:
        overrides["embedding_provider"] = args.embed_provider
    if args.vector_backend is not None:
        overrides["vector_backend"] = args.vector_backend
    if getattr(args, "allow_cloud", False):
        overrides["allow_cloud"] = True
    settings = Settings(**overrides)  # type: ignore[arg-type]

    if args.command == "index":
        try:
            scan_res, rep, stats = index_repository_incremental(
                args.repo, settings, build_vectors=not args.no_vectors, force_full=args.full
            )
        except RuntimeError as exc:
            print(f"Error: {exc}")
            return 1
        out = {
            "indexed_files": len(scan_res.files),
            "skipped_files": len(scan_res.skipped),
            "report": rep.model_dump(),
            "stats": stats,
        }
        print(json.dumps(out, indent=2))
        return 0

    if args.command == "eval":
        return handle_eval_command(
            mode=args.mode,
            dataset=args.dataset,
            provider=args.llm_provider,
            allow_cloud=args.allow_cloud,
            cassettes_dir=args.cassettes_dir,
            report_dir=args.report_dir,
            settings=settings,
        )

    if args.command == "api-key":
        return handle_api_key_command(
            action=args.api_key_action,
            name=getattr(args, "name", None),
            scopes=getattr(args, "scopes", None),
            owner_id=getattr(args, "owner", None),
            key_id=getattr(args, "key_id", None),
            settings=settings,
        )

    repo_root = args.repo.resolve()
    if args.command in {"ask", "review", "resume", "search", "context"} and (
        resolve_vector_backend(settings) == "pinecone" and not settings.allow_cloud
    ):
        print(
            "Error: Pinecone vector backend requires --allow-cloud "
            "(or REPOINTEL_ALLOW_CLOUD=true); or use --vector-backend faiss."
        )
        return 1

    if args.command in {"ask", "review"}:
        return handle_ask_or_review(
            repo_root=repo_root,
            query=args.query,
            task_type=args.command,
            mode=args.mode,
            engine=args.engine,
            provider=args.llm_provider,
            budget=args.budget,
            allow_cloud=settings.allow_cloud,
            cassette=args.cassette,
            as_json=args.json,
            settings=settings,
        )

    if args.command == "resume":
        return handle_resume_command(
            repo_root=repo_root,
            run_id=args.run_id,
            provider=args.llm_provider,
            allow_cloud=settings.allow_cloud,
            cassette=args.cassette,
            as_json=args.json,
            settings=settings,
        )

    if args.command == "runs":
        return handle_runs_command(
            repo_root=repo_root,
            action=args.runs_action,
            older_than=args.older_than,
            settings=settings,
        )

    store = SQLiteStore(resolve_db_path(repo_root, settings))
    if args.command == "inspect":
        graph = build_dependency_graph(store, persist_resolutions=False)
        repo_map = generate_repo_map(
            store,
            graph,
            token_budget=settings.repo_map_token_budget,
            include_tests=settings.include_tests_in_rank,
        )
        out = {
            "stats": store.get_stats(),
            "graph_nodes": graph.number_of_nodes(),
            "graph_edges": graph.number_of_edges(),
            "repo_map": repo_map,
        }
        print(json.dumps(out, indent=2))
        return 0

    if args.command == "search":
        eng = RetrievalEngine.from_repo(repo_root, settings)
        lookup = {
            "keyword": eng.search_keyword,
            "semantic": eng.search_semantic,
            "structural": eng.search_structural,
            "rrf": eng.search,
        }
        hits = lookup[args.mode](args.query, limit=args.limit)
        if not hits:
            print("No matching results.")
            return 0
        for i, h in enumerate(hits, start=1):
            loc = f"{h.file_path}:{h.start_line}-{h.end_line}"
            label = h.qualified_name or h.file_path
            print(f"{i}. [{h.source}] {label} ({loc}) score={h.score:.4f}")
            if h.signature:
                print(f"   sig: {h.signature}")
            if h.reasons:
                print(f"   why: {'; '.join(h.reasons)}")
        return 0

    if args.command == "trace":
        if args.symbol and not args.action:
            graph = build_dependency_graph(store, persist_resolutions=False)
            print(json.dumps(trace_symbol(graph, store, args.symbol), indent=2))
            return 0
        return handle_trace_command(
            repo_root=repo_root,
            action=args.action,
            run_id=args.run_id,
            limit=args.limit,
            settings=settings,
        )

    if args.command == "context":
        pkg = ContextAssembler(settings).assemble(repo_root, args.query, total_budget=args.budget)
        print(pkg.model_dump_json(indent=2) if args.json else pkg.render_text())
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
