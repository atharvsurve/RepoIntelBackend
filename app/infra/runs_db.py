"""SQLite repositories for ``runs`` and ``usage`` tables plus per-key quotas."""

from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.infra.db import AppDatabase, utc_now_iso


@dataclass(frozen=True)
class RunRecord:
    """Row representation from the ``runs`` table."""

    id: str
    repository_id: str
    owner_id: str
    task_type: str
    query: str
    mode: str
    engine: str
    provider: str
    cloud_used: bool
    status: str
    stop_reason: str | None
    verified: bool
    verification_status: str
    result: dict[str, Any]
    tokens_total: int
    tokens_by_agent: dict[str, int]
    cost_usd: float
    latency_ms: float
    cancel_requested: bool
    created_at: str
    started_at: str | None
    finished_at: str | None


def _row_to_run(row: sqlite3.Row) -> RunRecord:
    return RunRecord(
        id=str(row["id"]),
        repository_id=str(row["repository_id"]),
        owner_id=str(row["owner_id"]),
        task_type=str(row["task_type"]),
        query=str(row["query"]),
        mode=str(row["mode"]),
        engine=str(row["engine"]),
        provider=str(row["provider"]),
        cloud_used=bool(row["cloud_used"]),
        status=str(row["status"]),
        stop_reason=str(row["stop_reason"]) if row["stop_reason"] else None,
        verified=bool(row["verified"]),
        verification_status=str(row["verification_status"] or "UNVERIFIED"),
        result=json.loads(str(row["result_json"] or "{}")),
        tokens_total=int(row["tokens_total"] or 0),
        tokens_by_agent=json.loads(str(row["tokens_by_agent_json"] or "{}")),
        cost_usd=float(row["cost_usd"] or 0.0),
        latency_ms=float(row["latency_ms"] or 0.0),
        cancel_requested=bool(row["cancel_requested"]),
        created_at=str(row["created_at"]),
        started_at=str(row["started_at"]) if row["started_at"] else None,
        finished_at=str(row["finished_at"]) if row["finished_at"] else None,
    )


