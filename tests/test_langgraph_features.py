"""Phase C production-feature tests for LangGraph orchestration."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from app.agents.graph import export_graph_mermaid, prune_checkpoints, resume_graph, run_graph
from app.agents.graph.checkpoint import open_checkpoint_saver, resolve_checkpoint_db
from app.agents.graph.tracing import enforce_no_cloud_tracing
from app.agents.models import (
    AnalystClaim,
    AnalystOutput,
    PlannerOutput,
    PlanStep,
    RetrieverAction,
    RouterOutput,
    StopReason,
    VerifierOutput,
)
from app.config import Settings
from app.llm import LLMInvalidOutput, LLMUnavailable
from app.llm.fake import FakeLLM
from app.observability import format_span_tree, load_run_spans
from app.storage.pipeline import index_repository_incremental, resolve_db_path
from app.storage.sqlite_store import SQLiteStore


def _prepare_repo(tmp_path: Path) -> tuple[Path, Settings]:
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "booking.py").write_text(
        'def create_booking(user_id: str) -> str:\n'
        '    """Create a booking."""\n'
        "    return user_id\n",
        encoding="utf-8",
    )
    settings = Settings(embedding_provider="hash", vector_backend="faiss")
    index_repository_incremental(repo, settings, build_vectors=True, force_full=True)
    return repo, settings


def _happy_responses() -> list[object]:
    return [
        RouterOutput(task_type="ask", token_budget=16000, reason="ask"),
        PlannerOutput(
            sub_questions=["How does create_booking work?"],
            steps=[
                PlanStep(
                    objective="Find create_booking",
                    tool_hint="get_symbol",
                    query_or_symbol="create_booking",
                    sub_question="How does create_booking work?",
                )
            ],
        ),
        RetrieverAction(action="finish", reason="done"),
        AnalystOutput(
            answer="create_booking returns user_id [E1].",
            claims=[AnalystClaim(statement="Returns user_id.", evidence_ids=["E1"])],
            answered_sub_questions=["How does create_booking work?"],
        ),
        VerifierOutput(passed=True, verification_status="VERIFIED"),
    ]


def test_retry_policy_retries_transient_but_not_invalid_output(tmp_path: Path) -> None:
    repo, settings = _prepare_repo(tmp_path)

    # 1. Transient LLMUnavailable at router is retried and succeeds on attempt 2
    llm_transient = FakeLLM([LLMUnavailable("temporary 503"), *_happy_responses()])
    state_ok = run_graph(repo, "How does create_booking work?", llm_transient, settings)
    assert state_ok.stop_reason == StopReason.COMPLETED
    assert state_ok.verified is True

    # 2. LLMInvalidOutput is NOT retried by RetryPolicy (only 1 call made)
    llm_invalid = FakeLLM([LLMInvalidOutput("bad json")])
    state_bad = run_graph(repo, "How does create_booking work?", llm_invalid, settings)
    assert state_bad.stop_reason == StopReason.LLM_UNAVAILABLE
    assert len(llm_invalid.calls) == 1


def test_checkpoint_resume_skips_completed_planner_and_prune(tmp_path: Path) -> None:
    repo, settings = _prepare_repo(tmp_path)

    # Verify pickle_fallback is explicitly False on SqliteSaver
    saver, conn = open_checkpoint_saver(repo, settings)
    try:
        assert isinstance(saver.serde, JsonPlusSerializer)
        assert saver.serde.pickle_fallback is False
    finally:
        conn.close()

    # Simulate crash in retriever (3x LLMUnavailable exhausts RetryPolicy)
    crash_llm = FakeLLM(
        [
            RouterOutput(task_type="ask", token_budget=16000, reason="ask"),
            PlannerOutput(
                sub_questions=["How does create_booking work?"],
                steps=[
                    PlanStep(
                        objective="Find create_booking",
                        tool_hint="get_symbol",
                        query_or_symbol="create_booking",
                        sub_question="How does create_booking work?",
                    )
                ],
            ),
            LLMUnavailable("network drop 1"),
            LLMUnavailable("network drop 2"),
            LLMUnavailable("network drop 3"),
        ]
    )
    crashed = run_graph(repo, "How does create_booking work?", crash_llm, settings)
    assert crashed.stop_reason == StopReason.LLM_UNAVAILABLE
    assert len(crash_llm.calls) == 5  # router + planner + 3 retriever attempts

    # Resume with only retriever -> analyst -> verifier queued (planner must NOT re-run)
    resume_llm = FakeLLM(
        [
            RetrieverAction(action="finish", reason="done"),
            AnalystOutput(
                answer="create_booking returns user_id [E1].",
                claims=[AnalystClaim(statement="Returns user_id.", evidence_ids=["E1"])],
                answered_sub_questions=["How does create_booking work?"],
            ),
            VerifierOutput(passed=True, verification_status="VERIFIED"),
        ]
    )
    resumed = resume_graph(repo, crashed.run_id, resume_llm, settings)
    assert resumed.stop_reason == StopReason.COMPLETED
    assert resumed.verified is True
    assert len(resume_llm.calls) == 3

    # Force old timestamp and verify prune_checkpoints deletes it
    db_path = resolve_checkpoint_db(repo, settings)
    with sqlite3.connect(str(db_path)) as c:
        c.execute(
            "UPDATE checkpoint_runs SET updated_at = 1.0 WHERE thread_id = ?",
            (crashed.run_id,),
        )
        c.commit()
    pruned = prune_checkpoints(repo, settings, older_than_days=1.0)
    assert pruned == 1


def test_cloud_tracing_guard_blocks_unless_allow_cloud(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGCHAIN_API_KEY", "ls-test-key")
    with pytest.raises(RuntimeError, match="cloud tracing is blocked"):
        enforce_no_cloud_tracing(allow_cloud=False)
    # Allowed with explicit flag
    enforce_no_cloud_tracing(allow_cloud=True)


def test_streaming_and_trace_schema_parity(tmp_path: Path) -> None:
    repo, settings = _prepare_repo(tmp_path)
    events: list[str] = []

    s_lg = run_graph(
        repo,
        "How does create_booking work?",
        FakeLLM(_happy_responses()),
        settings,
        stream_callback=lambda node, _upd: events.append(node),
    )
    assert "router" in events
    assert "planner" in events
    assert "analyst" in events
    assert "verifier" in events
    assert "finalize" in events

    store = SQLiteStore(resolve_db_path(repo, settings))
    lg_spans = {sp.name for sp in load_run_spans(store, s_lg.run_id)}
    for required in (
        "agent:router",
        "agent:planner",
        "agent:retriever",
        "agent:analyst",
        "agent:verifier",
    ):
        assert required in lg_spans

    # trace show formatter works on LangGraph spans
    assert "agent:router" in format_span_tree(load_run_spans(store, s_lg.run_id))


def test_exported_graph_mermaid_is_up_to_date() -> None:
    mmd_path = Path("docs/graph.mmd")
    assert mmd_path.is_file(), "docs/graph.mmd must exist"
    assert mmd_path.read_text(encoding="utf-8") == export_graph_mermaid()
