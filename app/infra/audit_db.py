"""Append-only workspace audit log store with automatic secret redaction."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from typing import Any

from app.infra.db import AppDatabase, utc_now_iso
from app.repository.safeguards import redact_sensitive_text


@dataclass(frozen=True)
class AuditLogRecord:
    """Single immutable audit event for security-sensitive workspace actions."""

    id: str
    workspace_id: str
    actor_id: str
    action: str
    resource_type: str
    resource_id: str
    metadata: dict[str, Any]
    created_at: str


class AuditLogStore:
    """Append-only store for workspace security and lifecycle audit events."""

    def __init__(self, db: AppDatabase) -> None:
        self.db = db

    def record(
        self,
        *,
        workspace_id: str,
        actor_id: str,
        action: str,
        resource_type: str,
        resource_id: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> AuditLogRecord:
        log_id = str(uuid.uuid4())
        now = utc_now_iso()
        safe_meta_raw = redact_sensitive_text(json.dumps(metadata or {}, ensure_ascii=True))
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO audit_logs "
                "(id, workspace_id, actor_id, action, resource_type, "
                "resource_id, metadata_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    log_id,
                    workspace_id,
                    actor_id,
                    action,
                    resource_type,
                    resource_id,
                    safe_meta_raw,
                    now,
                ),
            )
        return AuditLogRecord(
            id=log_id,
            workspace_id=workspace_id,
            actor_id=actor_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            metadata=json.loads(safe_meta_raw),
            created_at=now,
        )

    def list_for_workspace(
        self, workspace_id: str, *, limit: int = 50, offset: int = 0
    ) -> tuple[list[AuditLogRecord], int]:
        with self.db.connect() as conn:
            total_row = conn.execute(
                "SELECT COUNT(*) FROM audit_logs WHERE workspace_id = ?",
                (workspace_id,),
            ).fetchone()
            total = int(total_row[0]) if total_row else 0
            rows = conn.execute(
                "SELECT * FROM audit_logs WHERE workspace_id = ? "
                "ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (workspace_id, limit, offset),
            ).fetchall()
        items = [
            AuditLogRecord(
                id=str(r["id"]),
                workspace_id=str(r["workspace_id"]),
                actor_id=str(r["actor_id"]),
                action=str(r["action"]),
                resource_type=str(r["resource_type"]),
                resource_id=str(r["resource_id"]),
                metadata=json.loads(str(r["metadata_json"])),
                created_at=str(r["created_at"]),
            )
            for r in rows
        ]
        return items, total
