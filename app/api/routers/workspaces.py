"""Multi-tenant workspace, RBAC member management, and audit log endpoints."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field

from app.api.deps import (
    Principal,
    get_audit_store,
    get_authorization_service,
    get_workspace_store,
    require_scope,
)
from app.infra.audit_db import AuditLogStore
from app.infra.workspaces_db import WorkspaceStore
from app.services.authorization import AuthorizationService
from app.services.errors import ServiceForbiddenError

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


class CreateWorkspaceRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class UpdateWorkspaceRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class UpsertMemberRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=128)
    role: Literal["OWNER", "ADMIN", "DEVELOPER", "VIEWER"]


class WorkspaceResponse(BaseModel):
    id: str
    name: str
    owner_id: str
    role: str
    created_at: str
    updated_at: str


class WorkspaceMemberResponse(BaseModel):
    id: str
    workspace_id: str
    user_id: str
    role: str
    created_at: str


class AuditLogResponse(BaseModel):
    id: str
    workspace_id: str
    actor_id: str
    action: str
    resource_type: str
    resource_id: str
    metadata: dict[str, Any]
    created_at: str


@router.post(
    "",
    operation_id="create_workspace",
    status_code=status.HTTP_201_CREATED,
    response_model=WorkspaceResponse,
    summary="Create a new multi-tenant workspace",
)
def create_workspace(
    body: CreateWorkspaceRequest,
    principal: Principal = Depends(require_scope("write")),  # noqa: B008
    ws_store: WorkspaceStore = Depends(get_workspace_store),  # noqa: B008
    audit: AuditLogStore = Depends(get_audit_store),  # noqa: B008
) -> WorkspaceResponse:
    ws = ws_store.create_workspace(body.name.strip(), principal.owner_id)
    audit.record(
        workspace_id=ws.id,
        actor_id=principal.owner_id,
        action="workspace.created",
        resource_type="workspace",
        resource_id=ws.id,
        metadata={"name": ws.name},
    )
    return WorkspaceResponse(
        id=ws.id,
        name=ws.name,
        owner_id=ws.owner_id,
        role="OWNER",
        created_at=ws.created_at,
        updated_at=ws.updated_at,
    )


@router.get(
    "",
    operation_id="list_workspaces",
    response_model=list[WorkspaceResponse],
    summary="List workspaces the caller belongs to",
)
def list_workspaces(
    principal: Principal = Depends(require_scope("read")),  # noqa: B008
    ws_store: WorkspaceStore = Depends(get_workspace_store),  # noqa: B008
) -> list[WorkspaceResponse]:
    items = ws_store.list_workspaces_for_user(principal.owner_id)
    return [
        WorkspaceResponse(
            id=w.id,
            name=w.name,
            owner_id=w.owner_id,
            role=ws_store.get_member_role(w.id, principal.owner_id) or "VIEWER",
            created_at=w.created_at,
            updated_at=w.updated_at,
        )
        for w in items
    ]


@router.get(
    "/{workspace_id}",
    operation_id="get_workspace",
    response_model=WorkspaceResponse,
    summary="Get workspace detail (requires workspace membership)",
)
def get_workspace(
    workspace_id: str,
    principal: Principal = Depends(require_scope("read")),  # noqa: B008
    ws_store: WorkspaceStore = Depends(get_workspace_store),  # noqa: B008
    authz: AuthorizationService = Depends(get_authorization_service),  # noqa: B008
) -> WorkspaceResponse:
    role = authz.require_permission(
        user_id=principal.owner_id,
        workspace_id=workspace_id,
        permission="workspace:read",
        is_global_admin=principal.is_admin,
    )
    ws = ws_store.get_workspace(workspace_id)
    assert ws is not None
    return WorkspaceResponse(
        id=ws.id,
        name=ws.name,
        owner_id=ws.owner_id,
        role=role,
        created_at=ws.created_at,
        updated_at=ws.updated_at,
    )


@router.patch(
    "/{workspace_id}",
    operation_id="update_workspace",
    response_model=WorkspaceResponse,
    summary="Rename workspace (OWNER or ADMIN)",
)
def update_workspace(
    workspace_id: str,
    body: UpdateWorkspaceRequest,
    principal: Principal = Depends(require_scope("write")),  # noqa: B008
    ws_store: WorkspaceStore = Depends(get_workspace_store),  # noqa: B008
    authz: AuthorizationService = Depends(get_authorization_service),  # noqa: B008
    audit: AuditLogStore = Depends(get_audit_store),  # noqa: B008
) -> WorkspaceResponse:
    role = authz.require_permission(
        user_id=principal.owner_id,
        workspace_id=workspace_id,
        permission="workspace:update",
        is_global_admin=principal.is_admin,
    )
    ws = ws_store.update_workspace(workspace_id, body.name.strip())
    assert ws is not None
    audit.record(
        workspace_id=workspace_id,
        actor_id=principal.owner_id,
        action="workspace.updated",
        resource_type="workspace",
        resource_id=workspace_id,
        metadata={"name": ws.name},
    )
    return WorkspaceResponse(
        id=ws.id,
        name=ws.name,
        owner_id=ws.owner_id,
        role=role,
        created_at=ws.created_at,
        updated_at=ws.updated_at,
    )


@router.delete(
    "/{workspace_id}",
    operation_id="delete_workspace",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete workspace (OWNER only)",
)
def delete_workspace(
    workspace_id: str,
    principal: Principal = Depends(require_scope("write")),  # noqa: B008
    ws_store: WorkspaceStore = Depends(get_workspace_store),  # noqa: B008
    authz: AuthorizationService = Depends(get_authorization_service),  # noqa: B008
) -> None:
    authz.require_permission(
        user_id=principal.owner_id,
        workspace_id=workspace_id,
        permission="workspace:delete",
        is_global_admin=principal.is_admin,
    )
    ws_store.delete_workspace(workspace_id)


@router.get(
    "/{workspace_id}/members",
    operation_id="list_workspace_members",
    response_model=list[WorkspaceMemberResponse],
    summary="List workspace members and roles",
)
def list_members(
    workspace_id: str,
    principal: Principal = Depends(require_scope("read")),  # noqa: B008
    ws_store: WorkspaceStore = Depends(get_workspace_store),  # noqa: B008
    authz: AuthorizationService = Depends(get_authorization_service),  # noqa: B008
) -> list[WorkspaceMemberResponse]:
    authz.require_permission(
        user_id=principal.owner_id,
        workspace_id=workspace_id,
        permission="workspace:read",
        is_global_admin=principal.is_admin,
    )
    return [
        WorkspaceMemberResponse(
            id=m.id,
            workspace_id=m.workspace_id,
            user_id=m.user_id,
            role=m.role,
            created_at=m.created_at,
        )
        for m in ws_store.list_members(workspace_id)
    ]


@router.post(
    "/{workspace_id}/members",
    operation_id="upsert_workspace_member",
    response_model=WorkspaceMemberResponse,
    summary="Invite or update a workspace member role (OWNER or ADMIN)",
)
def upsert_member(
    workspace_id: str,
    body: UpsertMemberRequest,
    principal: Principal = Depends(require_scope("write")),  # noqa: B008
    ws_store: WorkspaceStore = Depends(get_workspace_store),  # noqa: B008
    authz: AuthorizationService = Depends(get_authorization_service),  # noqa: B008
    audit: AuditLogStore = Depends(get_audit_store),  # noqa: B008
) -> WorkspaceMemberResponse:
    caller_role = authz.require_permission(
        user_id=principal.owner_id,
        workspace_id=workspace_id,
        permission="member:manage",
        is_global_admin=principal.is_admin,
    )
    if body.role == "OWNER" and caller_role != "OWNER" and not principal.is_admin:
        raise ServiceForbiddenError("Only workspace OWNER can assign OWNER role.")
    target_current = ws_store.get_member_role(workspace_id, body.user_id)
    if target_current == "OWNER" and caller_role != "OWNER" and not principal.is_admin:
        raise ServiceForbiddenError("Only workspace OWNER can modify another OWNER.")

    m = ws_store.upsert_member(workspace_id, body.user_id.strip(), body.role)
    audit.record(
        workspace_id=workspace_id,
        actor_id=principal.owner_id,
        action="member.role_updated",
        resource_type="workspace_member",
        resource_id=m.user_id,
        metadata={"role": m.role},
    )
    return WorkspaceMemberResponse(
        id=m.id,
        workspace_id=m.workspace_id,
        user_id=m.user_id,
        role=m.role,
        created_at=m.created_at,
    )


@router.delete(
    "/{workspace_id}/members/{user_id}",
    operation_id="remove_workspace_member",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a member from a workspace",
)
def remove_member(
    workspace_id: str,
    user_id: str,
    principal: Principal = Depends(require_scope("write")),  # noqa: B008
    ws_store: WorkspaceStore = Depends(get_workspace_store),  # noqa: B008
    authz: AuthorizationService = Depends(get_authorization_service),  # noqa: B008
    audit: AuditLogStore = Depends(get_audit_store),  # noqa: B008
) -> None:
    caller_role = authz.require_permission(
        user_id=principal.owner_id,
        workspace_id=workspace_id,
        permission="member:manage",
        is_global_admin=principal.is_admin,
    )
    target_role = ws_store.get_member_role(workspace_id, user_id)
    if target_role == "OWNER" and caller_role != "OWNER" and not principal.is_admin:
        raise ServiceForbiddenError("Only workspace OWNER can remove an OWNER.")
    ws_store.remove_member(workspace_id, user_id)
    audit.record(
        workspace_id=workspace_id,
        actor_id=principal.owner_id,
        action="member.removed",
        resource_type="workspace_member",
        resource_id=user_id,
    )


@router.get(
    "/{workspace_id}/audit-logs",
    operation_id="list_workspace_audit_logs",
    response_model=list[AuditLogResponse],
    summary="List append-only workspace audit logs (OWNER or ADMIN)",
)
def list_audit_logs(
    workspace_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(require_scope("read")),  # noqa: B008
    audit: AuditLogStore = Depends(get_audit_store),  # noqa: B008
    authz: AuthorizationService = Depends(get_authorization_service),  # noqa: B008
) -> list[AuditLogResponse]:
    authz.require_permission(
        user_id=principal.owner_id,
        workspace_id=workspace_id,
        permission="audit:read",
        is_global_admin=principal.is_admin,
    )
    items, _ = audit.list_for_workspace(workspace_id, limit=limit, offset=offset)
    return [
        AuditLogResponse(
            id=i.id,
            workspace_id=i.workspace_id,
            actor_id=i.actor_id,
            action=i.action,
            resource_type=i.resource_type,
            resource_id=i.resource_id,
            metadata=i.metadata,
            created_at=i.created_at,
        )
        for i in items
    ]
