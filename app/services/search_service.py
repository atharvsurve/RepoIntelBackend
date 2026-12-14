"""Hybrid search and token-budgeted ContextPackage assembly service."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.config import Settings
from app.context import ContextAssembler
from app.infra.repos_db import RepositoryStore
from app.infra.storage import WorkspaceStorage
from app.models.retrieval import SearchHit
from app.retrieval import RetrievalEngine
from app.runtime import AppContext
from app.services.errors import (
    ServiceConflictError,
    ServiceForbiddenError,
    ServiceNotFoundError,
)


class SearchService:
    """Shared search and context assembly service for API and CLI."""

    def __init__(
        self,
        *,
        settings: Settings,
        storage: WorkspaceStorage,
        repo_store: RepositoryStore,
        app_context: AppContext,
    ) -> None:
        self.settings = settings
        self.storage = storage
        self.repo_store = repo_store
        self.app_context = app_context

    def _resolve_workspace_repo(
        self, repo_id: str, owner_id: str, *, is_admin: bool
    ) -> tuple[Path, Settings]:
        repo = self.repo_store.get(repo_id)
        if repo is None:
            raise ServiceNotFoundError(f"Repository '{repo_id}' not found.")
        if not is_admin and repo.owner_id != owner_id:
            raise ServiceForbiddenError("You do not have access to this repository.")
        if repo.status != "ready":
            raise ServiceConflictError(
                f"Repository '{repo_id}' is in status '{repo.status}', not 'ready'.",
                code="repository_not_ready",
            )
        self.repo_store.touch_last_used(repo_id)
        wp = self.storage.paths(repo_id)
        return wp.source, self.storage.repo_settings(self.settings, repo_id)

    def search_repo(
        self,
        repo_id: str,
        owner_id: str,
        *,
        is_admin: bool,
        query: str,
        mode: str = "rrf",
        limit: int = 10,
        language: str | None = None,
        file_prefix: str | None = None,
    ) -> list[dict[str, Any]]:
        src_root, repo_cfg = self._resolve_workspace_repo(repo_id, owner_id, is_admin=is_admin)
        return self.search_path(
            src_root,
            repo_cfg,
            self.app_context,
            query=query,
            mode=mode,
            limit=limit,
            language=language,
            file_prefix=file_prefix,
        )

    @staticmethod
    def search_path(
        repo_root: Path,
        settings: Settings,
        app_context: AppContext | None,
        *,
        query: str,
        mode: str = "rrf",
        limit: int = 10,
        language: str | None = None,
        file_prefix: str | None = None,
    ) -> list[dict[str, Any]]:
        eng = RetrievalEngine.from_repo(repo_root, settings, app_context=app_context)
        lookup: dict[str, Callable[[str, int], list[SearchHit]]] = {
            "keyword": eng.search_keyword,
            "semantic": eng.search_semantic,
            "structural": eng.search_structural,
            "rrf": eng.search,
        }
        fn = lookup[mode]
        raw_hits = fn(query, limit * 2 if (language or file_prefix) else limit)
        out: list[dict[str, Any]] = []
        for h in raw_hits:
            if file_prefix and not h.file_path.startswith(file_prefix):
                continue
            hit_lang = getattr(h, "language", None)
            lang_val = getattr(hit_lang, "value", hit_lang)
            if language and hit_lang is not None and lang_val != language:
                continue
            out.append(
                {
                    "file_path": h.file_path,
                    "start_line": h.start_line,
                    "end_line": h.end_line,
                    "qualified_name": h.qualified_name,
                    "symbol_type": h.symbol_type,
                    "score": h.score,
                    "source": h.source,
                    "signature": h.signature,
                    "snippet": h.snippet,
                    "reasons": h.reasons,
                }
            )
            if len(out) >= limit:
                break
        return out

    def build_context_repo(
        self,
        repo_id: str,
        owner_id: str,
        *,
        is_admin: bool,
        query: str,
        token_budget: int | None = None,
    ) -> dict[str, Any]:
        src_root, repo_cfg = self._resolve_workspace_repo(repo_id, owner_id, is_admin=is_admin)
        capped = min(token_budget or repo_cfg.context_token_budget, 12_000)
        pkg = ContextAssembler(repo_cfg, app_context=self.app_context).assemble(
            src_root, query, total_budget=capped
        )
        data = pkg.model_dump()
        data["query"] = data.get("user_query", query)
        return data
