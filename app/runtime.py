"""Process-scoped runtime context caching expensive providers and one-time warnings.

Prevents duplicate embedding model loading, duplicate LLM client creation, and
repeated console warnings during a single CLI command or evaluation run.
"""

from __future__ import annotations

import sys
import time
from typing import TYPE_CHECKING, Any

from app.config import Settings
from app.logging_config import get_logger
from app.models.context import ContextPackage

if TYPE_CHECKING:
    from app.embeddings.provider import EmbeddingProvider

logger = get_logger("runtime")


class AppContext:
    """Reusable per-run/process cache for embedding providers, LLMs, and cloud warnings."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings()
        self._embedding_providers: dict[tuple[str, str, int], EmbeddingProvider] = {}
        self._llm_clients: dict[tuple[str, str, bool], Any] = {}
        self._warned_tags: set[str] = set()
        self.last_context_package: ContextPackage | None = None

    def get_embedding_provider(self, settings: Settings | None = None) -> EmbeddingProvider:
        """Return a cached EmbeddingProvider for ``settings``, constructing it once."""
        cfg = settings or self.settings
        key = (cfg.embedding_provider, cfg.embedding_model, cfg.embedding_batch_size)
        cached = self._embedding_providers.get(key)
        if cached is not None:
            return cached
        t0 = time.perf_counter()
        from app.embeddings import provider as _provider_mod

        provider = _provider_mod.create_embedding_provider(cfg)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        logger.info(
            "Initialized embedding provider %s (%s) in %.1fms",
            cfg.embedding_provider,
            cfg.embedding_model,
            elapsed_ms,
        )
        self._embedding_providers[key] = provider
        return provider

    def get_llm_client(self, key: tuple[str, str, bool], factory: Any) -> Any:
        """Return a cached LLMClient matching ``key`` or build once via ``factory``."""
        if key not in self._llm_clients:
            self._llm_clients[key] = factory()
        return self._llm_clients[key]

    def warn_once(self, tag: str, message: str) -> None:
        """Print a warning message to stderr at most once per AppContext."""
        if tag in self._warned_tags:
            return
        self._warned_tags.add(tag)
        print(f"WARNING: {message}", file=sys.stderr)


_PROCESS_WARNED: set[str] = set()


def warn_cloud_once(tag: str, message: str) -> None:
    """Emit a cloud/privacy warning once per process to stderr."""
    if tag in _PROCESS_WARNED:
        return
    _PROCESS_WARNED.add(tag)
    print(f"WARNING: {message}", file=sys.stderr)


def clear_warning_cache() -> None:
    """Reset process-wide one-time warning cache (intended for unit tests)."""
    _PROCESS_WARNED.clear()
