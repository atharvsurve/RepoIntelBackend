"""Optional local cross-encoder reranker (disabled unless enabled in Settings)."""

from __future__ import annotations

from typing import Protocol

from app.logging_config import get_logger
from app.models.retrieval import SearchHit

logger = get_logger("retrieval.reranker")


class Reranker(Protocol):
    """Interface for optional post-RRF reranking."""

    def rerank(self, query: str, hits: list[SearchHit], top_n: int = 10) -> list[SearchHit]:
        """Re-score and reorder ``hits`` for ``query``."""
        ...


class FastEmbedCrossEncoderReranker:
    """Local ONNX cross-encoder reranker powered by ``fastembed``."""

    def __init__(self, model_name: str = "Xenova/ms-marco-MiniLM-L-6-v2") -> None:
        self.model_name = model_name
        self._model: object | None = None

    def _get_model(self) -> object:
        if self._model is None:
            from fastembed.rerank.cross_encoder import TextCrossEncoder

            logger.info("Loading local cross-encoder reranker %s", self.model_name)
            self._model = TextCrossEncoder(model_name=self.model_name)
        return self._model

    def rerank(self, query: str, hits: list[SearchHit], top_n: int = 10) -> list[SearchHit]:
        """Re-score candidate hits with the cross-encoder."""
        if not hits:
            return []
        model = self._get_model()
        docs = [
            f"{h.file_path} {h.qualified_name or ''} {h.signature or ''}\n{h.snippet}".strip()
            for h in hits
        ]
        scores = list(model.rerank(query, docs))  # type: ignore[attr-defined]
        reranked: list[SearchHit] = []
        for hit, raw_score in zip(hits, scores, strict=True):
            s = round(float(raw_score), 6)
            scores_map = dict(hit.per_source_scores)
            scores_map["reranker"] = s
            reranked.append(
                hit.model_copy(
                    update={
                        "score": s,
                        "per_source_scores": scores_map,
                        "reasons": [*hit.reasons, f"Cross-encoder reranked ({self.model_name})"],
                    }
                )
            )
        reranked.sort(key=lambda h: (-h.score, h.file_path, h.start_line))
        return reranked[:top_n]
