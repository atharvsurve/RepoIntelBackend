"""SQLite repositories for ``repositories`` and ``idempotency_keys`` tables."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from dataclasses import dataclass
from typing import Any

from app.infra.db import AppDatabase, utc_now_iso


@dataclass(frozen=True)
class RepositoryRecord:
    """Row representation from the ``repositories`` table."""

    id: str
    owner_id: str
    name: str
    source_type: str
    source_url: str | None
    ref: str | None
    commit_sha: str | None
    status: str
    stats: dict[str, Any]
    error_message: str | None
    created_at: str
    updated_at: str
    last_used_at: str


def _row_to_repo(row: sqlite3.Row) -> RepositoryRecord:
    return RepositoryRecord(
        id=str(row["id"]),
        owner_id=str(row["owner_id"]),
        name=str(row["name"]),
        source_type=str(row["source_type"]),
        source_url=str(row["source_url"]) if row["source_url"] is not None else None,
        ref=str(row["ref"]) if row["ref"] is not None else None,
        commit_sha=str(row["commit_sha"]) if row["commit_sha"] is not None else None,
        status=str(row["status"]),
        stats=json.loads(str(row["stats_json"] or "{}")),
        error_message=str(row["error_message"]) if row["error_message"] is not None else None,
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
        last_used_at=str(row["last_used_at"]),
    )


class RepositoryStore:
    """CRUD operations over the ``repositories`` table."""

    def __init__(self, db: AppDatabase) -> None:
        self.db = db

    def create(
        self,
        *,
        owner_id: str,
        name: str,
        source_type: str,
        source_url: str | None = None,
        ref: str | None = None,
        status: str = "queued",
        repo_id: str | None = None,
    ) -> RepositoryRecord:
        rid = repo_id or f"repo_{uuid.uuid4().hex[:12]}"
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO repositories (
                    id, owner_id, name, source_type, source_url, ref,
                    status, stats_json, created_at, updated_at, last_used_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, '{}', ?, ?, ?)
                """,
                (rid, owner_id, name, source_type, source_url, ref, status, now, now, now),
            )
            row = conn.execute("SELECT * FROM repositories WHERE id = ?", (rid,)).fetchone()
            assert row is not None
            return _row_to_repo(row)

    def get(self, repo_id: str) -> RepositoryRecord | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM repositories WHERE id = ?", (repo_id,)).fetchone()
            return _row_to_repo(row) if row is not None else None

    def list_repos(
        self,
        *,
        owner_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[RepositoryRecord], int]:
        clauses: list[str] = []
        params: list[Any] = []
        if owner_id is not None:
            clauses.append("owner_id = ?")
            params.append(owner_id)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self.db.connect() as conn:
            total = int(
                conn.execute(
                    f"SELECT COUNT(*) FROM repositories {where}", params  # noqa: S608
                ).fetchone()[0]
            )
            rows = conn.execute(
                f"SELECT * FROM repositories {where} ORDER BY created_at DESC LIMIT ? OFFSET ?",
                [*params, limit, offset],
            ).fetchall()
        return [_row_to_repo(r) for r in rows], total

    def update_status(
        self,
        repo_id: str,
        status: str,
        *,
        commit_sha: str | None = None,
        ref: str | None = None,
        stats: dict[str, Any] | None = None,
        error_message: str | None = None,
    ) -> None:
        now = utc_now_iso()
        with self.db.connect() as conn:
            sets = ["status = ?", "updated_at = ?", "error_message = ?"]
            vals: list[Any] = [status, now, error_message]
            if commit_sha is not None:
                sets.append("commit_sha = ?")
                vals.append(commit_sha)
            if ref is not None:
                sets.append("ref = ?")
                vals.append(ref)
            if stats is not None:
                sets.append("stats_json = ?")
                vals.append(json.dumps(stats, ensure_ascii=True))
            vals.append(repo_id)
            conn.execute(
                f"UPDATE repositories SET {', '.join(sets)} WHERE id = ?",  # noqa: S608
                vals,
            )

    def touch_last_used(self, repo_id: str) -> None:
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE repositories SET last_used_at = ?, updated_at = ? WHERE id = ?",
                (now, now, repo_id),
            )

    def delete(self, repo_id: str) -> None:
        with self.db.connect() as conn:
            conn.execute("DELETE FROM repositories WHERE id = ?", (repo_id,))


class IdempotencyStore:
    """Stores and checks ``Idempotency-Key`` responses per owner, method, and path."""

    def __init__(self, db: AppDatabase) -> None:
        self.db = db

    @staticmethod
    def hash_payload(payload: Any) -> str:
        raw = json.dumps(payload, sort_keys=True, default=str)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def lookup(
        self,
        *,
        key: str,
        owner_id: str,
        method: str,
        path: str,
    ) -> tuple[str, int, dict[str, Any]] | None:
        with self.db.connect() as conn:
            row = conn.execute(
                """
                SELECT request_hash, status_code, response_json
                FROM idempotency_keys
                WHERE key = ? AND owner_id = ? AND method = ? AND path = ?
                """,
                (key, owner_id, method, path),
            ).fetchone()
            if row is None:
                return None
            return (
                str(row["request_hash"]),
                int(row["status_code"]),
                json.loads(str(row["response_json"])),
            )

    def save(
        self,
        *,
        key: str,
        owner_id: str,
        method: str,
        path: str,
        request_hash: str,
        status_code: int,
        response_body: dict[str, Any],
    ) -> None:
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO idempotency_keys
                    (key, owner_id, method, path, request_hash,
                     status_code, response_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    key,
                    owner_id,
                    method,
                    path,
                    request_hash,
                    status_code,
                    json.dumps(response_body, default=str),
                    utc_now_iso(),
                ),
            )
