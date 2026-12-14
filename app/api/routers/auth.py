"""Authentication & current-user profile endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.deps import Principal, get_principal, get_workspace_store
from app.infra.workspaces_db import WorkspaceStore

router = APIRouter(prefix="/auth", tags=["auth"])


class AuthMeResponse(BaseModel):
    """Validated caller identity and workspace memberships."""

    user_id: str
    email: str
    auth_type: str
    scopes: list[str]
    workspaces: list[dict[str, Any]]


@router.get(
    "/me",
    operation_id="get_current_user",
    response_model=AuthMeResponse,
    summary="Return the authenticated caller profile and workspace memberships",
)
def get_me(
    principal: Principal = Depends(get_principal),  # noqa: B008
    ws_store: WorkspaceStore = Depends(get_workspace_store),  # noqa: B008
) -> AuthMeResponse:
    workspaces = ws_store.list_workspaces_for_user(principal.owner_id)
    ws_list = [
        {
            "id": w.id,
            "name": w.name,
            "owner_id": w.owner_id,
            "role": ws_store.get_member_role(w.id, principal.owner_id) or "OWNER",
        }
        for w in workspaces
    ]
    return AuthMeResponse(
        user_id=principal.owner_id,
        email=principal.email,
        auth_type=principal.auth_type,
        scopes=sorted(principal.scopes),
        workspaces=ws_list,
    )