class RunStore:
    """CRUD and quota/usage queries over ``runs`` and ``usage``."""

    def __init__(self, db: AppDatabase) -> None:
        self.db = db

    def create(
        self,
        *,
        run_id: str,
        repository_id: str,
        owner_id: str,
        task_type: str,
        query: str,
        mode: str,
        engine: str,
        provider: str,
        cloud_used: bool,
    ) -> RunRecord:
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO runs (
                    id, repository_id, owner_id, task_type, query, mode, engine,
                    provider, cloud_used, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?)
                """,
                (
                    run_id,
                    repository_id,
                    owner_id,
                    task_type,
                    query,
                    mode,
                    engine,
                    provider,
                    int(cloud_used),
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            assert row is not None
            return _row_to_run(row)

    def get(self, run_id: str) -> RunRecord | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            return _row_to_run(row) if row is not None else None

    def list_runs(
        self,
        *,
        owner_id: str | None = None,
        repository_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[RunRecord], int]:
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
                conn.execute(f"SELECT COUNT(*) FROM runs {where}", params).fetchone()[0]  # noqa: S608
            )
            rows = conn.execute(
                f"SELECT * FROM runs {where} ORDER BY created_at DESC LIMIT ? OFFSET ?",
                [*params, limit, offset],
            ).fetchall()
        return [_row_to_run(r) for r in rows], total

    def mark_running(self, run_id: str) -> None:
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE runs
                SET status = 'running', started_at = COALESCE(started_at, ?)
                WHERE id = ?
                """,
                (now, run_id),
            )

    def mark_completed(
        self,
        run_id: str,
        *,
        status: str,
        stop_reason: str | None,
        verified: bool,
        verification_status: str,
        result: dict[str, Any],
        tokens_total: int,
        tokens_by_agent: dict[str, int],
        cost_usd: float,
        latency_ms: float,
    ) -> None:
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE runs
                SET status = ?, stop_reason = ?, verified = ?, verification_status = ?,
                    result_json = ?, tokens_total = ?, tokens_by_agent_json = ?,
                    cost_usd = ?, latency_ms = ?, finished_at = ?
                WHERE id = ?
                """,
                (
                    status,
                    stop_reason,
                    int(verified),
                    verification_status,
                    json.dumps(result, default=str),
                    tokens_total,
                    json.dumps(tokens_by_agent),
                    cost_usd,
                    latency_ms,
                    now,
                    run_id,
                ),
            )

    def request_cancel(self, run_id: str) -> RunRecord | None:
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE runs
                SET cancel_requested = 1,
                    status = CASE WHEN status = 'queued' THEN 'cancelled' ELSE status END,
                    finished_at = CASE WHEN status = 'queued' THEN ? ELSE finished_at END
                WHERE id = ? AND status IN ('queued', 'running')
                """,
                (now, run_id),
            )
            row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            return _row_to_run(row) if row is not None else None

    def is_cancel_requested(self, run_id: str) -> bool:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT cancel_requested, status FROM runs WHERE id = ?", (run_id,)
            ).fetchone()
            if row is None:
                return True
            return bool(row["cancel_requested"]) or str(row["status"]) == "cancelled"

    def active_runs_count(self) -> int:
        with self.db.connect() as conn:
            return int(
                conn.execute(
                    "SELECT COUNT(*) FROM runs WHERE status IN ('queued', 'running')"
                ).fetchone()[0]
            )

    def check_owner_quotas(
        self,
        owner_id: str,
        *,
        max_concurrent: int,
        max_runs_per_day: int,
        max_tokens_per_day: int,
    ) -> str | None:
        today_prefix = datetime.now(UTC).date().isoformat()
        with self.db.connect() as conn:
            concurrent = int(
                conn.execute(
                    "SELECT COUNT(*) FROM runs "
                    "WHERE owner_id = ? AND status IN ('queued', 'running')",
                    (owner_id,),
                ).fetchone()[0]
            )
            if concurrent >= max_concurrent:
                return f"Max concurrent runs ({max_concurrent}) exceeded."

            daily_runs = int(
                conn.execute(
                    "SELECT COUNT(*) FROM runs WHERE owner_id = ? AND created_at LIKE ?",
                    (owner_id, f"{today_prefix}%"),
                ).fetchone()[0]
            )
            if daily_runs >= max_runs_per_day:
                return f"Daily run quota ({max_runs_per_day}) exceeded."

            daily_tokens = int(
                conn.execute(
                    "SELECT COALESCE(SUM(tokens_total), 0) FROM usage "
                    "WHERE owner_id = ? AND created_at LIKE ?",
                    (owner_id, f"{today_prefix}%"),
                ).fetchone()[0]
            )
            if daily_tokens >= max_tokens_per_day:
                return f"Daily token quota ({max_tokens_per_day}) exceeded."
        return None

    def record_usage(self, run: RunRecord) -> None:
        now = utc_now_iso()
        uid = f"use_{uuid.uuid4().hex[:12]}"
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO usage (
                    id, run_id, repository_id, owner_id, provider, cloud_used,
                    tokens_total, tokens_by_agent_json, cost_usd, latency_ms, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    uid,
                    run.id,
                    run.repository_id,
                    run.owner_id,
                    run.provider,
                    int(run.cloud_used),
                    run.tokens_total,
                    json.dumps(run.tokens_by_agent),
                    run.cost_usd,
                    run.latency_ms,
                    now,
                ),
            )

    def get_usage_summary(self, *, owner_id: str | None) -> dict[str, Any]:
        where = "WHERE owner_id = ?" if owner_id is not None else ""
        params = [owner_id] if owner_id is not None else []
        with self.db.connect() as conn:
            tot = conn.execute(
                f"""
                SELECT COUNT(*) AS runs, COALESCE(SUM(tokens_total), 0) AS tokens,
                       COALESCE(SUM(cost_usd), 0.0) AS cost_usd
                FROM usage {where}
                """,
                params,
            ).fetchone()
            by_day = conn.execute(
                f"""
                SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS runs,
                       COALESCE(SUM(tokens_total), 0) AS tokens,
                       COALESCE(SUM(cost_usd), 0.0) AS cost_usd
                FROM usage {where}
                GROUP BY substr(created_at, 1, 10)
                ORDER BY day DESC
                """,
                params,
            ).fetchall()
            by_repo = conn.execute(
                f"""
                SELECT repository_id, COUNT(*) AS runs,
                       COALESCE(SUM(tokens_total), 0) AS tokens,
                       COALESCE(SUM(cost_usd), 0.0) AS cost_usd
                FROM usage {where}
                GROUP BY repository_id
                ORDER BY tokens DESC
                """,
                params,
            ).fetchall()
        return {
            "total_runs": int(tot["runs"]) if tot else 0,
            "total_tokens": int(tot["tokens"]) if tot else 0,
            "total_cost_usd": float(tot["cost_usd"]) if tot else 0.0,
            "by_day": [
                {
                    "day": str(r["day"]),
                    "runs": int(r["runs"]),
                    "tokens": int(r["tokens"]),
                    "cost_usd": float(r["cost_usd"]),
                }
                for r in by_day
            ],
            "by_repository": [
                {
                    "repository_id": str(r["repository_id"]),
                    "runs": int(r["runs"]),
                    "tokens": int(r["tokens"]),
                    "cost_usd": float(r["cost_usd"]),
                }
                for r in by_repo
            ],
        }
