"""Repository management, browsing, symbol, relation, and graph service."""

from __future__ import annotations

import tempfile
import uuid
from pathlib import Path
from typing import Any, BinaryIO

from app.config import Settings
from app.graph import (
    build_dependency_graph,
    expand_from_seeds,
    generate_repo_map,
    trace_symbol,
)
from app.infra.git_client import GitSecurityError, strip_url_credentials, validate_git_url
from app.infra.jobs import JobRecord, JobStore
from app.infra.repos_db import RepositoryRecord, RepositoryStore
from app.infra.storage import WorkspaceStorage
from app.models.parsing import RelationshipType
from app.models.retrieval import SearchHit
from app.services.errors import (
    ServiceConflictError,
    ServiceForbiddenError,
    ServiceNotFoundError,
    ServiceValidationError,
)
from app.services.ingestion_service import IngestionService
from app.storage.pipeline import resolve_db_path
from app.storage.sqlite_store import SQLiteStore
from app.tools.sandbox import ToolSecurityError, safe_read_lines


class RepositoryService:
    """Use-case service for repository lifecycle and code browsing."""

    def __init__(
        self,
        *,
        settings: Settings,
        storage: WorkspaceStorage,
        repo_store: RepositoryStore,
        job_store: JobStore,
        ingestion_service: IngestionService,
    ) -> None:
        self.settings = settings
        self.storage = storage
        self.repo_store = repo_store
        self.job_store = job_store
        self.ingestion_service = ingestion_service

    def require_owned_repo(
        self,
        repo_id: str,
        owner_id: str,
        *,
        is_admin: bool = False,
        require_ready: bool = False,
    ) -> RepositoryRecord:
        repo = self.repo_store.get(repo_id)
        if repo is None:
            raise ServiceNotFoundError(f"Repository '{repo_id}' not found.")
        if not is_admin and repo.owner_id != owner_id:
            raise ServiceForbiddenError("You do not have access to this repository.")
        if require_ready and repo.status != "ready":
            raise ServiceConflictError(
                f"Repository '{repo_id}' is in status '{repo.status}', not 'ready'.",
                code="repository_not_ready",
            )
        return repo

    def _open_repo_store(self, repo_id: str) -> tuple[Path, SQLiteStore]:
        wp = self.storage.paths(repo_id)
        cfg = self.storage.repo_settings(self.settings, repo_id)
        return wp.source, SQLiteStore(resolve_db_path(wp.source, cfg))

    def create_from_git(
        self,
        *,
        owner_id: str,
        url: str,
        ref: str | None = None,
        token: str | None = None,
        name: str | None = None,
    ) -> tuple[RepositoryRecord, JobRecord]:
        try:
            validate_git_url(url, allowed_hosts=self.settings.git_allowed_hosts)
        except GitSecurityError as exc:
            raise ServiceValidationError(str(exc), code="bad_request") from exc

        clean_url = strip_url_credentials(url)
        inferred_name = name or Path(clean_url.rstrip("/")).stem or "repository"
        repo = self.repo_store.create(
            owner_id=owner_id,
            name=inferred_name,
            source_type="git",
            source_url=clean_url,
            ref=ref,
            status="queued",
        )
        job = self.job_store.enqueue(
            job_type="ingest",
            owner_id=owner_id,
            repository_id=repo.id,
            payload={"source_url": clean_url},
        )
        if token:
            self.ingestion_service.stash_ephemeral_token(job.id, token)
        return repo, job

    def create_from_upload(
        self,
        *,
        owner_id: str,
        filename: str,
        stream: BinaryIO,
        name: str | None = None,
    ) -> tuple[RepositoryRecord, JobRecord]:
        uploads_dir = self.storage.storage_root / "uploads"
        uploads_dir.mkdir(parents=True, exist_ok=True)
        tmp_zip = uploads_dir / f"up_{uuid.uuid4().hex[:12]}.zip"
        total = 0
        max_bytes = self.settings.max_request_body_bytes
        try:
            with tmp_zip.open("wb") as out:
                while chunk := stream.read(65536):
                    total += len(chunk)
                    if total > max_bytes:
                        raise ServiceValidationError(
                            f"Uploaded ZIP exceeds {max_bytes} bytes.",
                            code="payload_too_large",
                        )
                    out.write(chunk)
        except Exception:
            tmp_zip.unlink(missing_ok=True)
            raise

        inferred_name = name or Path(filename or "archive.zip").stem or "repository"
        repo = self.repo_store.create(
            owner_id=owner_id,
            name=inferred_name,
            source_type="upload",
            status="queued",
        )
        job = self.job_store.enqueue(
            job_type="ingest",
            owner_id=owner_id,
            repository_id=repo.id,
            payload={"zip_path": str(tmp_zip)},
        )
        return repo, job

    def list_repositories(
        self,
        *,
        owner_id: str,
        is_admin: bool,
        status: str | None,
        limit: int,
        offset: int,
    ) -> tuple[list[RepositoryRecord], int]:
        return self.repo_store.list_repos(
            owner_id=None if is_admin else owner_id,
            status=status,
            limit=limit,
            offset=offset,
        )

    def get_repository(self, repo_id: str, owner_id: str, *, is_admin: bool) -> RepositoryRecord:
        return self.require_owned_repo(repo_id, owner_id, is_admin=is_admin)

    def delete_repository(self, repo_id: str, owner_id: str, *, is_admin: bool) -> JobRecord:
        self.require_owned_repo(repo_id, owner_id, is_admin=is_admin)
        if self.job_store.has_active_repo_job(repo_id):
            raise ServiceConflictError(
                f"Repository '{repo_id}' already has an active job.",
                code="repository_job_conflict",
            )
        self.repo_store.update_status(repo_id, "deleting")
        return self.job_store.enqueue(
            job_type="delete",
            owner_id=owner_id,
            repository_id=repo_id,
        )

    def reindex_repository(
        self,
        repo_id: str,
        owner_id: str,
        *,
        is_admin: bool,
        full: bool = False,
    ) -> JobRecord:
        self.require_owned_repo(repo_id, owner_id, is_admin=is_admin)
        if self.job_store.has_active_repo_job(repo_id):
            raise ServiceConflictError(
                f"Repository '{repo_id}' already has an active ingest/reindex/delete job.",
                code="repository_job_conflict",
            )
        return self.job_store.enqueue(
            job_type="reindex",
            owner_id=owner_id,
            repository_id=repo_id,
            payload={"full": full},
        )

    def list_files(
        self,
        repo_id: str,
        owner_id: str,
        *,
        is_admin: bool,
        language: str | None = None,
        category: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        self.require_owned_repo(repo_id, owner_id, is_admin=is_admin, require_ready=True)
        _, store = self._open_repo_store(repo_id)
        rows = store.get_all_files()
        filtered = [
            {
                "relative_path": str(r["relative_path"]),
                "language": str(r["language"]),
                "category": str(r["category"]),
                "size_bytes": int(str(r["size_bytes"] or 0)),
                "has_syntax_errors": bool(r["has_syntax_errors"]),
            }
            for r in rows
            if (language is None or str(r["language"]) == language)
            and (category is None or str(r["category"]) == category)
        ]
        return filtered[offset : offset + limit], len(filtered)

    def get_file_content(
        self,
        repo_id: str,
        owner_id: str,
        *,
        is_admin: bool,
        path: str,
        start_line: int = 1,
        end_line: int | None = None,
    ) -> dict[str, Any]:
        self.require_owned_repo(repo_id, owner_id, is_admin=is_admin, require_ready=True)
        norm_parts = path.replace("\\", "/").split("/")
        if ".." in norm_parts or path.startswith("/") or (len(path) >= 2 and path[1] == ":"):
            raise ServiceForbiddenError(f"blocked: path '{path}' escapes repository root")
        src_root, _ = self._open_repo_store(repo_id)
        max_lines = self.settings.tool_max_lines
        effective_end = end_line if end_line is not None else start_line + max_lines - 1
        effective_end = min(effective_end, start_line + max_lines - 1)
        try:
            rel_path, s_line, e_line, content = safe_read_lines(
                src_root, path, max(1, start_line), max(1, effective_end)
            )
        except ToolSecurityError as exc:
            msg = str(exc)
            if "not found" in msg.lower():
                raise ServiceNotFoundError(msg) from exc
            raise ServiceForbiddenError(msg) from exc

        # Cap raw bytes for safety
        encoded = content.encode("utf-8")
        if len(encoded) > 32768:
            content = encoded[:32768].decode("utf-8", errors="ignore")
        return {
            "path": rel_path,
            "start_line": s_line,
            "end_line": e_line,
            "content": content,
        }

    def get_repo_map(
        self,
        repo_id: str,
        owner_id: str,
        *,
        is_admin: bool,
        token_budget: int | None = None,
    ) -> dict[str, Any]:
        self.require_owned_repo(repo_id, owner_id, is_admin=is_admin, require_ready=True)
        _, store = self._open_repo_store(repo_id)
        graph = build_dependency_graph(store, persist_resolutions=False)
        budget = min(token_budget or self.settings.repo_map_token_budget, 4000)
        text = generate_repo_map(
            store,
            graph,
            token_budget=budget,
            include_tests=self.settings.include_tests_in_rank,
        )
        return {"repository_id": repo_id, "token_budget": budget, "repo_map": text}

    def list_symbols(
        self,
        repo_id: str,
        owner_id: str,
        *,
        is_admin: bool,
        q: str | None = None,
        language: str | None = None,
        symbol_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        self.require_owned_repo(repo_id, owner_id, is_admin=is_admin, require_ready=True)
        _, store = self._open_repo_store(repo_id)
        q_low = q.lower() if q else None
        syms = [
            {
                "id": s.id,
                "name": s.name,
                "qualified_name": s.qualified_name,
                "symbol_type": s.symbol_type.value,
                "language": s.language.value,
                "file_path": s.file_path,
                "start_line": s.start_line,
                "end_line": s.end_line,
                "signature": s.signature,
            }
            for s in store.get_all_symbols()
            if (language is None or s.language.value == language)
            and (symbol_type is None or s.symbol_type.value == symbol_type)
            and (
                q_low is None
                or q_low in s.qualified_name.lower()
                or q_low in s.file_path.lower()
            )
        ]
        return syms[offset : offset + limit], len(syms)

    def get_symbol(
        self, repo_id: str, symbol_id: str, owner_id: str, *, is_admin: bool
    ) -> dict[str, Any]:
        self.require_owned_repo(repo_id, owner_id, is_admin=is_admin, require_ready=True)
        _, store = self._open_repo_store(repo_id)
        for s in store.get_all_symbols():
            if s.id == symbol_id:
                return {
                    "id": s.id,
                    "name": s.name,
                    "qualified_name": s.qualified_name,
                    "symbol_type": s.symbol_type.value,
                    "language": s.language.value,
                    "file_path": s.file_path,
                    "start_line": s.start_line,
                    "end_line": s.end_line,
                    "signature": s.signature,
                    "docstring": s.docstring,
                }
        raise ServiceNotFoundError(f"Symbol '{symbol_id}' not found.")

    def get_symbol_relations(
        self,
        repo_id: str,
        symbol_id: str,
        owner_id: str,
        *,
        is_admin: bool,
        direction: str = "both",
        hops: int = 1,
        min_confidence: float = 0.0,
    ) -> dict[str, Any]:
        self.require_owned_repo(repo_id, owner_id, is_admin=is_admin, require_ready=True)
        _, store = self._open_repo_store(repo_id)
        target = next((s for s in store.get_all_symbols() if s.id == symbol_id), None)
        if target is None:
            raise ServiceNotFoundError(f"Symbol '{symbol_id}' not found.")
        graph = build_dependency_graph(store, persist_resolutions=False)
        if hops <= 1:
            traced = trace_symbol(graph, store, target.qualified_name)
            return {
                "symbol_id": symbol_id,
                "qualified_name": target.qualified_name,
                "relations": traced,
            }

        seed = SearchHit(
            entry_id=target.id,
            entry_type="symbol",
            symbol_id=target.id,
            file_path=target.file_path,
            start_line=target.start_line,
            end_line=target.end_line,
            qualified_name=target.qualified_name,
            symbol_type=target.symbol_type.value,
            score=1.0,
            source="graph_seed",
        )
        expanded = expand_from_seeds(
            graph,
            [seed],
            max_hops=min(hops, 2),
            min_confidence=min_confidence,
        )
        return {
            "symbol_id": symbol_id,
            "qualified_name": target.qualified_name,
            "relations": [
                {
                    "symbol_id": h.symbol_id,
                    "qualified_name": h.qualified_name,
                    "file_path": h.file_path,
                    "score": h.score,
                    "reasons": h.reasons,
                }
                for h in expanded
            ],
        }

    def get_graph(
        self,
        repo_id: str,
        owner_id: str,
        *,
        is_admin: bool,
        file_prefix: str | None = None,
        relationship_type: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        self.require_owned_repo(repo_id, owner_id, is_admin=is_admin, require_ready=True)
        if file_prefix is None and relationship_type is None:
            raise ServiceValidationError(
                "At least one filter (`file_prefix` or `relationship_type`) is required."
            )
        _, store = self._open_repo_store(repo_id)
        graph = build_dependency_graph(store, persist_resolutions=False)
        capped = min(limit, 200)
        nodes: list[dict[str, Any]] = []
        node_ids: set[str] = set()
        for nid, attrs in graph.nodes(data=True):
            fpath = str(attrs.get("file_path", ""))
            if file_prefix and not fpath.startswith(file_prefix):
                continue
            nodes.append(
                {
                    "id": str(nid),
                    "qualified_name": attrs.get("qualified_name", str(nid)),
                    "file_path": fpath,
                    "node_type": attrs.get("node_type", ""),
                }
            )
            node_ids.add(str(nid))
            if len(nodes) >= capped:
                break

        edges: list[dict[str, Any]] = []
        for u, v, attrs in graph.edges(data=True):
            if str(u) not in node_ids and str(v) not in node_ids:
                continue
            rtype = attrs.get("relationship_type")
            rtype_val = rtype.value if isinstance(rtype, RelationshipType) else str(rtype or "")
            if relationship_type and rtype_val != relationship_type:
                continue
            edges.append(
                {
                    "source": str(u),
                    "target": str(v),
                    "relationship_type": rtype_val,
                    "confidence": float(attrs.get("confidence", 0.0)),
                }
            )
            if len(edges) >= capped * 2:
                break
        return {"nodes": nodes, "edges": edges}

    @staticmethod
    def inspect_local_repo(repo_root: Path, settings: Settings) -> dict[str, Any]:
        """CLI helper returning stats, graph counts, and repo map for a local repo."""
        store = SQLiteStore(resolve_db_path(repo_root, settings))
        graph = build_dependency_graph(store, persist_resolutions=False)
        repo_map = generate_repo_map(
            store,
            graph,
            token_budget=settings.repo_map_token_budget,
            include_tests=settings.include_tests_in_rank,
        )
        return {
            "stats": store.get_stats(),
            "graph_nodes": graph.number_of_nodes(),
            "graph_edges": graph.number_of_edges(),
            "repo_map": repo_map,
        }


# Re-export tempfile for upload cleanup clarity if needed
_ = tempfile
