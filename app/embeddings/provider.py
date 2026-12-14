"""Pluggable local embedding providers with batching, retries, and model prefixes."""

from __future__ import annotations

import hashlib
import math
import re
import time
from typing import Protocol

import numpy as np

from app.config import Settings
from app.logging_config import get_logger
from app.storage.fts import split_identifier

logger = get_logger("embeddings.provider")


class EmbeddingProvider(Protocol):
    """Interface for local or pluggable text embedding backends."""

    model_name: str
    model_version: str
    dimensions: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of document texts into L2-normalized float vectors."""
        ...

    def embed_query(self, text: str) -> list[float]:
        """Embed a single search query into an L2-normalized float vector."""
        ...


def resolve_model_prefixes(model_name: str) -> tuple[str, str]:
    """Return ``(document_prefix, query_prefix)`` required by specific embedding models."""
    lowered = model_name.lower()
    if "nomic" in lowered:
        return ("search_document: ", "search_query: ")
    if "e5" in lowered:
        return ("passage: ", "query: ")
    if "bge" in lowered:
        return ("", "Represent this sentence for searching relevant passages: ")
    return ("", "")


def _l2_normalize(vec: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(vec))
    if norm > 0.0:
        return (vec / norm).astype(np.float32)
    return vec.astype(np.float32)


class FastEmbedProvider:
    """Local ONNX embedding provider powered by ``fastembed`` (offline after first download)."""

    def __init__(
        self,
        model_name: str = "BAAI/bge-small-en-v1.5",
        model_version: str = "fastembed-1",
        batch_size: int = 32,
        max_retries: int = 2,
    ) -> None:
        self.model_name = model_name
        self.model_version = model_version
        self.batch_size = batch_size
        self.max_retries = max_retries
        self._doc_prefix, self._query_prefix = resolve_model_prefixes(model_name)
        self._model: object | None = None
        self.dimensions = 384

    def _get_model(self) -> object:
        if self._model is None:
            try:
                from fastembed import TextEmbedding
            except ImportError as exc:
                raise RuntimeError(
                    "fastembed is not installed; install fastembed or set embedding_provider='hash'"
                ) from exc
            t0 = time.perf_counter()
            logger.info("Loading local fastembed model %s", self.model_name)
            model = TextEmbedding(model_name=self.model_name)
            # Probe embedding dimension once
            probe = next(iter(model.embed(["dimension probe"])))
            self.dimensions = int(len(probe))
            self._model = model
            logger.info(
                "Loaded local fastembed model %s in %.2fs",
                self.model_name,
                time.perf_counter() - t0,
            )
        return self._model

    def _embed_with_retries(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._get_model()
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                out: list[list[float]] = []
                for start in range(0, len(texts), self.batch_size):
                    batch = texts[start : start + self.batch_size]
                    embeddings = model.embed(batch)  # type: ignore[attr-defined]
                    for vec in embeddings:
                        arr = _l2_normalize(np.asarray(vec, dtype=np.float32))
                        out.append(arr.tolist())
                return out
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                if attempt < self.max_retries:
                    delay = 0.5 * (2**attempt)
                    logger.warning(
                        "Embedding batch failed (attempt %d/%d): %s; retrying in %.1fs",
                        attempt + 1,
                        self.max_retries + 1,
                        exc,
                        delay,
                    )
                    time.sleep(delay)
        raise RuntimeError(f"Embedding failed after {self.max_retries + 1} attempts: {last_exc}")

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        prefixed = [f"{self._doc_prefix}{t}" for t in texts]
        return self._embed_with_retries(prefixed)

    def embed_query(self, text: str) -> list[float]:
        prefixed = f"{self._query_prefix}{text}"
        return self._embed_with_retries([prefixed])[0]


class HashEmbeddingProvider:
    """Zero-network deterministic feature-hashing embedding provider for offline testing."""

    def __init__(self, dimensions: int = 384) -> None:
        self.model_name = "local-hash-ngram"
        self.model_version = "v1"
        self.dimensions = dimensions

    def _encode(self, text: str) -> list[float]:
        vec = np.zeros(self.dimensions, dtype=np.float32)
        split = split_identifier(text)
        raw_tokens = re.findall(r"[A-Za-z0-9_]+", text.lower())
        tokens = raw_tokens + split.split()

        if not tokens:
            return vec.tolist()

        counts: dict[str, int] = {}
        for tok in tokens:
            counts[tok] = counts.get(tok, 0) + 1
            if len(tok) >= 4:
                for i in range(len(tok) - 2):
                    gram = f"~{tok[i : i + 3]}"
                    counts[gram] = counts.get(gram, 0) + 1

        for feat, cnt in counts.items():
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dimensions
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            weight = (1.0 + math.log(cnt)) * (0.5 if feat.startswith("~") else 1.5)
            vec[idx] += sign * weight

        return _l2_normalize(vec).tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._encode(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._encode(text)


def create_embedding_provider(settings: Settings) -> EmbeddingProvider:
    """Instantiate the configured EmbeddingProvider."""
    if settings.embedding_provider == "hash":
        return HashEmbeddingProvider()
    return FastEmbedProvider(
        model_name=settings.embedding_model,
        batch_size=settings.embedding_batch_size,
        max_retries=settings.embedding_max_retries,
    )
