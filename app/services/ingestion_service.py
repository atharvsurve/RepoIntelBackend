"""Ingestion, reindexing, and deletion job execution service."""

from __future__ import annotations

import shutil
import threading
from pathlib import Path
from typing import Any

from app.config import Settings
from app.embeddings import (
    PineconeVectorStore,
    create_embedding_provider,
    default_repo_namespace,
)
from app.infra.archive import ArchiveSecurityError, safe_extract_zip
from app.infra.git_client import GitClient, GitSecurityError
from app.infra.jobs import JobRecord, JobStore
from app.infra.repos_db import RepositoryStore
from app.infra.storage import WorkspaceStorage
from app.runtime import AppContext
from app.storage.pipeline import (
    IndexCancelledError,
    index_repository_incremental,
    resolve_db_path,
    resolve_vector_backend,
)
from app.storage.sqlite_store import SQLiteStore


class IngestionService:
    """Executes background ingest, reindex, and delete jobs with progress & cancel."""

    def __init__(
        self,
        *,
        settings: Settings,
        storage: WorkspaceStorage,
        repo_store: RepositoryStore,
        job_store: JobStore,
        git_client: GitClient,
        app_context: AppContext,
    ) -> None:
        self.settings = settings
        self.storage = storage
        self.repo_store = repo_store
        self.job_store = job_store
        self.git_client = git_client
        self.app_context = app_context
        self._ephemeral_tokens: dict[str, str] = {}
        self._lock = threading.Lock()

    def stash_ephemeral_token(self, job_id: str, token: str) -> None:
        """Store a single-use Git token in memory only (never persisted to SQLite)."""
        with self._lock:
            self._ephemeral_tokens[job_id] = token

    def _pop_ephemeral_token(self, job_id: str) -> str | None:
        with self._lock:
            return self._ephemeral_tokens.pop(job_id, None)

    def _build_repo_stats(
        self,
        repo_cfg: Settings,
        source_dir: Path,
        skipped_count: int,
    ) -> dict[str, Any]:
        store = SQLiteStore(resolve_db_path(source_dir, repo_cfg))
        stats = store.get_stats()
        langs: dict[str, int] = {}
        for row in store.get_all_files():
            lang = str(row["language"])
            langs[lang] = langs.get(lang, 0) + 1
        return {
            "files": int(stats.get("files") or 0),
            "symbols": int(stats.get("symbols") or 0),
            "chunks": int(stats.get("chunks") or 0),
            "languages": langs,
            "skipped_sensitive": skipped_count,
        }

    def handle_ingest_job(self, job: JobRecord) -> None:
        """Clone/extract source into workspace, index it, and mark repository ready."""
        repo_id = job.repository_id
        if not repo_id:
            raise ValueError("Ingest job missing repository_id.")
        repo = self.repo_store.get(repo_id)
        if repo is None:
            return

        token = self._pop_ephemeral_token(job.id)
        wp = self.storage.ensure_workspace(repo_id)
        repo_cfg = self.storage.repo_settings(self.settings, repo_id)

        def _cancel() -> bool:
            return self.job_store.is_cancel_requested(job.id)

        def _progress(pct: int, stage: str) -> None:
            self.job_store.update_progress(job.id, pct, stage)

        commit_sha: str | None = None
        branch: str | None = repo.ref
        raw_zip = job.payload.get("zip_path")
        zip_tmp = Path(str(raw_zip)) if raw_zip else None

        try:
            if repo.source_type == "git":
                self.repo_store.update_status(repo_id, "cloning")
                _progress(5, "cloning")
                url = str(job.payload.get("source_url") or repo.source_url or "")
                res = self.git_client.clone(
                    url,
                    wp.source,
                    ref=repo.ref,
                    token=token,
                    cancel_check=_cancel,
                )
                commit_sha = res.commit_sha
                branch = res.branch
            elif repo.source_type == "upload":
                self.repo_store.update_status(repo_id, "indexing")
                _progress(10, "extracting")
                if zip_tmp is None or not zip_tmp.is_file():
                    raise ArchiveSecurityError("Uploaded ZIP file is missing.")
                safe_extract_zip(
                    zip_tmp,
                    wp.source,
                    max_files=self.settings.zip_max_files,
                    max_uncompressed_bytes=self.settings.zip_max_uncompressed_bytes,
                    max_ratio=self.settings.zip_max_compression_ratio,
                )
            elif repo.source_type == "local":
                local_src = Path(str(job.payload.get("local_path", "")))
                if not local_src.is_dir():
                    raise ValueError("Local repository directory does not exist.")
                shutil.copytree(local_src, wp.source, dirs_exist_ok=True)
            else:
                raise ValueError(f"Unsupported source_type '{repo.source_type}'.")

            if _cancel():
                raise IndexCancelledError("Ingest cancelled before indexing.")

            self.repo_store.update_status(repo_id, "indexing", commit_sha=commit_sha, ref=branch)
            scan_res, _rep, _raw = index_repository_incremental(
                wp.source,
                repo_cfg,
                build_vectors=True,
                force_full=True,
                app_context=self.app_context,
                progress_callback=_progress,
                cancel_check=_cancel,
            )
            stats = self._build_repo_stats(repo_cfg, wp.source, len(scan_res.skipped))
            self.storage.write_metadata(
                repo_id,
                {
                    "repository_id": repo_id,
                    "source_type": repo.source_type,
                    "commit_sha": commit_sha,
                    "ref": branch,
                },
            )
            self.repo_store.update_status(
                repo_id, "ready", commit_sha=commit_sha, ref=branch, stats=stats
            )
        except (GitSecurityError, ArchiveSecurityError, IndexCancelledError, Exception) as exc:
            self.storage.delete_workspace(repo_id)
            safe_msg = str(exc)
            if token:
                safe_msg = safe_msg.replace(token, "[REDACTED]")
            self.repo_store.update_status(repo_id, "failed", error_message=safe_msg[:300])
            raise
        finally:
            if zip_tmp is not None and zip_tmp.exists():
                zip_tmp.unlink(missing_ok=True)

    def handle_reindex_job(self, job: JobRecord) -> None:
        """Run incremental or full reindex on an existing ready repository."""
        repo_id = job.repository_id
        if not repo_id:
            raise ValueError("Reindex job missing repository_id.")
        repo = self.repo_store.get(repo_id)
        if repo is None:
            return
        wp = self.storage.paths(repo_id)
        repo_cfg = self.storage.repo_settings(self.settings, repo_id)
        force_full = bool(job.payload.get("full", False))

        self.repo_store.update_status(repo_id, "indexing")
        try:
            scan_res, _rep, _raw = index_repository_incremental(
                wp.source,
                repo_cfg,
                build_vectors=True,
                force_full=force_full,
                app_context=self.app_context,
                progress_callback=lambda pct, st: self.job_store.update_progress(job.id, pct, st),
                cancel_check=lambda: self.job_store.is_cancel_requested(job.id),
            )
            stats = self._build_repo_stats(repo_cfg, wp.source, len(scan_res.skipped))
            self.repo_store.update_status(repo_id, "ready", stats=stats)
        except Exception as exc:
            self.repo_store.update_status(repo_id, "failed", error_message=str(exc)[:300])
            raise

    def handle_delete_job(self, job: JobRecord) -> None:
        """Remove workspace files, SQLite/FAISS/checkpoints, Pinecone namespace, and DB row."""
        repo_id = job.repository_id
        if not repo_id:
            return
        wp = self.storage.paths(repo_id)
        repo_cfg = self.storage.repo_settings(self.settings, repo_id)
        self.job_store.update_progress(job.id, 30, "deleting_vectors")

        if resolve_vector_backend(repo_cfg) == "pinecone" and repo_cfg.allow_cloud:
            try:
                store = SQLiteStore(resolve_db_path(wp.source, repo_cfg))
                prov = create_embedding_provider(repo_cfg)
                ns = repo_cfg.pinecone_namespace or default_repo_namespace(wp.source)
                PineconeVectorStore(store, prov, namespace=ns, settings=repo_cfg).delete_namespace()
            except Exception:  # noqa: BLE001
                pass

        self.job_store.update_progress(job.id, 70, "deleting_workspace")
        self.storage.delete_workspace(repo_id)
        self.repo_store.delete(repo_id)
