"""Tests for Step 7: structural retrieval, RRF fusion, optional reranker, and eval comparison."""

from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.eval import evaluate_retriever, format_comparison_table, load_eval_dataset
from app.models.retrieval import SearchHit
from app.retrieval import RetrievalEngine, extract_query_clues, reciprocal_rank_fusion
from app.storage.pipeline import index_repository

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


class _StubReranker:
    """Deterministic test reranker verifying the optional reranker hook."""

    def rerank(self, query: str, hits: list[SearchHit], top_n: int = 10) -> list[SearchHit]:
        boosted: list[SearchHit] = []
        for h in hits:
            bonus = 10.0 if "booking_service.py" in h.file_path else 0.0
            boosted.append(
                h.model_copy(
                    update={
                        "score": h.score + bonus,
                        "reasons": [*h.reasons, "stub_reranked"],
                    }
                )
            )
        boosted.sort(key=lambda x: -x.score)
        return boosted[:top_n]


def test_extract_query_clues() -> None:
    paths, idents = extract_query_clues(
        "Check BookingService.createBooking in src/booking_service.py and cancel_booking"
    )
    assert "src/booking_service.py" in paths
    assert "BookingService.createBooking" in idents
    assert "cancel_booking" in idents


def test_rrf_deduplication_and_explanations() -> None:
    h_kw = SearchHit(
        entry_id="sym1",
        entry_type="symbol",
        file_path="src/a.py",
        symbol_id="sym1",
        qualified_name="src.a.fn",
        start_line=10,
        end_line=20,
        score=5.0,
        source="keyword",
        reasons=["FTS5 match"],
    )
    h_sem = SearchHit(
        entry_id="chunk1",
        entry_type="chunk",
        file_path="src/a.py",
        symbol_id="sym1",
        qualified_name="src.a.fn",
        start_line=10,
        end_line=20,
        score=0.92,
        source="semantic",
        snippet="def fn(): pass",
        reasons=["FAISS match"],
    )
    fused = reciprocal_rank_fusion({"keyword": [h_kw], "semantic": [h_sem]}, k=60)
    assert len(fused) == 1
    assert fused[0].per_source_ranks == {"keyword": 1, "semantic": 1}
    assert "FTS5 match" in fused[0].reasons
    assert "FAISS match" in fused[0].reasons
    assert any("RRF fused" in r for r in fused[0].reasons)


def test_retrieval_engine_modes_and_eval_comparison(tmp_path: Path) -> None:
    syn_repo = FIXTURES_DIR / "synthetic_booking_repo"
    settings = Settings(data_dir=tmp_path / ".repointel", embedding_provider="hash")
    index_repository(syn_repo, settings)

    engine = RetrievalEngine.from_repo(syn_repo, settings)

    # Independent modes work standalone
    struct_hits = engine.search_structural("Where is BookingService.createBooking?")
    assert struct_hits
    assert struct_hits[0].file_path == "src/booking_service.py"

    kw_hits = engine.search_keyword("refund cancellation")
    assert kw_hits

    sem_hits = engine.search_semantic("refund cancellation")
    assert sem_hits

    # Compare keyword vs semantic vs RRF on eval set
    syn_cases = load_eval_dataset(FIXTURES_DIR / "eval_synthetic.json")
    kw_rep = evaluate_retriever("keyword", syn_cases, engine.search_keyword, k=5)
    sem_rep = evaluate_retriever("semantic", syn_cases, engine.search_semantic, k=5)
    rrf_rep = evaluate_retriever("rrf_fused", syn_cases, engine.search, k=5)

    table = format_comparison_table([kw_rep, sem_rep, rrf_rep])
    assert "rrf_fused" in table
    assert rrf_rep.mean_recall_at_k >= 0.85
    assert rrf_rep.mrr >= 0.85

    # Optional reranker hook
    reranked_engine = RetrievalEngine.from_repo(syn_repo, settings, reranker=_StubReranker())
    reranked = reranked_engine.search("refund flow", limit=5)
    assert reranked
    assert "stub_reranked" in reranked[0].reasons
