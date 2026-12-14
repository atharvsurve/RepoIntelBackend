"""SQLite embedding cache and rebuildable FAISS flat index (IndexIDMap2 + IndexFlatIP)."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from app.embeddings.provider import EmbeddingProvider
from app.logging_config import get_logger
from app.models.chunking import CodeChunk
from app.models.retrieval import SearchHit
from app.storage.sqlite_store import SQLiteStore

logger = get_logger("embeddings.vector_store")


def _import_faiss() -> Any:
    """Lazy-load faiss with Windows OpenMP thread safety defaults."""
    os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    import faiss

    return faiss


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _vec_to_blob(vec: list[float]) -> bytes:
    return np.asarray(vec, dtype=np.float32).tobytes()


def _blob_to_vec(blob: bytes, dimensions: int) -> np.ndarray:
    arr = np.frombuffer(blob, dtype=np.float32)
    if arr.shape[0] != dimensions:
        raise ValueError(f"Cached vector dimension {arr.shape[0]} != expected {dimensions}")
    return arr


def store_chunks(store: SQLiteStore, chunks: list[CodeChunk], file_id_map: dict[str, int]) -> None:
    """Replace all stored chunks in SQLite within a single transaction."""
    with store.connect() as conn:
        conn.execute("DELETE FROM chunks")
        _insert_chunk_rows(conn, chunks, file_id_map)


def upsert_chunks_for_files(
    store: SQLiteStore,
    changed_or_removed_paths: list[str],
    new_chunks: list[CodeChunk],
    file_id_map: dict[str, int],
) -> None:
    """Incrementally replace chunks only for changed, renamed, or deleted files."""
    with store.connect() as conn:
        for rel in changed_or_removed_paths:
            conn.execute("DELETE FROM chunks WHERE file_path = ?", (rel,))
        _insert_chunk_rows(conn, new_chunks, file_id_map)


def _insert_chunk_rows(
    conn: object, chunks: list[CodeChunk], file_id_map: dict[str, int]
) -> None:
    for chunk in chunks:
        file_id = file_id_map.get(chunk.file_path)
        if file_id is None:
            continue
        conn.execute(  # type: ignore[attr-defined]
            """
            INSERT INTO chunks(
                id, file_id, symbol_id, parent_symbol_id, parent_qualified_name,
                file_path, language, symbol_type, qualified_name,
                start_line, end_line, content, header_text, content_hash, token_count
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                chunk.id,
                file_id,
                chunk.symbol_id,
                chunk.parent_symbol_id,
                chunk.parent_qualified_name,
                chunk.file_path,
                chunk.language.value,
                chunk.symbol_type,
                chunk.qualified_name,
                chunk.start_line,
                chunk.end_line,
                chunk.content,
                chunk.header_text,
                chunk.content_hash,
                chunk.token_count,
            ),
        )


