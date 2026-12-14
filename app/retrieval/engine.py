"""Unified retrieval engine supporting keyword, semantic, structural, and RRF fusion."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from app.config import Settings
from app.embeddings import (
    FaissVectorStore,
    PineconeVectorStore,
    create_embedding_provider,
    default_repo_namespace,
)
from app.models.retrieval import SearchHit
from app.retrieval.fusion import reciprocal_rank_fusion
from app.retrieval.reranker import FastEmbedCrossEncoderReranker, Reranker
from app.retrieval.structural import StructuralRetriever
from app.runtime import AppContext
from app.storage.pipeline import resolve_db_path, resolve_faiss_path, resolve_vector_backend
from app.storage.sqlite_store import SQLiteStore


class VectorSearchStore(Protocol):
    """Protocol implemented by both PineconeVectorStore and FaissVectorStore."""

    def search(self, query: str, limit: int = 20) -> list[SearchHit]:
        """Return semantic SearchHits for ``query``."""
        ...


class RetrievalEngine:
    """Provides independent and fused retrieval over an indexed repository."""

    def __init__(
        self,
        store: SQLiteStore,
        vector_store: VectorSearchStore | None = None,
        settings: Settings | None = None,
        reranker: Reranker | None = None,
    ) -> None:
        self.settings = settings or Settings()
        self.store = store
        self.vector_store = vector_store
        self.structural = StructuralRetriever(store)
        self.reranker = reranker
        if self.reranker is None and self.settings.enable_reranker:
            self.reranker = FastEmbedCrossEncoderReranker(self.settings.reranker_model)

    @classmethod
    def from_repo(
        cls,
        repo_root: Path | str,
        settings: Settings | None = None,
        reranker: Reranker | None = None,
        app_context: AppContext | None = None,
    ) -> RetrievalEngine:
        """Construct a RetrievalEngine bound to ``repo_root`` indices."""
        cfg = settings or Settings()
        root = Path(repo_root).resolve()
        store = SQLiteStore(resolve_db_path(root, cfg))
        backend = resolve_vector_backend(cfg)
        vector_store: VectorSearchStore | None = None
        if backend == "pinecone":
            if not cfg.allow_cloud:
                raise RuntimeError(
                    "Pinecone vector backend requires --allow-cloud (or REPOINTEL_ALLOW_CLOUD=true)"
                    "; or pass --vector-backend faiss."
                )
            provider = (
                app_context.get_embedding_provider(cfg)
                if app_context is not None
                else create_embedding_provider(cfg)
            )
            ns = cfg.pinecone_namespace or default_repo_namespace(root)
            vector_store = PineconeVectorStore(store, provider, namespace=ns, settings=cfg)
        else:
            faiss_path = resolve_faiss_path(root, cfg)
            if faiss_path.is_file():
                provider = (
                    app_context.get_embedding_provider(cfg)
                    if app_context is not None
                    else create_embedding_provider(cfg)
                )
                vector_store = FaissVectorStore(store, provider, faiss_path)
        return cls(store=store, vector_store=vector_store, settings=cfg, reranker=reranker)

    def search_keyword(self, query: str, limit: int = 20) -> list[SearchHit]:
        """Run standalone SQLite FTS5 keyword search."""
        return self.store.search_fts(query, limit=limit)

    def search_semantic(self, query: str, limit: int = 20) -> list[SearchHit]:
        """Run standalone FAISS semantic vector search."""
        if self.vector_store is None:
            return []
        return self.vector_store.search(query, limit=limit)

    def search_structural(self, query: str, limit: int = 20) -> list[SearchHit]:
        """Run standalone query-identifier and file-path structural search."""
        return self.structural.search(query, limit=limit)

    def search(
        self,
        query: str,
        limit: int = 10,
        per_source_limit: int = 20,
        weights: dict[str, float] | None = None,
    ) -> list[SearchHit]:
        """Run keyword, semantic, and structural search and fuse via RRF (plus optional rerank)."""
        ranked_lists: dict[str, list[SearchHit]] = {
            "keyword": self.search_keyword(query, limit=per_source_limit),
            "structural": self.search_structural(query, limit=per_source_limit),
        }
        if self.vector_store is not None:
            ranked_lists["semantic"] = self.search_semantic(query, limit=per_source_limit)

        pool_limit = (
            max(limit * 2, per_source_limit)
            if (self.reranker or "test" not in query.lower())
            else limit
        )
        fused = reciprocal_rank_fusion(
            ranked_lists=ranked_lists,
            k=self.settings.rrf_k,
            weights=weights or {"structural": 1.3, "keyword": 1.25, "semantic": 0.9},
            limit=pool_limit,
        )

        if "test" not in query.lower() and fused:
            cat_by_path = {
                str(f["relative_path"]): str(f["category"])
                for f in self.store.get_all_files()
            }
            for hit in fused:
                if cat_by_path.get(hit.file_path) == "test":
                    hit.score = round(hit.score * 0.65, 6)
            fused.sort(key=lambda hit: (-hit.score, hit.file_path, hit.start_line))

        if self.reranker is not None and fused:
            return self.reranker.rerank(query, fused, top_n=limit)
        return fused[:limit]
