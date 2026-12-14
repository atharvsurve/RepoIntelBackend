"""Tests for Step 6: structural chunking, embedding cache, FAISS, and semantic eval."""

from __future__ import annotations

from pathlib import Path

from app.chunking import chunk_file
from app.config import Settings
from app.embeddings import (
    FaissVectorStore,
    HashEmbeddingProvider,
    populate_embedding_cache,
    rebuild_faiss_index,
)
from app.embeddings.provider import resolve_model_prefixes
from app.eval import evaluate_retriever, format_comparison_table, load_eval_dataset
from app.models.repository import Language
from app.parsing import parse_file
from app.storage.pipeline import index_repository, resolve_db_path, resolve_faiss_path
from app.storage.sqlite_store import SQLiteStore

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def test_structural_chunker_rules() -> None:
    py_code = '''
CONST_TIMEOUT = 30

class Account:
    balance: int = 0

    def get_balance(self) -> int:
        return self.balance

    def deposit(self, amount: int) -> int:
        """Add funds to account."""
        if amount <= 0:
            raise ValueError("must be positive")
        self.balance += amount
        return self.balance
'''
    parsed = parse_file("src/account.py", Language.PYTHON, py_code)
    chunks = chunk_file("src/account.py", Language.PYTHON, py_code, parsed)

    by_type = [(c.symbol_type, c.qualified_name) for c in chunks]
    assert ("class", "src.account.Account") in by_type
    assert ("method", "src.account.Account.deposit") in by_type
    assert ("module", "src.account") in by_type
    # Trivial getter should be omitted as a standalone chunk
    assert ("method", "src.account.Account.get_balance") not in by_type

    cls_chunk = next(c for c in chunks if c.symbol_type == "class")
    assert "def deposit(" in cls_chunk.content
    assert "must be positive" not in cls_chunk.content  # skeleton only, not method body

    # Oversized method splits structurally with parent metadata kept
    big_lines = ["def big_fn(x: int) -> int:"] + [f"    y_{i} = x + {i}" for i in range(160)]
    big_code = "\n".join(big_lines) + "\n    return x\n"
    big_parsed = parse_file("src/big.py", Language.PYTHON, big_code)
    big_chunks = chunk_file(
        "src/big.py", Language.PYTHON, big_code, big_parsed, max_chunk_tokens=120
    )
    assert len(big_chunks) >= 2
    assert all(c.symbol_id is not None for c in big_chunks)
    assert all("part " in c.header_text for c in big_chunks)

    # Markdown splits by heading
    md = "# Intro\nHello\n\n## Refunds\n24h policy\n"
    md_parsed = parse_file("docs/guide.md", Language.MARKDOWN, md)
    md_chunks = chunk_file("docs/guide.md", Language.MARKDOWN, md, md_parsed)
    assert len(md_chunks) == 2
    assert md_chunks[1].qualified_name == "docs/guide.md#Intro > Refunds"


def test_embedding_cache_faiss_rebuild_and_semantic_eval(tmp_path: Path) -> None:
    assert resolve_model_prefixes("nomic-embed-text") == ("search_document: ", "search_query: ")

    syn_repo = FIXTURES_DIR / "synthetic_booking_repo"
    settings = Settings(
        data_dir=tmp_path / ".repointel",
        embedding_provider="hash",
    )
    _, stats = index_repository(syn_repo, settings)
    assert int(stats["chunks"] or 0) > 0
    assert int(stats["embedding_cache"] or 0) > 0

    store = SQLiteStore(resolve_db_path(syn_repo, settings))
    faiss_path = resolve_faiss_path(syn_repo, settings)
    assert faiss_path.is_file()

    # Re-populating cache for unchanged chunks must produce 0 new embeddings
    provider = HashEmbeddingProvider()
    with store.connect() as conn:
        rows = conn.execute("SELECT * FROM chunks").fetchall()
    from app.models.chunking import CodeChunk

    stored_chunks = [
        CodeChunk(
            id=r["id"],
            file_path=r["file_path"],
            symbol_id=r["symbol_id"],
            parent_symbol_id=r["parent_symbol_id"],
            parent_qualified_name=r["parent_qualified_name"],
            language=Language(r["language"]),
            symbol_type=r["symbol_type"],
            qualified_name=r["qualified_name"],
            start_line=int(r["start_line"]),
            end_line=int(r["end_line"]),
            header_text=r["header_text"],
            content=r["content"],
            content_hash=r["content_hash"],
            token_count=int(r["token_count"]),
        )
        for r in rows
    ]
    hits, newly = populate_embedding_cache(store, provider, stored_chunks)
    assert newly == 0
    assert hits == len(stored_chunks)

    # Delete FAISS index and prove it rebuilds cleanly from SQLite cache
    faiss_path.unlink()
    rebuilt_count = rebuild_faiss_index(store, provider, faiss_path)
    assert rebuilt_count == len(stored_chunks)

    vec_store = FaissVectorStore(store, provider, faiss_path)
    syn_cases = load_eval_dataset(FIXTURES_DIR / "eval_synthetic.json")
    kw_report = evaluate_retriever("keyword_fts5", syn_cases, store.search_fts, k=5)
    sem_report = evaluate_retriever("semantic_faiss", syn_cases, vec_store.search, k=5)
    table = format_comparison_table([kw_report, sem_report])
    assert "semantic_faiss" in table
    assert sem_report.mean_recall_at_k >= 0.70
