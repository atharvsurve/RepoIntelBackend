"""Embedding providers, SQLite embedding cache, and FAISS flat vector index."""

from app.embeddings.pinecone_store import PineconeVectorStore, default_repo_namespace
from app.embeddings.provider import (
    EmbeddingProvider,
    FastEmbedProvider,
    HashEmbeddingProvider,
    create_embedding_provider,
)
from app.embeddings.vector_store import (
    FaissVectorStore,
    populate_embedding_cache,
    rebuild_faiss_index,
    sync_embeddings_and_faiss,
    upsert_chunks_for_files,
)

__all__ = [
    "EmbeddingProvider",
    "FaissVectorStore",
    "FastEmbedProvider",
    "HashEmbeddingProvider",
    "PineconeVectorStore",
    "create_embedding_provider",
    "default_repo_namespace",
    "populate_embedding_cache",
    "rebuild_faiss_index",
    "sync_embeddings_and_faiss",
    "upsert_chunks_for_files",
]
