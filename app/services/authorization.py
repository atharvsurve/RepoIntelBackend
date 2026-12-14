"""Centralized Role-Based Access Control (RBAC) authorization service."""

from __future__ import annotations

from typing import Literal

from app.infra.workspaces_db import WorkspaceStore
from app.services.errors import ServiceForbiddenError, ServiceNotFoundError

Role = Literal["OWNER", "ADMIN", "DEVELOPER", "VIEWER"]

ROLE_PERMISSIONS: dict[Role, frozenset[str]] = {
    "OWNER": frozenset(
        {
            "workspace:read",
            "workspace:update",
            "workspace:delete",
            "member:manage",
            "audit:read",
            "repository:read",
            "repository:write",
            "repository:delete",
            "investigation:read",
            "investigation:run",
            "job:read",
            "job:cancel",
        }
    ),
    "ADMIN": frozenset(
        {
            "workspace:read",
            "workspace:update",
            "member:manage",
            "audit:read",
            "repository:read",
            "repository:write",
            "repository:delete",
            "investigation:read",
            "investigation:run",
            "job:read",
            "job:cancel",
        }
    ),
    "DEVELOPER": frozenset(
        {
            "workspace:read",
            "repository:read",
            "repository:write",
            "investigation:read",
            "investigation:run",
            "job:read",
            "job:cancel",
        }
    ),
    "VIEWER": frozenset(
        {
            "workspace:read",
            "repository:read",
            "investigation:read",
            "job:read",
        }
    ),
}


class AuthorizationService:
    """Evaluates workspace membership and role permissions in one place."""

    def __init__(self, workspace_store: WorkspaceStore) -> None:
        self.workspace_store = workspace_store

    def require_permission(
        self,
        *,
        user_id: str,
        workspace_id: str,
        permission: str,
        is_global_admin: bool = False,
    ) -> Role:
        """Assert ``user_id`` holds ``permission`` in ``workspace_id`` and return their Role."""
        ws = self.workspace_store.get_workspace(workspace_id)
        if ws is None:
            raise ServiceNotFoundError(f"Workspace '{workspace_id}' not found.")

        if is_global_admin:
            return "OWNER"

        role_raw = self.workspace_store.get_member_role(workspace_id, user_id)
        if role_raw is None or role_raw not in ROLE_PERMISSIONS:
            raise ServiceForbiddenError(
                f"Access denied: you are not a member of workspace '{workspace_id}'."
            )
        role: Role = role_raw  # type: ignore[assignment]
        if permission not in ROLE_PERMISSIONS[role]:
            raise ServiceForbiddenError(
                f"Role '{role}' lacks required permission '{permission}'."
            )
        return role
