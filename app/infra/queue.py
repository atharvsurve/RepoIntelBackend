"""Background job queue abstraction supporting SQLite (single-node) and Redis seams."""

from __future__ import annotations

from typing import Any, Protocol

from app.infra.jobs import JobRecord, JobStore


class JobQueue(Protocol):
    """Queue interface decoupled from the underlying broker."""

    def enqueue(
        self,
        *,
        job_type: str,
        owner_id: str,
        repository_id: str | None,
        payload: dict[str, Any] | None = None,
    ) -> JobRecord:
        ...


class SQLiteJobQueue:
    """Default SQLite-backed job queue wrapping ``JobStore``."""

    def __init__(self, store: JobStore) -> None:
        self.store = store

    def enqueue(
        self,
        *,
        job_type: str,
        owner_id: str,
        repository_id: str | None,
        payload: dict[str, Any] | None = None,
    ) -> JobRecord:
        return self.store.enqueue(
            job_type=job_type,
            owner_id=owner_id,
            repository_id=repository_id,
            payload=payload,
        )
