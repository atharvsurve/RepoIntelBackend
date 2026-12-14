"""SQLite-backed job queue, atomic job claiming, and bounded worker pool."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

from app.infra.db import AppDatabase, utc_now_iso
from app.logging_config import get_logger

logger = get_logger("infra.jobs")


@dataclass(frozen=True)
class JobRecord:
    """Row representation from the ``jobs`` table."""

    id: str
    type: str
    repository_id: str | None
    owner_id: str
    status: str
    progress: int
    stage: str
    payload: dict[str, Any]
    error_message: str | None
    attempts: int
    max_attempts: int
    locked_by: str | None
    created_at: str
    started_at: str | None
    finished_at: str | None
    updated_at: str


def _row_to_job(row: sqlite3.Row) -> JobRecord:
    return JobRecord(
        id=str(row["id"]),
        type=str(row["type"]),
        repository_id=str(row["repository_id"]) if row["repository_id"] else None,
        owner_id=str(row["owner_id"]),
        status=str(row["status"]),
        progress=int(row["progress"]),
        stage=str(row["stage"]),
        payload=json.loads(str(row["payload_json"] or "{}")),
        error_message=str(row["error_message"]) if row["error_message"] else None,
        attempts=int(row["attempts"]),
        max_attempts=int(row["max_attempts"]),
        locked_by=str(row["locked_by"]) if row["locked_by"] else None,
        created_at=str(row["created_at"]),
        started_at=str(row["started_at"]) if row["started_at"] else None,
        finished_at=str(row["finished_at"]) if row["finished_at"] else None,
        updated_at=str(row["updated_at"]),
    )


class JobStore:
    """Atomic job queue operations over the ``jobs`` table."""

    def __init__(self, db: AppDatabase) -> None:
        self.db = db

    def enqueue(
        self,
        *,
        job_type: str,
        owner_id: str,
        repository_id: str | None = None,
        payload: dict[str, Any] | None = None,
        max_attempts: int = 3,
    ) -> JobRecord:
        jid = f"job_{uuid.uuid4().hex[:12]}"
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO jobs (
                    id, type, repository_id, owner_id, status, progress, stage,
                    payload_json, attempts, max_attempts, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'queued', 0, 'queued', ?, 0, ?, ?, ?)
                """,
                (
                    jid,
                    job_type,
                    repository_id,
                    owner_id,
                    json.dumps(payload or {}, default=str),
                    max_attempts,
                    now,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (jid,)).fetchone()
            assert row is not None
            return _row_to_job(row)

    def get(self, job_id: str) -> JobRecord | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            return _row_to_job(row) if row is not None else None

    def list_jobs(
        self,
        *,
        owner_id: str | None = None,
        repository_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[JobRecord], int]:
        clauses: list[str] = []
        params: list[Any] = []
        if owner_id is not None:
            clauses.append("owner_id = ?")
            params.append(owner_id)
        if repository_id is not None:
            clauses.append("repository_id = ?")
            params.append(repository_id)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self.db.connect() as conn:
            total = int(
                conn.execute(f"SELECT COUNT(*) FROM jobs {where}", params).fetchone()[0]  # noqa: S608
            )
            rows = conn.execute(
                f"SELECT * FROM jobs {where} ORDER BY created_at DESC LIMIT ? OFFSET ?",
                [*params, limit, offset],
            ).fetchall()
        return [_row_to_job(r) for r in rows], total

    def has_active_repo_job(
        self,
        repository_id: str,
        *,
        types: tuple[str, ...] = ("ingest", "reindex", "delete"),
    ) -> bool:
        placeholders = ",".join("?" for _ in types)
        with self.db.connect() as conn:
            row = conn.execute(
                f"""
                SELECT 1 FROM jobs
                WHERE repository_id = ?
                  AND type IN ({placeholders})
                  AND status IN ('queued', 'running')
                LIMIT 1
                """,
                [repository_id, *types],
            ).fetchone()
            return row is not None

    def claim_next_job(self, worker_id: str) -> JobRecord | None:
        """Atomically claim the oldest queued job if available."""
        now = utc_now_iso()
        with self.db.connect() as conn:
            row = conn.execute(
                """
                UPDATE jobs
                SET status = 'running',
                    locked_by = ?,
                    started_at = COALESCE(started_at, ?),
                    attempts = attempts + 1,
                    updated_at = ?
                WHERE id = (
                    SELECT id FROM jobs
                    WHERE status = 'queued' AND attempts < max_attempts
                    ORDER BY created_at ASC
                    LIMIT 1
                ) AND status = 'queued'
                RETURNING *
                """,
                (worker_id, now, now),
            ).fetchone()
            return _row_to_job(row) if row is not None else None

    def update_progress(self, job_id: str, progress: int, stage: str) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE jobs SET progress = ?, stage = ?, updated_at = ? WHERE id = ?",
                (max(0, min(100, progress)), stage, utc_now_iso(), job_id),
            )

    def mark_succeeded(self, job_id: str, stage: str = "completed") -> None:
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = 'succeeded', progress = 100, stage = ?,
                    finished_at = ?, updated_at = ?, error_message = NULL
                WHERE id = ?
                """,
                (stage, now, now, job_id),
            )

    def mark_failed_or_retry(
        self, job_id: str, error_message: str, *, retryable: bool = True
    ) -> None:
        now = utc_now_iso()
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT attempts, max_attempts FROM jobs WHERE id = ?", (job_id,)
            ).fetchone()
            if row is not None and retryable and int(row["attempts"]) < int(row["max_attempts"]):
                conn.execute(
                    """
                    UPDATE jobs
                    SET status = 'queued', locked_by = NULL, error_message = ?,
                        stage = 'retrying', updated_at = ?
                    WHERE id = ?
                    """,
                    (error_message[:400], now, job_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE jobs
                    SET status = 'failed', finished_at = ?, updated_at = ?,
                        error_message = ?, stage = 'failed'
                    WHERE id = ?
                    """,
                    (now, now, error_message[:400], job_id),
                )

    def request_cancel(self, job_id: str) -> JobRecord | None:
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = CASE WHEN status = 'queued' THEN 'cancelled' ELSE status END,
                    stage = 'cancel_requested',
                    finished_at = CASE WHEN status = 'queued' THEN ? ELSE finished_at END,
                    updated_at = ?
                WHERE id = ? AND status IN ('queued', 'running')
                """,
                (now, now, job_id),
            )
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            return _row_to_job(row) if row is not None else None

    def mark_cancelled(self, job_id: str) -> None:
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = 'cancelled', stage = 'cancelled', finished_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (now, now, job_id),
            )

    def is_cancel_requested(self, job_id: str) -> bool:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT status, stage FROM jobs WHERE id = ?", (job_id,)
            ).fetchone()
            if row is None:
                return True
            return str(row["status"]) == "cancelled" or str(row["stage"]) == "cancel_requested"

    def recover_stuck_jobs(self, *, requeue: bool = True) -> int:
        """Recover jobs left in ``running`` after an unclean process shutdown."""
        now = utc_now_iso()
        with self.db.connect() as conn:
            if requeue:
                cur = conn.execute(
                    """
                    UPDATE jobs
                    SET status = CASE WHEN attempts < max_attempts THEN 'queued' ELSE 'failed' END,
                        locked_by = NULL,
                        stage = CASE
                            WHEN attempts < max_attempts THEN 'recovered' ELSE 'failed'
                        END,
                        error_message = CASE
                            WHEN attempts < max_attempts THEN 'Recovered after restart'
                            ELSE 'Exceeded max attempts after restart'
                        END,
                        updated_at = ?
                    WHERE status = 'running'
                    """,
                    (now,),
                )
            else:
                cur = conn.execute(
                    """
                    UPDATE jobs
                    SET status = 'failed', stage = 'failed',
                        error_message = 'Worker restarted', finished_at = ?, updated_at = ?
                    WHERE status = 'running'
                    """,
                    (now, now),
                )
            return cur.rowcount

    def queue_depth(self) -> int:
        with self.db.connect() as conn:
            return int(
                conn.execute("SELECT COUNT(*) FROM jobs WHERE status = 'queued'").fetchone()[0]
            )


JobHandler = Callable[[JobRecord], None]


class JobWorker:
    """Polls ``JobStore`` and runs registered job handlers in a bounded thread pool."""

    def __init__(
        self,
        store: JobStore,
        handlers: dict[str, JobHandler],
        *,
        worker_id: str | None = None,
        max_workers: int = 2,
        poll_interval_s: float = 0.25,
    ) -> None:
        self.store = store
        self.handlers = handlers
        self.worker_id = worker_id or f"wrk_{uuid.uuid4().hex[:8]}"
        self.max_workers = max_workers
        self.poll_interval_s = poll_interval_s
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._pool: ThreadPoolExecutor | None = None

    def run_once(self) -> bool:
        """Claim and execute at most one queued job synchronously; return True if one ran."""
        job = self.store.claim_next_job(self.worker_id)
        if job is None:
            return False
        self._execute_job(job)
        return True

    def _execute_job(self, job: JobRecord) -> None:
        handler = self.handlers.get(job.type)
        if handler is None:
            self.store.mark_failed_or_retry(
                job.id, f"No handler registered for job type '{job.type}'.", retryable=False
            )
            return
        try:
            handler(job)
            if self.store.is_cancel_requested(job.id):
                self.store.mark_cancelled(job.id)
            else:
                self.store.mark_succeeded(job.id)
        except Exception as exc:  # noqa: BLE001
            if self.store.is_cancel_requested(job.id):
                self.store.mark_cancelled(job.id)
            else:
                logger.warning("Job %s (%s) failed: %s", job.id, job.type, exc)
                self.store.mark_failed_or_retry(job.id, str(exc), retryable=True)

    def start(self) -> None:
        """Start background polling thread and thread pool."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._pool = ThreadPoolExecutor(max_workers=self.max_workers, thread_name_prefix="ri-job")
        self._thread = threading.Thread(target=self._loop, daemon=True, name="ri-job-poller")
        self._thread.start()

    def _loop(self) -> None:
        assert self._pool is not None
        while not self._stop_event.is_set():
            job = self.store.claim_next_job(self.worker_id)
            if job is not None:
                self._pool.submit(self._execute_job, job)
            else:
                self._stop_event.wait(self.poll_interval_s)

    def stop(self, timeout: float = 10.0) -> None:
        """Signal shutdown and wait for active jobs to finish."""
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
            self._thread = None
        if self._pool is not None:
            self._pool.shutdown(wait=True, cancel_futures=False)
            self._pool = None
