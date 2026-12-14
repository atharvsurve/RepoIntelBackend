"""Tests for Step 5: evaluation harness and baseline keyword metrics."""

from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.eval import evaluate_retriever, format_comparison_table, load_eval_dataset
from app.storage.pipeline import index_repository_basic, resolve_db_path
from app.storage.sqlite_store import SQLiteStore

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def test_eval_harness_on_synthetic_and_real_repo(tmp_path: Path) -> None:
    syn_repo = FIXTURES_DIR / "synthetic_booking_repo"
    settings = Settings(data_dir=tmp_path / ".repointel_syn")
    index_repository_basic(syn_repo, settings)
    syn_store = SQLiteStore(resolve_db_path(syn_repo, settings))

    syn_cases = load_eval_dataset(FIXTURES_DIR / "eval_synthetic.json")
    assert len(syn_cases) == 15

    syn_report = evaluate_retriever(
        strategy="keyword_fts5",
        cases=syn_cases,
        retriever=syn_store.search_fts,
        k=5,
    )
    assert syn_report.num_cases == 15
    assert syn_report.mean_recall_at_k >= 0.85
    assert syn_report.mrr >= 0.80

    # Also evaluate against the real RepoIntel repository itself (using isolated tmp data_dir)
    real_repo = Path(__file__).resolve().parent.parent
    real_settings = Settings(data_dir=tmp_path / ".repointel_real")
    index_repository_basic(real_repo, real_settings)
    real_store = SQLiteStore(resolve_db_path(real_repo, real_settings))

    real_cases = load_eval_dataset(FIXTURES_DIR / "eval_repointel.json")
    assert len(real_cases) == 5

    real_report = evaluate_retriever(
        strategy="keyword_fts5_real",
        cases=real_cases,
        retriever=real_store.search_fts,
        k=5,
    )
    assert real_report.mean_recall_at_k >= 0.80
    assert real_report.mrr >= 0.70

    table = format_comparison_table([syn_report, real_report])
    assert "keyword_fts5" in table
    assert "Recall@K" in table
