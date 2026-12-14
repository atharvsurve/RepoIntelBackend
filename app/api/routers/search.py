"""Hybrid search and ContextPackage assembly endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import Principal, get_search_service, require_scope
from app.api.schemas.search import (
    ContextPackageResponse,
    ContextRequest,
    SearchHitResponse,
    SearchRequest,
    SearchResponse,
)
from app.services.search_service import SearchService

router = APIRouter(prefix="/repositories", tags=["search"])


@router.post(
    "/{repository_id}/search",
    operation_id="search_repository",
    response_model=SearchResponse,
    summary="Run hybrid RRF, keyword, semantic, or structural search",
)
def search_repository(
    repository_id: str,
    body: SearchRequest,
    principal: Principal = Depends(require_scope("read")),  # noqa: B008
    svc: SearchService = Depends(get_search_service),  # noqa: B008
) -> SearchResponse:
    hits = svc.search_repo(
        repository_id,
        principal.owner_id,
        is_admin=principal.is_admin,
        query=body.query,
        mode=body.mode,
        limit=body.k,
        language=body.language,
        file_prefix=body.file_prefix,
    )
    return SearchResponse(
        query=body.query,
        mode=body.mode,
        hits=[SearchHitResponse.model_validate(h) for h in hits],
    )


@router.post(
    "/{repository_id}/context",
    operation_id="build_context_package",
    response_model=ContextPackageResponse,
    summary="Assemble a token-budgeted ContextPackage without LLM calls",
)
def build_context_package(
    repository_id: str,
    body: ContextRequest,
    principal: Principal = Depends(require_scope("read")),  # noqa: B008
    svc: SearchService = Depends(get_search_service),  # noqa: B008
) -> ContextPackageResponse:
    pkg = svc.build_context_repo(
        repository_id,
        principal.owner_id,
        is_admin=principal.is_admin,
        query=body.query,
        token_budget=body.token_budget,
    )
    return ContextPackageResponse.model_validate(pkg)
