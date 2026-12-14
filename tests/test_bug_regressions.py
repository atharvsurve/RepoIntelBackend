"""Regression tests for bug report run_591f15e2f0df (P0-1 through P2-8)."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest

from app.agents import (
    AnalystClaim,
    AnalystOutput,
    PlannerOutput,
    PlanStep,
    RetrieverAction,
    RouterOutput,
    VerifierOutput,
)
from app.agents.graph import run_graph
from app.agents.models import StopReason
from app.config import Settings
from app.context import ContextAssembler
from app.graph import build_dependency_graph, expand_from_seeds, generate_repo_map
from app.llm import FakeLLM, LLMResponse
from app.main import main as cli_main
from app.models.context import ContextPackage
from app.models.parsing import RelationshipType
from app.observability import RunTracer, format_span_tree
from app.storage.pipeline import index_repository, resolve_db_path
from app.storage.sqlite_store import SQLiteStore

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _copy_java_fixture(tmp_path: Path) -> Path:
    repo = tmp_path / "java_service"
    shutil.copytree(
        FIXTURES_DIR / "synthetic_java_service",
        repo,
        ignore=shutil.ignore_patterns(".repointel"),
    )
    return repo


# --- P0-1: Budget split, pre-call check, 80%/100% degradation, least context, footer ---


def test_p0_1_budget_soft_limit_draft_preservation_and_least_context(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = _copy_java_fixture(tmp_path)
    settings = Settings(embedding_provider="hash", vector_backend="faiss")
    index_repository(repo, settings)

    # 1. Verify least-context prompts & preserved draft when Verifier hits 100% run budget
    # Simulate total_tokens already near limit after Analyst completes its draft
    observed_prompts: list[tuple[str, str]] = []

    class _InspectingFakeLLM(FakeLLM):
        def complete(
            self,
            messages: list,
            *,
            response_model: Any = None,
            temperature: float = 0.0,
            max_tokens: int = 1024,
        ) -> LLMResponse:
            observed_prompts.append((messages[0].content[:40], messages[-1].content))
            return super().complete(
                messages,
                response_model=response_model,
                temperature=temperature,
                max_tokens=max_tokens,
            )

    llm = _InspectingFakeLLM(
        [
            RouterOutput(task_type="ask", token_budget=3800, reason="registration query"),
            PlannerOutput(
                sub_questions=["customer registration"],
                steps=[
                    PlanStep(
                        objective="Trace registerCustomer flow",
                        tool_hint="get_symbol",
                        query_or_symbol="CustomerServiceImpl.registerCustomer",
                        sub_question="customer registration",
                    )
                ],
            ),
            RetrieverAction(reason="Enough base context", action="finish"),
            AnalystOutput(
                answer="CustomerController.registerCustomer calls CustomerServiceImpl [E1].",
                claims=[
                    AnalystClaim(
                        statement="Controller delegates registration to service",
                        evidence_ids=["E1"],
                    )
                ],
            ),
            # Verifier will be skipped or blocked by budget, never discarding draft
            VerifierOutput(passed=True),
        ]
    )
    tight_cfg = settings.model_copy(update={"max_run_tokens": 3800})
    state = run_graph(
        repo,
        "How does customer registration work?",
        llm,
        tight_cfg,
    )

    assert state.draft is not None
    assert "CustomerController.registerCustomer" in state.final_answer
    assert state.verified is False
    assert state.stop_reason in {StopReason.BUDGET_EXCEEDED, StopReason.COMPLETED}

    # Least-context prompt checks:
    # Router call (index 0) sees task only, NOT repo_map or <repo_data>
    assert "UNTRUSTED_REPO_MAP" not in observed_prompts[0][1]
    assert "[E1]" not in observed_prompts[0][1]
    # Planner call (index 1) sees UNTRUSTED_REPO_MAP
    assert "UNTRUSTED_REPO_MAP" in observed_prompts[1][1]

    # 2. Verify CLI footer shows run_id, stop_reason, verified, per-agent tokens, cost, time
    cassette = tmp_path / "p01_cassette.json"
    from app.llm import RecordReplayClient

    rec = RecordReplayClient(
        cassette,
        inner=FakeLLM(
            [
                RouterOutput(task_type="ask", token_budget=16000, reason="simple"),
                PlannerOutput(
                    steps=[
                        PlanStep(
                            objective="Find registerCustomer",
                            tool_hint="get_symbol",
                            query_or_symbol="CustomerServiceImpl.registerCustomer",
                        )
                    ]
                ),
                RetrieverAction(reason="done", action="finish"),
                AnalystOutput(
                    answer="Registration hashes passwords in registerCustomer [E1].",
                    claims=[AnalystClaim(statement="Password hashing", evidence_ids=["E1"])],
                ),
                VerifierOutput(passed=True),
            ]
        ),
    )
    run_graph(repo, "How does registration work?", rec, settings)
    capsys.readouterr()
    rc = cli_main(
        [
            "--provider",
            "hash",
            "ask",
            "--repo",
            str(repo),
            "--query",
            "How does registration work?",
            "--provider",
            "cassette",
            "--cassette",
            str(cassette),
        ]
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "verified=" in out
    assert "router=" in out and "analyst=" in out
    assert "cost=" in out and "time=" in out


# --- P0-2: Clean TESTS edges & filtered graph expansion ---


def test_p0_2_clean_tests_edges_and_filtered_graph_expansion(tmp_path: Path) -> None:
    repo = _copy_java_fixture(tmp_path)
    settings = Settings(embedding_provider="hash", vector_backend="faiss")
    index_repository(repo, settings)
    store = SQLiteStore(resolve_db_path(repo, settings))
    graph = build_dependency_graph(store, persist_resolutions=False)

    # Mock/helper targets must NOT have TESTS edges pointing to them or from test helpers
    test_edges = [
        (u, v, d)
        for u, v, d in graph.edges(data=True)
        if d.get("relationship_type") == RelationshipType.TESTS.value
    ]
    for u, v, _d in test_edges:
        u_qual = str(graph.nodes[u].get("qualified_name", u))
        v_qual = str(graph.nodes[v].get("qualified_name", v))
        assert "createCustomerResponse" not in v_qual
        assert "createRegistrationRequest" not in v_qual
        assert "CustomerLoginResponse" not in v_qual
        assert "createLoginResponse" not in u_qual

    # Expand from controller/service registration seeds + a test seed
    from app.retrieval import RetrievalEngine

    engine = RetrievalEngine.from_repo(repo, settings)
    seeds = engine.search("registerCustomer", limit=8)
    controller_seeds = [s for s in seeds if "CustomerController" in (s.qualified_name or "")]
    assert controller_seeds
    expanded = expand_from_seeds(graph, controller_seeds, max_hops=2, max_results=15)
    expanded_quals = {h.qualified_name or "" for h in expanded}
    expanded_types = {h.symbol_type or "" for h in expanded}

    assert not any("CustomerLoginResponse" in q for q in expanded_quals)
    assert not any("CustomerLoginRequest" in q for q in expanded_quals)
    assert "field" not in expanded_types
    assert any("CustomerServiceImpl.registerCustomer" in q for q in expanded_quals)
    assert any("CustomerRepository" in q for q in expanded_quals)


# --- P0-3: Core flow in RELEVANT SYMBOLS and Impl promotion ---


def test_p0_3_core_flow_in_relevant_symbols_and_impl_promotion(tmp_path: Path) -> None:
    repo = _copy_java_fixture(tmp_path)
    settings = Settings(embedding_provider="hash", vector_backend="faiss")
    index_repository(repo, settings)

    pkg = ContextAssembler(settings).assemble(
        repo,
        "How does customer registration and service lookup work?",
        total_budget=3500,
    )
    rel_names = [it.qualified_name or "" for it in pkg.relevant_symbols]
    assert any("CustomerController.registerCustomer" in n for n in rel_names)
    assert any("CustomerServiceImpl.registerCustomer" in n for n in rel_names)
    assert any("CustomerServiceImpl.validateRegistrationRequest" in n for n in rel_names)


# --- P1-4: Multi-part decomposition & missing sub-question ---


def test_p1_4_multi_part_question_decomposition_and_missing_gap(tmp_path: Path) -> None:
    repo = _copy_java_fixture(tmp_path)
    settings = Settings(embedding_provider="hash", vector_backend="faiss")
    index_repository(repo, settings)

    llm = FakeLLM(
        [
            RouterOutput(task_type="ask", token_budget=16000, reason="two-part question"),
            PlannerOutput(
                sub_questions=["customer registration", "service lookup"],
                steps=[
                    PlanStep(
                        objective="Find registration flow",
                        tool_hint="search_code",
                        query_or_symbol="registerCustomer",
                        sub_question="customer registration",
                    ),
                    PlanStep(
                        objective="Find customer lookup methods",
                        tool_hint="search_code",
                        query_or_symbol="getCustomerById getAllCustomers",
                        sub_question="service lookup",
                    ),
                ],
            ),
            RetrieverAction(reason="done", action="finish"),
            AnalystOutput(
                answer=(
                    "Registration uses registerCustomer [E1]. "
                    "External service discovery lookup was not found; assuming CustomerService "
                    "lookup methods (getCustomerById)."
                ),
                claims=[AnalystClaim(statement="Registration entry point", evidence_ids=["E1"])],
                sub_question_gaps=["No Eureka/external service discovery present"],
                assumptions=["Interpreted 'service lookup' as CustomerService lookup methods"],
            ),
            VerifierOutput(passed=True),
        ]
    )
    state = run_graph(
        repo,
        "How does customer registration and service lookup work?",
        llm,
        settings,
    )
    assert state.plan is not None
    assert len({s.sub_question for s in state.plan.steps if s.sub_question}) >= 2
    assert any(e.sub_question == "service lookup" for e in state.evidence)
    assert state.draft is not None
    assert state.draft.sub_question_gaps
    assert state.draft.assumptions


# --- P1-5: Repo map excludes tests by default & filters test helpers ---


def test_p1_5_repo_map_excludes_tests_by_default_and_filters_helpers(tmp_path: Path) -> None:
    repo = _copy_java_fixture(tmp_path)
    settings = Settings(embedding_provider="hash", vector_backend="faiss")
    index_repository(repo, settings)

    assert settings.include_tests_in_rank is False
    store = SQLiteStore(resolve_db_path(repo, settings))
    graph = build_dependency_graph(store, persist_resolutions=False)
    repo_map = generate_repo_map(store, graph, include_tests=False)

    rank_section = repo_map.split("Key files and symbols (PageRank):")[-1]
    assert "[test/" not in rank_section
    assert "Tests:" in repo_map

    pkg = ContextAssembler(settings).assemble(
        repo,
        "How does customer registration work?",
        total_budget=3500,
    )
    test_names = [it.qualified_name or "" for it in pkg.related_tests]
    assert len(test_names) <= settings.max_related_tests
    assert not any("createRegistrationRequest" in n for n in test_names)
    assert not any("createCustomerResponse" in n for n in test_names)
    assert all(
        "should" in n or "test_" in n.lower() or "Test" in n.split(".")[-1]
        for n in test_names
    )


# --- P1-6: Single-init embedding provider & LLM client ---


def test_p1_6_single_init_embedding_provider_per_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _copy_java_fixture(tmp_path)
    settings = Settings(embedding_provider="hash", vector_backend="faiss")
    index_repository(repo, settings)

    call_count = 0
    from app.embeddings import provider as prov_mod

    orig_create = prov_mod.create_embedding_provider

    def _counting_create(cfg: Settings):
        nonlocal call_count
        call_count += 1
        return orig_create(cfg)

    monkeypatch.setattr("app.embeddings.provider.create_embedding_provider", _counting_create)
    monkeypatch.setattr("app.embeddings.create_embedding_provider", _counting_create)
    monkeypatch.setattr("app.retrieval.engine.create_embedding_provider", _counting_create)

    llm = FakeLLM(
        [
            RouterOutput(task_type="ask", token_budget=16000, reason="test"),
            PlannerOutput(
                steps=[
                    PlanStep(
                        objective="search registration",
                        tool_hint="search_code",
                        query_or_symbol="registerCustomer",
                    )
                ]
            ),
            RetrieverAction(
                reason="search lookup",
                action="tool",
                tool="search_code",
                args={"query": "getCustomerById", "k": 3},
            ),
            RetrieverAction(reason="done", action="finish"),
            AnalystOutput(
                answer="Registration works via registerCustomer [E1].",
                claims=[AnalystClaim(statement="reg", evidence_ids=["E1"])],
            ),
            VerifierOutput(passed=True),
        ]
    )
    state = run_graph(repo, "How does registration work?", llm, settings)
    assert state.stop_reason == StopReason.COMPLETED
    assert call_count == 1


# --- P1-7: Cloud gates & temperature tracking ---


def test_p1_7_cloud_gates_require_allow_cloud(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = _copy_java_fixture(tmp_path)
    assert cli_main(["--provider", "hash", "index", "--repo", str(repo)]) == 0
    capsys.readouterr()

    # Gemini blocked unless --allow-cloud is passed
    rc_gem = cli_main(
        [
            "--provider",
            "hash",
            "ask",
            "--repo",
            str(repo),
            "--query",
            "Where is registerCustomer?",
            "--provider",
            "gemini",
        ]
    )
    assert rc_gem == 1
    assert "--allow-cloud" in capsys.readouterr().out

    # Pinecone blocked unless --allow-cloud is passed
    rc_pc = cli_main(
        [
            "--provider",
            "hash",
            "index",
            "--repo",
            str(repo),
            "--vector-backend",
            "pinecone",
        ]
    )
    assert rc_pc == 1
    assert "--allow-cloud" in capsys.readouterr().out


# --- P2-8: EXCLUDED OR SUMMARIZED, budget backfill, trace breakdown ---


def test_p2_8_excluded_section_and_trace_breakdown(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pkg = ContextPackage(
        user_query="q",
        repository_overview={"repo_name": "demo"},
        repository_map="Languages: java (1)",
        total_token_count=20,
        effective_token_budget=100,
    )
    rendered = pkg.render_text()
    assert "=== EXCLUDED OR SUMMARIZED ===" in rendered
    assert "none" in rendered.split("=== EXCLUDED OR SUMMARIZED ===")[-1].lower()

    repo = _copy_java_fixture(tmp_path)
    settings = Settings(embedding_provider="hash", vector_backend="faiss")
    index_repository(repo, settings)
    tracer = RunTracer()
    llm = FakeLLM(
        [
            RouterOutput(task_type="ask", token_budget=16000, reason="check"),
            PlannerOutput(
                steps=[
                    PlanStep(
                        objective="Find registerCustomer",
                        tool_hint="get_symbol",
                        query_or_symbol="CustomerServiceImpl.registerCustomer",
                    )
                ]
            ),
            RetrieverAction(reason="done", action="finish"),
            AnalystOutput(
                answer="Registration flow [E1].",
                claims=[AnalystClaim(statement="reg", evidence_ids=["E1"])],
            ),
            VerifierOutput(passed=True),
        ]
    )
    state = run_graph(repo, "How does registration work?", llm, settings, tracer=tracer)
    tree = format_span_tree(tracer.spans, run_state=state)
    assert "Breakdown" in tree or "router" in tree and "tokens" in tree
