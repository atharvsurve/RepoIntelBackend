"""Tests for Phase 0 housekeeping fixes: class skeleton dedup and default fastembed."""

from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.context import ContextAssembler
from app.eval import evaluate_retriever, format_comparison_table, load_eval_dataset
from app.retrieval import RetrievalEngine
from app.storage.pipeline import index_repository

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def test_class_skeleton_dedup_with_customer_controller_fixture(tmp_path: Path) -> None:
    repo = FIXTURES_DIR / "customer_controller_sample"
    settings = Settings(
        data_dir=tmp_path / ".repointel",
        embedding_provider="hash",
        context_token_budget=4000,
    )
    index_repository(repo, settings)

    assembler = ContextAssembler(settings)
    pkg = assembler.assemble(repo, "Review registerCustomer endpoint")

    included_items = [*pkg.relevant_symbols, *pkg.dependency_information]
    included_quals = {item.qualified_name for item in included_items}
    assert "com.example.customer.CustomerController.registerCustomer" in included_quals

    # Full CustomerController class body must not be emitted alongside its methods
    assert "com.example.customer.CustomerController" not in included_quals
    assert all(item.symbol_type != "class" for item in included_items)

    # Compact skeleton summary is preserved in excluded_or_summarized
    cls_summaries = [
        ex
        for ex in pkg.excluded_or_summarized
        if ex.qualified_name == "com.example.customer.CustomerController"
    ]
    assert len(cls_summaries) == 1
    assert cls_summaries[0].status == "summarized"
    assert "customerService" in cls_summaries[0].summary


def test_default_provider_is_fastembed_and_creation_reaches_register_customer(
    tmp_path: Path,
) -> None:
    default_settings = Settings()
    assert default_settings.embedding_provider == "fastembed"

    repo = FIXTURES_DIR / "customer_controller_sample"
    settings = Settings(data_dir=tmp_path / ".repointel_fe", vector_backend="faiss")
    index_repository(repo, settings)

    engine = RetrievalEngine.from_repo(repo, settings)
    sem_hits = engine.search_semantic("customer creation", limit=5)
    assert sem_hits
    assert any(
        h.qualified_name and "registerCustomer" in h.qualified_name
        for h in sem_hits[:3]
    )


def test_compare_fastembed_vs_hash_on_synthetic_eval(tmp_path: Path) -> None:
    syn_repo = FIXTURES_DIR / "synthetic_booking_repo"
    cases = load_eval_dataset(FIXTURES_DIR / "eval_synthetic.json")

    hash_settings = Settings(data_dir=tmp_path / ".repointel_hash", embedding_provider="hash")
    index_repository(syn_repo, hash_settings)
    hash_eng = RetrievalEngine.from_repo(syn_repo, hash_settings)

    fe_settings = Settings(
        data_dir=tmp_path / ".repointel_fe",
        embedding_provider="fastembed",
        vector_backend="faiss",
    )
    index_repository(syn_repo, fe_settings)
    fe_eng = RetrievalEngine.from_repo(syn_repo, fe_settings)

    hash_sem = evaluate_retriever("semantic_hash", cases, hash_eng.search_semantic, k=5)
    fe_sem = evaluate_retriever("semantic_fastembed", cases, fe_eng.search_semantic, k=5)
    hash_rrf = evaluate_retriever("rrf_hash", cases, hash_eng.search, k=5)
    fe_rrf = evaluate_retriever("rrf_fastembed", cases, fe_eng.search, k=5)

    table = format_comparison_table([hash_sem, fe_sem, hash_rrf, fe_rrf])
    assert "semantic_fastembed" in table
    assert fe_sem.mean_recall_at_k >= hash_sem.mean_recall_at_k
    assert fe_rrf.mean_recall_at_k >= 0.90
