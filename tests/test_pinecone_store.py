"""Tests for PineconeVectorStore, LangChain StructuredTools, and LangGraph state graph."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest

from app.config import Settings
from app.embeddings import HashEmbeddingProvider, PineconeVectorStore, default_repo_namespace
from app.storage.pipeline import index_repository, resolve_db_path
from app.storage.sqlite_store import SQLiteStore
from app.tools import RepoTools, ToolRunner

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


class _FakePineconeIndex:
    """In-memory mock of ``pinecone.Index`` supporting upsert, delete, and cosine query."""

    def __init__(self) -> None:
        self.namespaces: dict[str, dict[str, dict[str, Any]]] = {}
        self.deleted: list[tuple[list[str], str]] = []

    def upsert(self, vectors: list[dict[str, Any]], namespace: str = "") -> None:
        ns = self.namespaces.setdefault(namespace, {})
        for rec in vectors:
            ns[rec["id"]] = rec

    def delete(self, ids: list[str], namespace: str = "") -> None:
        self.deleted.append((list(ids), namespace))
        ns = self.namespaces.get(namespace, {})
        for cid in ids:
            ns.pop(cid, None)

    def query(
        self,
        vector: list[float],
        top_k: int,
        namespace: str = "",
        include_metadata: bool = True,
    ) -> dict[str, Any]:
        ns = self.namespaces.get(namespace, {})
        scored = []
        for cid, rec in ns.items():
            vals = rec["values"]
            sim = sum(a * b for a, b in zip(vector, vals, strict=True))
            scored.append(
                {
                    "id": cid,
                    "score": float(sim),
                    "metadata": rec["metadata"] if include_metadata else {},
                }
            )
        scored.sort(key=lambda m: -m["score"])
        return {"matches": scored[:top_k]}


class _FakeDocumentsClient:
    """In-memory mock of ``pinecone.client.documents.Documents``."""

    def __init__(self) -> None:
        self.namespaces: dict[str, dict[str, dict[str, Any]]] = {}
        self.deleted: list[tuple[list[str], str]] = []

    def upsert(self, *, namespace: str, documents: list[dict[str, Any]]) -> None:
        ns = self.namespaces.setdefault(namespace, {})
        for doc in documents:
            ns[doc["_id"]] = doc

    def delete(self, *, namespace: str, ids: list[str]) -> None:
        self.deleted.append((list(ids), namespace))
        ns = self.namespaces.get(namespace, {})
        for cid in ids:
            ns.pop(cid, None)

    def search(
        self,
        *,
        namespace: str,
        score_by: list[dict[str, Any]],
        top_k: int,
        include_fields: list[str] | None = None,
    ) -> Any:
        from types import SimpleNamespace

        ns = self.namespaces.get(namespace, {})
        clause = score_by[0]
        field = clause["field"]
        scored = []
        for cid, doc in ns.items():
            if clause["type"] == "dense_vector":
                sim = sum(a * b for a, b in zip(clause["values"], doc[field], strict=True))
            else:
                q_words = set(str(clause["query"]).lower().split())
                sim = float(sum(1 for w in q_words if w in str(doc.get(field, "")).lower()))
            payload = {"_id": cid, "_score": float(sim)}
            for k in include_fields or []:
                if k in doc:
                    payload[k] = doc[k]
            scored.append(payload)
        scored.sort(key=lambda m: -m["_score"])
        return SimpleNamespace(matches=scored[:top_k])


class _FakeDocumentIndex:
    def __init__(self) -> None:
        self.documents = _FakeDocumentsClient()


def test_pinecone_store_sync_delete_and_search(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    shutil.copytree(
        FIXTURES_DIR / "synthetic_booking_repo",
        repo,
        ignore=shutil.ignore_patterns(".repointel"),
    )
    settings = Settings(
        embedding_provider="hash",
        vector_backend="faiss",
        data_dir=tmp_path / ".ri",
    )
    index_repository(repo, settings)
    store = SQLiteStore(resolve_db_path(repo, settings))
    provider = HashEmbeddingProvider()

    with store.connect() as conn:
        rows = conn.execute("SELECT * FROM chunks").fetchall()
    from app.models.chunking import CodeChunk
    from app.models.repository import Language

    chunks = [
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

    fake_index = _FakePineconeIndex()
    ns = default_repo_namespace(repo)
    pc_store = PineconeVectorStore(
        store,
        provider,
        namespace=ns,
        settings=settings,
        index=fake_index,
    )

    count = pc_store.sync_chunks(chunks, deleted_ids=["obsolete_id"])
    assert count == len(chunks)
    assert fake_index.deleted == [(["obsolete_id"], ns)]

    hits = pc_store.search("createBooking reservation", limit=5)
    assert hits
    assert all(h.source == "semantic" for h in hits)
    assert any("booking_service.py" in h.file_path for h in hits)


def test_toolrunner_sandbox_and_pinecone_allow_cloud(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    shutil.copytree(
        FIXTURES_DIR / "synthetic_booking_repo",
        repo,
        ignore=shutil.ignore_patterns(".repointel"),
    )
    settings = Settings(
        embedding_provider="hash",
        vector_backend="faiss",
        data_dir=tmp_path / ".ri",
    )
    index_repository(repo, settings)

    runner = ToolRunner(RepoTools(repo, settings), settings)
    search_res = runner.run("retriever", "search_code", {"query": "createBooking", "k": 2})
    assert search_res.ok and search_res.items

    blocked_res = runner.run("retriever", "read_lines", {"file": ".env", "start": 1, "end": 5})
    assert not blocked_res.ok and "blocked" in blocked_res.error.lower()

    # Live Pinecone without allow_cloud=True must fail clearly before any API call
    store = SQLiteStore(resolve_db_path(repo, settings))
    pc_blocked = PineconeVectorStore(
        store,
        HashEmbeddingProvider(),
        namespace="ns",
        settings=Settings(allow_cloud=False, pinecone_api_key="pc-test"),
    )
    with pytest.raises(RuntimeError, match="--allow-cloud"):
        pc_blocked._get_index()


def test_resolve_vector_backend(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from app.storage.pipeline import resolve_vector_backend

    monkeypatch.setenv("PINECONE_API_KEY", "")
    monkeypatch.setenv("REPOINTEL_PINECONE_API_KEY", "")
    assert resolve_vector_backend(Settings(pinecone_api_key=None)) == "faiss"
    # Even with key set, 'auto' stays local unless allow_cloud=True
    assert resolve_vector_backend(Settings(pinecone_api_key="pc-test-key")) == "faiss"
    assert (
        resolve_vector_backend(Settings(pinecone_api_key="pc-test-key", allow_cloud=True))
        == "pinecone"
    )
    assert (
        resolve_vector_backend(
            Settings(pinecone_api_key="pc-test-key", allow_cloud=True, embedding_provider="hash")
        )
        == "faiss"
    )
    assert (
        resolve_vector_backend(Settings(vector_backend="pinecone", pinecone_api_key=None))
        == "pinecone"
    )

    # Unprefixed PINECONE_API_KEY & GEMINI_API_KEY in .env must load automatically
    monkeypatch.delenv("PINECONE_API_KEY", raising=False)
    monkeypatch.delenv("REPOINTEL_PINECONE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("REPOINTEL_GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "PINECONE_API_KEY=pc-from-dotenv\nGEMINI_API_KEY=gem-from-dotenv\nALLOW_CLOUD=false\n",
        encoding="utf-8",
    )
    loaded = Settings(_env_file=env_file, allow_cloud=True)  # type: ignore[call-arg]
    assert loaded.pinecone_api_key == "pc-from-dotenv"
    assert loaded.gemini_api_key == "gem-from-dotenv"
    assert resolve_vector_backend(loaded) == "pinecone"


def test_cli_vector_backend_before_and_after_subcommand() -> None:
    from app.main import _build_parser

    parser = _build_parser()
    before = parser.parse_args(["--vector-backend", "pinecone", "index", "--repo", "."])
    after = parser.parse_args(["index", "--repo", ".", "--vector-backend", "pinecone"])
    default = parser.parse_args(["index", "--repo", "."])
    assert before.vector_backend == "pinecone"
    assert after.vector_backend == "pinecone"
    assert default.vector_backend is None


def test_pinecone_document_schema_index_and_detection(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from app.embeddings.pinecone_store import _detect_doc_schema

    # Legacy single _values field -> returns None (vectors API)
    legacy_desc = SimpleNamespace(
        schema=SimpleNamespace(fields={"_values": SimpleNamespace(dimension=384, metric="cosine")})
    )
    assert _detect_doc_schema(legacy_desc, 384, "repointel") is None

    # Schema-based dense_vector field -> ('dense_vector', field_name)
    doc_desc = SimpleNamespace(
        schema=SimpleNamespace(
            fields={"embedding": SimpleNamespace(dimension=384, metric="cosine")}
        )
    )
    assert _detect_doc_schema(doc_desc, 384, "repointel") == ("dense_vector", "embedding")

    # Dimension mismatch raises explicit RuntimeError
    bad_desc = SimpleNamespace(
        schema=SimpleNamespace(
            fields={"embedding": SimpleNamespace(dimension=1536, metric="cosine")}
        )
    )
    with pytest.raises(RuntimeError, match="expected 384"):
        _detect_doc_schema(bad_desc, 384, "repointel")

    # Schema-based hosted embed field -> ('embed', field_name)
    embed_desc = SimpleNamespace(
        schema=SimpleNamespace(fields={"text": SimpleNamespace(embed={"model": "bge"})})
    )
    assert _detect_doc_schema(embed_desc, 384, "repointel") == ("embed", "text")

    # End-to-end sync + delete + search via Documents API mock
    repo = tmp_path / "repo"
    shutil.copytree(
        FIXTURES_DIR / "synthetic_booking_repo",
        repo,
        ignore=shutil.ignore_patterns(".repointel"),
    )
    settings = Settings(
        embedding_provider="hash",
        vector_backend="faiss",
        data_dir=tmp_path / ".ri",
    )
    index_repository(repo, settings)
    store = SQLiteStore(resolve_db_path(repo, settings))
    provider = HashEmbeddingProvider()
    with store.connect() as conn:
        rows = conn.execute("SELECT * FROM chunks").fetchall()
    from app.models.chunking import CodeChunk
    from app.models.repository import Language

    chunks = [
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

    fake_doc_idx = _FakeDocumentIndex()
    doc_store = PineconeVectorStore(
        store,
        provider,
        namespace="doc-ns",
        settings=settings,
        index=fake_doc_idx,
        doc_schema=("dense_vector", "embedding"),
    )
    assert doc_store.sync_chunks(chunks, deleted_ids=["old-1"]) == len(chunks)
    assert fake_doc_idx.documents.deleted == [(["old-1"], "doc-ns")]
    hits = doc_store.search("createBooking reservation", limit=5)
    assert hits
    assert any("booking_service.py" in h.file_path for h in hits)
