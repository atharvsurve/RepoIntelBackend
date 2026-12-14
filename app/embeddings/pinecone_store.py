"""Pinecone serverless vector storage backed by SQLite embedding_cache.

Stores chunk embeddings in a Pinecone index partitioned by repository namespace,
while keeping SQLite as the local source of truth for chunks and cache lookups.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

import numpy as np

from app.config import Settings
from app.embeddings.provider import EmbeddingProvider
from app.logging_config import get_logger
from app.models.chunking import CodeChunk
from app.models.retrieval import SearchHit
from app.runtime import warn_cloud_once
from app.storage.sqlite_store import SQLiteStore

logger = get_logger("embeddings.pinecone")


def default_repo_namespace(repo_root: Path | str) -> str:
    """Derive a clean deterministic Pinecone namespace for ``repo_root``."""
    resolved = Path(repo_root).resolve()
    digest = hashlib.sha256(str(resolved).encode("utf-8")).hexdigest()[:8]
    safe_name = "".join(ch if ch.isalnum() or ch == "-" else "-" for ch in resolved.name.lower())
    return f"{safe_name[:32] or 'repo'}-{digest}"


def _load_cached_vectors(
    store: SQLiteStore,
    provider: EmbeddingProvider,
    chunks: list[CodeChunk],
) -> dict[str, list[float]]:
    """Fetch float vectors from SQLite ``embedding_cache`` keyed by ``content_hash``."""
    hashes = list({c.content_hash for c in chunks})
    vectors: dict[str, list[float]] = {}
    if not hashes:
        return vectors

    with store.connect() as conn:
        for start in range(0, len(hashes), 400):
            batch = hashes[start : start + 400]
            placeholders = ",".join("?" for _ in batch)
            rows = conn.execute(
                f"""
                SELECT content_hash, vector_blob FROM embedding_cache
                WHERE model_name = ? AND model_version = ? AND content_hash IN ({placeholders})
                """,
                (provider.model_name, provider.model_version, *batch),
            ).fetchall()
            for row in rows:
                arr = np.frombuffer(row["vector_blob"], dtype=np.float32)
                vectors[str(row["content_hash"])] = arr.tolist()
    return vectors


def _detect_doc_schema(desc: Any, expected_dim: int, idx_name: str) -> tuple[str, str] | None:
    """Return ``('dense_vector'|'embed', field_name)`` for document indexes, else ``None``."""
    schema = getattr(desc, "schema", None)
    fields: dict[str, Any] = getattr(schema, "fields", None) or {}
    if not fields:
        return None
    if list(fields.keys()) == ["_values"]:
        vec_dim = getattr(fields["_values"], "dimension", None)
        if vec_dim is not None and int(vec_dim) != expected_dim:
            raise RuntimeError(
                f"Pinecone index '{idx_name}' has dimension {vec_dim}, expected {expected_dim}."
            )
        return None

    for name, spec in fields.items():
        if getattr(spec, "dimension", None) is not None and getattr(spec, "metric", None):
            dim = int(spec.dimension)
            if dim != expected_dim:
                raise RuntimeError(
                    f"Pinecone index '{idx_name}' field '{name}' has dimension {dim}, "
                    f"expected {expected_dim}."
                )
            return ("dense_vector", str(name))

    for name, spec in fields.items():
        if getattr(spec, "embed", None) is not None:
            return ("embed", str(name))

    raise RuntimeError(
        f"Pinecone index '{idx_name}' schema {list(fields.keys())} has no dense_vector "
        f"(dimension={expected_dim}) or embed field."
    )


def _match_fields(match: Any) -> tuple[str, float, dict[str, Any]]:
    """Normalize a classic vector match dict/object or Pinecone ``Document`` search hit."""
    if isinstance(match, dict):
        meta = match.get("metadata") or {
            k: v for k, v in match.items() if k not in {"id", "_id", "score", "_score"}
        }
        return str(match.get("id") or match.get("_id") or ""), float(
            match.get("score") or match.get("_score") or 0.0
        ), dict(meta)

    mid = str(getattr(match, "id", None) or getattr(match, "_id", ""))
    raw_score = getattr(match, "score", None)
    if raw_score is None:
        raw_score = getattr(match, "_score", 0.0)
    score = float(raw_score or 0.0)
    raw_meta = getattr(match, "metadata", None)
    if isinstance(raw_meta, dict):
        return mid, score, raw_meta
    if hasattr(match, "to_dict"):
        d = match.to_dict()
        return mid, score, {k: v for k, v in d.items() if k not in {"_id", "_score"}}
    return mid, score, {}


class PineconeVectorStore:
    """Upserts, deletes, and queries chunk embeddings in Pinecone."""

    def __init__(
        self,
        store: SQLiteStore,
        provider: EmbeddingProvider,
        *,
        namespace: str,
        settings: Settings | None = None,
        index: Any | None = None,
        doc_schema: tuple[str, str] | None = None,
    ) -> None:
        self.store = store
        self.provider = provider
        self.namespace = namespace
        self.settings = settings or Settings()
        self._index: Any | None = index
        self._doc_schema: tuple[str, str] | None = doc_schema

    def _get_index(self) -> Any:
        if self._index is not None:
            return self._index

        if not self.settings.allow_cloud:
            raise RuntimeError(
                "Pinecone vector backend sends embeddings and chunk metadata to Pinecone Cloud; "
                "pass --allow-cloud (or set REPOINTEL_ALLOW_CLOUD=true) to enable it, "
                "or use --vector-backend faiss for local-only storage."
            )

        api_key = self.settings.pinecone_api_key or os.getenv("PINECONE_API_KEY")
        if not api_key:
            raise RuntimeError(
                "PINECONE_API_KEY is not set. Set PINECONE_API_KEY in .env/environment "
                "or pass --vector-backend faiss for local-only storage."
            )

        warn_cloud_once(
            "pinecone",
            f"Using Pinecone Cloud (index='{self.settings.pinecone_index_name}'): "
            "stores 384-d embeddings plus file_path, symbol_id, qualified_name, and line ranges.",
        )

        from pinecone import Pinecone, ServerlessSpec

        pc = Pinecone(api_key=api_key)
        idx_name = self.settings.pinecone_index_name
        existing = {item["name"] for item in pc.list_indexes()}
        if idx_name not in existing:
            logger.info(
                "Creating Pinecone serverless index '%s' (dim=%d)",
                idx_name,
                self.provider.dimensions,
            )
            pc.create_index(
                name=idx_name,
                dimension=self.provider.dimensions,
                metric="cosine",
                spec=ServerlessSpec(
                    cloud=self.settings.pinecone_cloud,
                    region=self.settings.pinecone_region,
                ),
            )
        desc = pc.describe_index(idx_name)
        self._doc_schema = _detect_doc_schema(desc, self.provider.dimensions, idx_name)
        self._index = pc.Index(idx_name)
        return self._index

    def sync_chunks(
        self,
        chunks: list[CodeChunk],
        *,
        deleted_ids: list[str] | None = None,
        batch_size: int = 100,
    ) -> int:
        """Delete obsolete chunk IDs and upsert active chunks into Pinecone."""
        index = self._get_index()
        if deleted_ids:
            for start in range(0, len(deleted_ids), batch_size):
                batch_ids = deleted_ids[start : start + batch_size]
                if self._doc_schema is not None:
                    index.documents.delete(namespace=self.namespace, ids=batch_ids)
                else:
                    index.delete(ids=batch_ids, namespace=self.namespace)

        if not chunks:
            return 0

        vectors_by_hash = _load_cached_vectors(self.store, self.provider, chunks)
        records: list[dict[str, Any]] = []
        for ch in chunks:
            meta = {
                "file_path": ch.file_path,
                "symbol_id": ch.symbol_id or "",
                "qualified_name": ch.qualified_name,
                "symbol_type": ch.symbol_type,
                "start_line": ch.start_line,
                "end_line": ch.end_line,
            }
            if self._doc_schema is not None:
                schema_mode, field_name = self._doc_schema
                if schema_mode == "dense_vector":
                    vec = vectors_by_hash.get(ch.content_hash)
                    if vec is None:
                        continue
                    records.append({"_id": ch.id, field_name: vec, **meta})
                else:
                    text = f"{ch.header_text}\n{ch.content}".strip()[:8000]
                    records.append({"_id": ch.id, field_name: text or ch.qualified_name, **meta})
            else:
                vec = vectors_by_hash.get(ch.content_hash)
                if vec is None:
                    continue
                records.append({"id": ch.id, "values": vec, "metadata": meta})

        for start in range(0, len(records), batch_size):
            batch = records[start : start + batch_size]
            if self._doc_schema is not None:
                index.documents.upsert(namespace=self.namespace, documents=batch)
            else:
                index.upsert(vectors=batch, namespace=self.namespace)

        logger.info(
            "Synced %d %s to Pinecone index '%s' (namespace='%s')",
            len(records),
            "documents" if self._doc_schema else "vectors",
            self.settings.pinecone_index_name,
            self.namespace,
        )
        return len(records)

    def delete_namespace(self) -> None:
        """Delete all vectors/documents in this repository's Pinecone namespace."""
        index = self._get_index()
        if self._doc_schema is not None:
            index.documents.delete(namespace=self.namespace, delete_all=True)
        else:
            index.delete(delete_all=True, namespace=self.namespace)

    def search(self, query: str, limit: int = 20) -> list[SearchHit]:
        """Query Pinecone (vector or document schema index) and hydrate chunks from SQLite."""
        if not query.strip():
            return []

        index = self._get_index()
        if self._doc_schema is not None:
            schema_mode, field_name = self._doc_schema
            if schema_mode == "dense_vector":
                clause: dict[str, Any] = {
                    "type": "dense_vector",
                    "field": field_name,
                    "values": self.provider.embed_query(query),
                }
            else:
                clause = {"type": "embed", "field": field_name, "query": query}
            response = index.documents.search(
                namespace=self.namespace,
                score_by=[clause],
                top_k=limit,
                include_fields=[
                    "file_path",
                    "symbol_id",
                    "qualified_name",
                    "symbol_type",
                    "start_line",
                    "end_line",
                ],
            )
        else:
            q_vec = self.provider.embed_query(query)
            response = index.query(
                vector=q_vec,
                top_k=limit,
                namespace=self.namespace,
                include_metadata=True,
            )

        matches = response.get("matches", []) if isinstance(response, dict) else response.matches
        if not matches:
            return []

        parsed = [_match_fields(m) for m in matches]
        match_ids = [cid for cid, _, _ in parsed if cid]
        if not match_ids:
            return []
        placeholders = ",".join("?" for _ in match_ids)
        with self.store.connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM chunks WHERE id IN ({placeholders})",
                match_ids,
            ).fetchall()
        by_id = {str(r["id"]): r for r in rows}

        hits: list[SearchHit] = []
        for rank, (cid, raw_score, meta) in enumerate(parsed, start=1):
            row = by_id.get(cid)
            score = round(max(0.0, raw_score), 6)

            file_path = str(row["file_path"]) if row else str(meta.get("file_path", ""))
            if not file_path:
                continue
            hits.append(
                SearchHit(
                    entry_id=cid,
                    entry_type="chunk",
                    file_path=file_path,
                    symbol_id=row["symbol_id"] if row else (meta.get("symbol_id") or None),
                    qualified_name=str(
                        row["qualified_name"] if row else meta.get("qualified_name", file_path)
                    ),
                    symbol_type=str(
                        row["symbol_type"] if row else meta.get("symbol_type", "chunk")
                    ),
                    signature=None,
                    start_line=int(row["start_line"] if row else meta.get("start_line", 1)),
                    end_line=int(row["end_line"] if row else meta.get("end_line", 1)),
                    score=score,
                    source="semantic",
                    snippet=str(row["content"])[:400] if row else "",
                    reasons=[f"Pinecone cosine similarity {score:.4f} (rank #{rank})"],
                    per_source_ranks={"semantic": rank},
                    per_source_scores={"semantic": score},
                )
            )
        return hits
