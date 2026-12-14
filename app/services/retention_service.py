"""Retention cleanup service for expired workspaces and app-DB records."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.config import Settings
from app.infra.jobs import JobRecord, JobStore
from app.infra.repos_db import RepositoryStore
from app.services.ingestion_service import IngestionService


class RetentionService:
    """Deletes repositories unused for longer than ``settings.retention_days``."""

    def __init__(
        self,
        *,
        settings: Settings,
        repo_store: RepositoryStore,
        job_store: JobStore,
        ingestion_service: IngestionService,
    ) -> None:
        self.settings = settings
        self.repo_store = repo_store
        self.job_store = job_store
        self.ingestion_service = ingestion_service

    def cleanup_expired_repositories(self, *, retention_days: int | None = None) -> int:
        """Delete expired unused repositories synchronously and return deleted count."""
        days = retention_days if retention_days is not None else self.settings.retention_days
        cutoff = (datetime.now(UTC) - timedelta(days=days)).isoformat()
        repos, _ = self.repo_store.list_repos(owner_id=None, limit=1000, offset=0)
        deleted = 0
        for repo in repos:
            if repo.last_used_at < cutoff and not self.job_store.has_active_repo_job(repo.id):
                job = JobRecord(
                    id=f"cleanup_{repo.id}",
                    type="delete",
                    repository_id=repo.id,
                    owner_id=repo.owner_id,
                    status="running",
                    progress=0,
                    stage="deleting",
                    payload={},
                    error_message=None,
                    attempts=1,
                    max_attempts=1,
                    locked_by="retention",
                    created_at=repo.created_at,
                    started_at=repo.created_at,
                    finished_at=None,
                    updated_at=repo.created_at,
                )
                self.ingestion_service.handle_delete_job(job)
                deleted += 1
        return deleted

    def handle_cleanup_job(self, job: JobRecord) -> None:
        days = int(job.payload.get("retention_days", self.settings.retention_days))
        self.cleanup_expired_repositories(retention_days=days)
