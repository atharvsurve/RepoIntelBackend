"""Tests for Step 9 & 10: dependency graph, expansion, trace, and PageRank repo map."""

from __future__ import annotations

from pathlib import Path

from app.chunking.chunker import approx_tokens
from app.config import Settings
from app.graph import build_dependency_graph, expand_from_seeds, generate_repo_map, trace_symbol
from app.retrieval import RetrievalEngine
from app.storage.pipeline import index_repository, resolve_db_path
from app.storage.sqlite_store import SQLiteStore

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def test_dependency_graph_expansion_trace_and_pagerank_map(tmp_path: Path) -> None:
    syn_repo = FIXTURES_DIR / "synthetic_booking_repo"
    settings = Settings(
        data_dir=tmp_path / ".repointel",
        embedding_provider="hash",
        repo_map_token_budget=350,
    )
    index_repository(syn_repo, settings)
    store = SQLiteStore(resolve_db_path(syn_repo, settings))

    graph = build_dependency_graph(store, persist_resolutions=True)
    assert graph.number_of_nodes() > 10
    assert graph.number_of_edges() > 10

    # Check relationships were updated in SQLite with resolution_status
    rels = store.get_all_relationships()
    assert any(r[2].resolution_status.value == "resolved" for r in rels)

    # Trace BookingService.createBooking
    traced = trace_symbol(graph, store, "BookingService.createBooking")
    assert len(traced["matches"]) == 1  # type: ignore[arg-type]
    match = traced["matches"][0]  # type: ignore[index]
    callee_names = {c["qualified_name"] for c in match["callees"]}
    assert any("capture_charge" in n for n in callee_names)
    assert any("validate_user_token" in n for n in callee_names)

    # Graph expansion from fused top seeds (must stay strictly downstream of RRF)
    engine = RetrievalEngine.from_repo(syn_repo, settings)
    seeds = engine.search("Where is booking created?", limit=3)
    expanded = expand_from_seeds(graph, seeds, max_hops=2, max_results=10)
    assert expanded
    assert all(h.source == "graph" for h in expanded)
    assert all(h.reasons for h in expanded)

    # Personalized PageRank repo map respects token budget
    repo_map = generate_repo_map(
        store,
        graph,
        seed_hits=seeds,
        token_budget=settings.repo_map_token_budget,
    )
    assert "Languages:" in repo_map
    assert "booking_service.py" in repo_map
    assert approx_tokens(repo_map) <= settings.repo_map_token_budget + 10
