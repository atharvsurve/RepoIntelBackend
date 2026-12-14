"""Job listing, status, and cooperative cancellation service."""

from __future__ import annotations

from app.infra.jobs import JobRecord, JobStore
from app.services.errors import ServiceForbiddenError, ServiceNotFoundError


class JobService:
    """Use-case service for inspecting and cancelling background jobs."""

    def __init__(self, job_store: JobStore) -> None:
        self.job_store = job_store

    def list_jobs(
        self,
        *,
        owner_id: str,
        is_admin: bool,
        repository_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[JobRecord], int]:
        return self.job_store.list_jobs(
            owner_id=None if is_admin else owner_id,
            repository_id=repository_id,
            status=status,
            limit=limit,
            offset=offset,
        )

    def get_job(self, job_id: str, owner_id: str, *, is_admin: bool) -> JobRecord:
        job = self.job_store.get(job_id)
        if job is None:
            raise ServiceNotFoundError(f"Job '{job_id}' not found.")
        if not is_admin and job.owner_id != owner_id:
            raise ServiceForbiddenError("You do not have access to this job.")
        return job

    def cancel_job(self, job_id: str, owner_id: str, *, is_admin: bool) -> JobRecord:
        self.get_job(job_id, owner_id, is_admin=is_admin)
        updated = self.job_store.request_cancel(job_id)
        if updated is None:
            raise ServiceNotFoundError(f"Job '{job_id}' not found.")
        return updated