def populate_embedding_cache(
    store: SQLiteStore,
    provider: EmbeddingProvider,
    chunks: list[CodeChunk],
) -> tuple[int, int]:
    """Compute embeddings only for chunks not yet cached under (content_hash, model, version).

    Returns ``(cache_hits, newly_embedded)``.
    """
    unique_by_hash: dict[str, CodeChunk] = {}
    for ch in chunks:
        unique_by_hash.setdefault(ch.content_hash, ch)

    if not unique_by_hash:
        return (0, 0)

    hashes = list(unique_by_hash.keys())
    existing: set[str] = set()
    with store.connect() as conn:
        # Query in batches to stay well under SQLite variable limits
        for start in range(0, len(hashes), 400):
            batch = hashes[start : start + 400]
            placeholders = ",".join("?" for _ in batch)
            rows = conn.execute(
                f"""
                SELECT content_hash FROM embedding_cache
                WHERE model_name = ? AND model_version = ? AND content_hash IN ({placeholders})
                """,
                (provider.model_name, provider.model_version, *batch),
            ).fetchall()
            for r in rows:
                existing.add(str(r["content_hash"]))

    missing_hashes = [h for h in hashes if h not in existing]
    cache_hits = len(chunks) - sum(1 for ch in chunks if ch.content_hash in set(missing_hashes))

    if not missing_hashes:
        return (len(chunks), 0)

    texts = [unique_by_hash[h].embedding_text() for h in missing_hashes]
    vectors = provider.embed_documents(texts)
    now = _now_iso()

    with store.connect() as conn:
        for h, vec in zip(missing_hashes, vectors, strict=True):
            conn.execute(
                """
                INSERT OR REPLACE INTO embedding_cache(
                    content_hash, model_name, model_version, dimensions, vector_blob, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    h,
                    provider.model_name,
                    provider.model_version,
                    len(vec),
                    _vec_to_blob(vec),
                    now,
                ),
            )
        conn.execute(
            "INSERT OR REPLACE INTO index_metadata(key, value) VALUES ('embedding_model', ?)",
            (f"{provider.model_name}@{provider.model_version}",),
        )

    logger.info(
        "Embedding sync (%s): %d cache hits, %d newly embedded",
        provider.model_name,
        cache_hits,
        len(missing_hashes),
    )
    return (cache_hits, len(missing_hashes))


def rebuild_faiss_index(
    store: SQLiteStore,
    provider: EmbeddingProvider,
    faiss_path: Path,
) -> int:
    """Rebuild the derived FAISS ``IndexIDMap2(IndexFlatIP)`` completely from SQLite."""
    with store.connect() as conn:
        rows = conn.execute(
            """
            SELECT c.rowid AS faiss_id, e.vector_blob, e.dimensions
            FROM chunks AS c
            JOIN embedding_cache AS e
              ON c.content_hash = e.content_hash
            WHERE e.model_name = ? AND e.model_version = ?
            ORDER BY c.rowid
            """,
            (provider.model_name, provider.model_version),
        ).fetchall()

    faiss = _import_faiss()
    faiss_path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        base = faiss.IndexFlatIP(provider.dimensions)
        index = faiss.IndexIDMap2(base)
        faiss.write_index(index, str(faiss_path))
        return 0

    dim = int(rows[0]["dimensions"])
    base = faiss.IndexFlatIP(dim)
    index = faiss.IndexIDMap2(base)

    ids = np.array([int(r["faiss_id"]) for r in rows], dtype=np.int64)
    vecs = np.vstack([_blob_to_vec(r["vector_blob"], dim) for r in rows]).astype(np.float32)
    index.add_with_ids(vecs, ids)

    tmp_path = faiss_path.with_suffix(".faiss.tmp")
    faiss.write_index(index, str(tmp_path))
    tmp_path.replace(faiss_path)
    logger.info("Rebuilt FAISS flat index (%d vectors, dim=%d) at %s", len(rows), dim, faiss_path)
    return len(rows)


def sync_embeddings_and_faiss(
    store: SQLiteStore,
    provider: EmbeddingProvider,
    chunks: list[CodeChunk],
    faiss_path: Path,
) -> tuple[int, int, int]:
    """Store chunks, populate missing embeddings in cache, and rebuild FAISS."""
    files = store.get_all_files()
    file_id_map = {str(f["relative_path"]): int(f["id"]) for f in files}
    store_chunks(store, chunks, file_id_map)
    cache_hits, newly_embedded = populate_embedding_cache(store, provider, chunks)
    total_vectors = rebuild_faiss_index(store, provider, faiss_path)
    return (cache_hits, newly_embedded, total_vectors)


class FaissVectorStore:
    """Semantic search over the derived FAISS index backed by SQLite chunks."""

    def __init__(
        self,
        store: SQLiteStore,
        provider: EmbeddingProvider,
        faiss_path: Path,
    ) -> None:
        self.store = store
        self.provider = provider
        self.faiss_path = faiss_path

    def search(self, query: str, limit: int = 20) -> list[SearchHit]:
        """Search FAISS by query embedding and resolve matching chunk metadata from SQLite."""
        if not query.strip():
            return []

        faiss = _import_faiss()
        if not self.faiss_path.is_file():
            rebuild_faiss_index(self.store, self.provider, self.faiss_path)

        index = faiss.read_index(str(self.faiss_path))
        if index.ntotal == 0:
            return []

        q_vec = np.asarray([self.provider.embed_query(query)], dtype=np.float32)
        k = min(limit, int(index.ntotal))
        scores, ids = index.search(q_vec, k)

        matched_pairs: list[tuple[int, float]] = []
        for faiss_id, score in zip(ids[0].tolist(), scores[0].tolist(), strict=True):
            if faiss_id < 0:
                continue
            matched_pairs.append((int(faiss_id), float(score)))

        if not matched_pairs:
            return []

        placeholders = ",".join("?" for _ in matched_pairs)
        row_ids = [pair[0] for pair in matched_pairs]
        with self.store.connect() as conn:
            rows = conn.execute(
                f"SELECT rowid AS faiss_id, * FROM chunks WHERE rowid IN ({placeholders})",
                row_ids,
            ).fetchall()

        by_rowid = {int(r["faiss_id"]): r for r in rows}
        hits: list[SearchHit] = []
        for rank, (faiss_id, raw_score) in enumerate(matched_pairs, start=1):
            row = by_rowid.get(faiss_id)
            if row is None:
                continue
            score = round(max(0.0, raw_score), 6)
            hits.append(
                SearchHit(
                    entry_id=str(row["id"]),
                    entry_type="chunk",
                    file_path=str(row["file_path"]),
                    symbol_id=row["symbol_id"],
                    qualified_name=str(row["qualified_name"]),
                    symbol_type=str(row["symbol_type"]),
                    signature=None,
                    start_line=int(row["start_line"]),
                    end_line=int(row["end_line"]),
                    score=score,
                    source="semantic",
                    snippet=str(row["content"])[:400],
                    reasons=[f"FAISS cosine similarity {score:.4f} (rank #{rank})"],
                    per_source_ranks={"semantic": rank},
                    per_source_scores={"semantic": score},
                )
            )
        return hits
