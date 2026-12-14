"""SQLite-backed profiles, workspaces, and RBAC workspace memberships."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from app.infra.db import AppDatabase, utc_now_iso


@dataclass(frozen=True)
class ProfileRecord:
    """User profile linked to a Supabase auth subject."""

    id: str
    email: str
    display_name: str
    created_at: str


@dataclass(frozen=True)
class WorkspaceRecord:
    """Tenant workspace owning repositories, investigations, and audit logs."""

    id: str
    name: str
    owner_id: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class WorkspaceMemberRecord:
    """Membership linking a user to a workspace with an RBAC role."""

    id: str
    workspace_id: str
    user_id: str
    role: str
    created_at: str


class WorkspaceStore:
    """CRUD and membership queries for multi-tenant workspaces."""

    def __init__(self, db: AppDatabase) -> None:
        self.db = db

    def upsert_profile(self, user_id: str, email: str, display_name: str = "") -> ProfileRecord:
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO profiles (id, email, display_name, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    email = COALESCE(NULLIF(excluded.email, ''), profiles.email),
                    display_name = COALESCE(
                        NULLIF(excluded.display_name, ''), profiles.display_name
                    )
                """,
                (user_id, email, display_name or email.split("@")[0], now),
            )
            row = conn.execute("SELECT * FROM profiles WHERE id = ?", (user_id,)).fetchone()
        assert row is not None
        return ProfileRecord(
            id=str(row["id"]),
            email=str(row["email"]),
            display_name=str(row["display_name"]),
            created_at=str(row["created_at"]),
        )

    def create_workspace(self, name: str, owner_id: str) -> WorkspaceRecord:
        ws_id = str(uuid.uuid4())
        mem_id = str(uuid.uuid4())
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO workspaces (id, name, owner_id, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (ws_id, name, owner_id, now, now),
            )
            conn.execute(
                "INSERT INTO workspace_members (id, workspace_id, user_id, role, created_at) "
                "VALUES (?, ?, ?, 'OWNER', ?)",
                (mem_id, ws_id, owner_id, now),
            )
        return WorkspaceRecord(
            id=ws_id, name=name, owner_id=owner_id, created_at=now, updated_at=now
        )

    def ensure_personal_workspace(
        self, user_id: str, label: str = "Personal Workspace"
    ) -> WorkspaceRecord:
        existing = self.list_workspaces_for_user(user_id)
        if existing:
            return existing[0]
        return self.create_workspace(label, user_id)

    def get_workspace(self, workspace_id: str) -> WorkspaceRecord | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
        if row is None:
            return None
        return WorkspaceRecord(
            id=str(row["id"]),
            name=str(row["name"]),
            owner_id=str(row["owner_id"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    def list_workspaces_for_user(self, user_id: str) -> list[WorkspaceRecord]:
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT w.* FROM workspaces w
                JOIN workspace_members m ON m.workspace_id = w.id
                WHERE m.user_id = ?
                ORDER BY w.created_at ASC
                """,
                (user_id,),
            ).fetchall()
        return [
            WorkspaceRecord(
                id=str(r["id"]),
                name=str(r["name"]),
                owner_id=str(r["owner_id"]),
                created_at=str(r["created_at"]),
                updated_at=str(r["updated_at"]),
            )
            for r in rows
        ]

    def update_workspace(self, workspace_id: str, name: str) -> WorkspaceRecord | None:
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE workspaces SET name = ?, updated_at = ? WHERE id = ?",
                (name, now, workspace_id),
            )
        return self.get_workspace(workspace_id)

    def delete_workspace(self, workspace_id: str) -> None:
        with self.db.connect() as conn:
            conn.execute("DELETE FROM workspaces WHERE id = ?", (workspace_id,))

    def get_member_role(self, workspace_id: str, user_id: str) -> str | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT role FROM workspace_members WHERE workspace_id = ? AND user_id = ?",
                (workspace_id, user_id),
            ).fetchone()
        return str(row["role"]) if row else None

    def upsert_member(self, workspace_id: str, user_id: str, role: str) -> WorkspaceMemberRecord:
        mem_id = str(uuid.uuid4())
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO workspace_members (id, workspace_id, user_id, role, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(workspace_id, user_id) DO UPDATE SET role = excluded.role
                """,
                (mem_id, workspace_id, user_id, role, now),
            )
            row = conn.execute(
                "SELECT * FROM workspace_members WHERE workspace_id = ? AND user_id = ?",
                (workspace_id, user_id),
            ).fetchone()
        assert row is not None
        return WorkspaceMemberRecord(
            id=str(row["id"]),
            workspace_id=str(row["workspace_id"]),
            user_id=str(row["user_id"]),
            role=str(row["role"]),
            created_at=str(row["created_at"]),
        )

    def remove_member(self, workspace_id: str, user_id: str) -> bool:
        with self.db.connect() as conn:
            cur = conn.execute(
                "DELETE FROM workspace_members WHERE workspace_id = ? AND user_id = ?",
                (workspace_id, user_id),
            )
            return cur.rowcount > 0

    def list_members(self, workspace_id: str) -> list[WorkspaceMemberRecord]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM workspace_members WHERE workspace_id = ? ORDER BY created_at ASC",
                (workspace_id,),
            ).fetchall()
        return [
            WorkspaceMemberRecord(
                id=str(r["id"]),
                workspace_id=str(r["workspace_id"]),
                user_id=str(r["user_id"]),
                role=str(r["role"]),
                created_at=str(r["created_at"]),
            )
            for r in rows
        ]
