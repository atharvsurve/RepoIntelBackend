"""Repository management and code-browsing endpoints (/api/v1/repositories)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, Header, Query, Response, UploadFile
from fastapi.responses import JSONResponse

from app.api.deps import (
    Principal,
    get_idempotency_store,
    get_repository_service,
    rate_limit,
    require_scope,
)
from app.api.errors import ConflictError, ErrorCode
from app.api.pagination import PaginationParams, get_pagination, paginate
from app.api.schemas.common import PaginatedResponse
from app.api.schemas.jobs import JobResponse
from app.api.schemas.repositories import (
    CreateRepositoryGitRequest,
    FileContentResponse,
    FileEntryResponse,
    GraphResponse,
    ReindexRepositoryRequest,
    RepoMapResponse,
    RepositoryResponse,
    RepositoryStatsResponse,
    SymbolRelationsResponse,
    SymbolResponse,
)
from app.infra.jobs import JobRecord
from app.infra.repos_db import IdempotencyStore, RepositoryRecord
from app.services.repository_service import RepositoryService

router = APIRouter(prefix="/repositories", tags=["repositories"])


def _to_repo_response(rec: RepositoryRecord, *, job_id: str | None = None) -> RepositoryResponse:
    return RepositoryResponse(
        id=rec.id,
        owner_id=rec.owner_id,
        name=rec.name,
        source_type=rec.source_type,
        source_url=rec.source_url,
        ref=rec.ref,
        commit_sha=rec.commit_sha,
        status=rec.status,
        stats=RepositoryStatsResponse.model_validate(rec.stats or {}),
        error_message=rec.error_message,
        job_id=job_id,
        created_at=rec.created_at,
        updated_at=rec.updated_at,
        last_used_at=rec.last_used_at,
    )


def _to_job_response(job: JobRecord) -> JobResponse:
    return JobResponse(
        id=job.id,
        type=job.type,
        repository_id=job.repository_id,
        owner_id=job.owner_id,
        status=job.status,
        progress=job.progress,
        stage=job.stage,
        error_message=job.error_message,
        attempts=job.attempts,
        max_attempts=job.max_attempts,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        updated_at=job.updated_at,
    )


@router.post(
    "",
    operation_id="create_repository",
    response_model=RepositoryResponse,
    status_code=202,
    summary="Add a repository by HTTPS Git URL",
)
def create_repository(
    body: CreateRepositoryGitRequest,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    principal: Principal = Depends(require_scope("write")),  # noqa: B008
    _rl: Principal = Depends(rate_limit("ingest")),  # noqa: B008
    svc: RepositoryService = Depends(get_repository_service),  # noqa: B008
    idem: IdempotencyStore = Depends(get_idempotency_store),  # noqa: B008
) -> RepositoryResponse | JSONResponse:
    req_hash = idem.hash_payload({"url": body.url, "ref": body.ref, "name": body.name})
    if idempotency_key:
        hit = idem.lookup(
            key=idempotency_key,
            owner_id=principal.owner_id,
            method="POST",
            path="/api/v1/repositories",
        )
        if hit is not None:
            saved_hash, code, saved_body = hit
            if saved_hash != req_hash:
                raise ConflictError(
                    "Idempotency-Key reused with different request payload.",
                    code=ErrorCode.IDEMPOTENCY_CONFLICT,
                )
            return JSONResponse(
                status_code=code,
                content=saved_body,
                headers={"Location": f"/api/v1/repositories/{saved_body['id']}"},
            )
    repo, job = svc.create_from_git(
        owner_id=principal.owner_id,
        url=body.url,
        ref=body.ref,
        token=body.token,
        name=body.name,
    )
    out = _to_repo_response(repo, job_id=job.id)
    if idempotency_key:
        idem.save(
            key=idempotency_key,
            owner_id=principal.owner_id,
            method="POST",
            path="/api/v1/repositories",
            request_hash=req_hash,
            status_code=202,
            response_body=out.model_dump(),
        )
    response.headers["Location"] = f"/api/v1/repositories/{repo.id}"
    return out


@router.post(
    "/upload",
    operation_id="upload_repository",
    response_model=RepositoryResponse,
    status_code=202,
    summary="Add a repository by ZIP archive upload",
)
def upload_repository(
    response: Response,
    file: UploadFile = File(...),  # noqa: B008
    name: str | None = Form(default=None),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    principal: Principal = Depends(require_scope("write")),  # noqa: B008
    _rl: Principal = Depends(rate_limit("ingest")),  # noqa: B008
    svc: RepositoryService = Depends(get_repository_service),  # noqa: B008
    idem: IdempotencyStore = Depends(get_idempotency_store),  # noqa: B008
) -> RepositoryResponse | JSONResponse:
    req_hash = idem.hash_payload({"filename": file.filename, "name": name})
    if idempotency_key:
        hit = idem.lookup(
            key=idempotency_key,
            owner_id=principal.owner_id,
            method="POST",
            path="/api/v1/repositories/upload",
        )
        if hit is not None:
            saved_hash, code, saved_body = hit
            if saved_hash != req_hash:
                raise ConflictError(
                    "Idempotency-Key reused with different upload metadata.",
                    code=ErrorCode.IDEMPOTENCY_CONFLICT,
                )
            return JSONResponse(
                status_code=code,
                content=saved_body,
                headers={"Location": f"/api/v1/repositories/{saved_body['id']}"},
            )
    repo, job = svc.create_from_upload(
        owner_id=principal.owner_id,
        filename=file.filename or "archive.zip",
        stream=file.file,
        name=name,
    )
    out = _to_repo_response(repo, job_id=job.id)
    if idempotency_key:
        idem.save(
            key=idempotency_key,
            owner_id=principal.owner_id,
            method="POST",
            path="/api/v1/repositories/upload",
            request_hash=req_hash,
            status_code=202,
            response_body=out.model_dump(),
        )
    response.headers["Location"] = f"/api/v1/repositories/{repo.id}"
    return out


@router.get(
    "",
    operation_id="list_repositories",
    response_model=PaginatedResponse[RepositoryResponse],
    summary="List repositories",
)
def list_repositories(
    status: str | None = Query(default=None),
    pagination: PaginationParams = Depends(get_pagination),  # noqa: B008
    principal: Principal = Depends(require_scope("read")),  # noqa: B008
    svc: RepositoryService = Depends(get_repository_service),  # noqa: B008
) -> PaginatedResponse[RepositoryResponse]:
    items, total = svc.list_repositories(
        owner_id=principal.owner_id,
        is_admin=principal.is_admin,
        status=status,
        limit=pagination.limit,
        offset=pagination.offset,
    )
    return paginate([_to_repo_response(r) for r in items], total, pagination)


@router.get(
    "/{repository_id}",
    operation_id="get_repository",
    response_model=RepositoryResponse,
    summary="Get repository details",
)
def get_repository(
    repository_id: str,
    principal: Principal = Depends(require_scope("read")),  # noqa: B008
    svc: RepositoryService = Depends(get_repository_service),  # noqa: B008
) -> RepositoryResponse:
    return _to_repo_response(
        svc.get_repository(repository_id, principal.owner_id, is_admin=principal.is_admin)
    )


@router.delete(
    "/{repository_id}",
    operation_id="delete_repository",
    response_model=JobResponse,
    status_code=202,
    summary="Delete a repository asynchronously",
)
def delete_repository(
    repository_id: str,
    response: Response,
    principal: Principal = Depends(require_scope("write")),  # noqa: B008
    _rl: Principal = Depends(rate_limit("ingest")),  # noqa: B008
    svc: RepositoryService = Depends(get_repository_service),  # noqa: B008
) -> JobResponse:
    job = svc.delete_repository(repository_id, principal.owner_id, is_admin=principal.is_admin)
    response.headers["Location"] = f"/api/v1/jobs/{job.id}"
    return _to_job_response(job)


@router.post(
    "/{repository_id}/reindex",
    operation_id="reindex_repository",
    response_model=JobResponse,
    status_code=202,
    summary="Reindex a repository incrementally or in full",
)
def reindex_repository(
    repository_id: str,
    response: Response,
    body: ReindexRepositoryRequest | None = None,
    principal: Principal = Depends(require_scope("write")),  # noqa: B008
    _rl: Principal = Depends(rate_limit("ingest")),  # noqa: B008
    svc: RepositoryService = Depends(get_repository_service),  # noqa: B008
) -> JobResponse:
    job = svc.reindex_repository(
        repository_id,
        principal.owner_id,
        is_admin=principal.is_admin,
        full=body.full if body is not None else False,
    )
    response.headers["Location"] = f"/api/v1/jobs/{job.id}"
    return _to_job_response(job)


@router.get(
    "/{repository_id}/files",
    operation_id="list_repository_files",
    response_model=PaginatedResponse[FileEntryResponse],
    summary="List indexed files in a repository",
)
def list_repository_files(
    repository_id: str,
    language: str | None = Query(default=None),
    category: str | None = Query(default=None),
    pagination: PaginationParams = Depends(get_pagination),  # noqa: B008
    principal: Principal = Depends(require_scope("read")),  # noqa: B008
    svc: RepositoryService = Depends(get_repository_service),  # noqa: B008
) -> PaginatedResponse[FileEntryResponse]:
    items, total = svc.list_files(
        repository_id,
        principal.owner_id,
        is_admin=principal.is_admin,
        language=language,
        category=category,
        limit=pagination.limit,
        offset=pagination.offset,
    )
    return paginate([FileEntryResponse.model_validate(i) for i in items], total, pagination)


@router.get(
    "/{repository_id}/files/content",
    operation_id="get_repository_file_content",
    response_model=FileContentResponse,
    summary="Read a sandboxed line range of a repository file",
)
def get_repository_file_content(
    repository_id: str,
    path: str = Query(..., min_length=1),
    start_line: int = Query(default=1, ge=1),
    end_line: int | None = Query(default=None, ge=1),
    principal: Principal = Depends(require_scope("read")),  # noqa: B008
    svc: RepositoryService = Depends(get_repository_service),  # noqa: B008
) -> FileContentResponse:
    data = svc.get_file_content(
        repository_id,
        principal.owner_id,
        is_admin=principal.is_admin,
        path=path,
        start_line=start_line,
        end_line=end_line,
    )
    return FileContentResponse.model_validate(data)


@router.get(
    "/{repository_id}/map",
    operation_id="get_repository_map",
    response_model=RepoMapResponse,
    summary="Get the PageRank repository map",
)
def get_repository_map(
    repository_id: str,
    token_budget: int | None = Query(default=None, ge=100, le=4000),
    principal: Principal = Depends(require_scope("read")),  # noqa: B008
    svc: RepositoryService = Depends(get_repository_service),  # noqa: B008
) -> RepoMapResponse:
    return RepoMapResponse.model_validate(
        svc.get_repo_map(
            repository_id,
            principal.owner_id,
            is_admin=principal.is_admin,
            token_budget=token_budget,
        )
    )


@router.get(
    "/{repository_id}/symbols",
    operation_id="list_repository_symbols",
    response_model=PaginatedResponse[SymbolResponse],
    summary="Search and filter parsed symbols",
)
def list_repository_symbols(
    repository_id: str,
    q: str | None = Query(default=None),
    language: str | None = Query(default=None),
    symbol_type: str | None = Query(default=None),
    pagination: PaginationParams = Depends(get_pagination),  # noqa: B008
    principal: Principal = Depends(require_scope("read")),  # noqa: B008
    svc: RepositoryService = Depends(get_repository_service),  # noqa: B008
) -> PaginatedResponse[SymbolResponse]:
    items, total = svc.list_symbols(
        repository_id,
        principal.owner_id,
        is_admin=principal.is_admin,
        q=q,
        language=language,
        symbol_type=symbol_type,
        limit=pagination.limit,
        offset=pagination.offset,
    )
    return paginate([SymbolResponse.model_validate(i) for i in items], total, pagination)


@router.get(
    "/{repository_id}/symbols/{symbol_id}",
    operation_id="get_repository_symbol",
    response_model=SymbolResponse,
    summary="Get a single parsed symbol",
)
def get_repository_symbol(
    repository_id: str,
    symbol_id: str,
    principal: Principal = Depends(require_scope("read")),  # noqa: B008
    svc: RepositoryService = Depends(get_repository_service),  # noqa: B008
) -> SymbolResponse:
    return SymbolResponse.model_validate(
        svc.get_symbol(
            repository_id, symbol_id, principal.owner_id, is_admin=principal.is_admin
        )
    )


@router.get(
    "/{repository_id}/symbols/{symbol_id}/relations",
    operation_id="get_symbol_relations",
    response_model=SymbolRelationsResponse,
    summary="Get symbol callers, callees, parents, implementations, and tests",
)
def get_symbol_relations(
    repository_id: str,
    symbol_id: str,
    direction: str = Query(default="both"),
    hops: int = Query(default=1, ge=1, le=2),
    min_confidence: float = Query(default=0.0, ge=0.0, le=1.0),
    principal: Principal = Depends(require_scope("read")),  # noqa: B008
    svc: RepositoryService = Depends(get_repository_service),  # noqa: B008
) -> SymbolRelationsResponse:
    return SymbolRelationsResponse.model_validate(
        svc.get_symbol_relations(
            repository_id,
            symbol_id,
            principal.owner_id,
            is_admin=principal.is_admin,
            direction=direction,
            hops=hops,
            min_confidence=min_confidence,
        )
    )


@router.get(
    "/{repository_id}/graph",
    operation_id="get_repository_graph",
    response_model=GraphResponse,
    summary="Get capped filtered dependency graph nodes and edges",
)
def get_repository_graph(
    repository_id: str,
    file_prefix: str | None = Query(default=None),
    relationship_type: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    principal: Principal = Depends(require_scope("read")),  # noqa: B008
    svc: RepositoryService = Depends(get_repository_service),  # noqa: B008
) -> GraphResponse:
    return GraphResponse.model_validate(
        svc.get_graph(
            repository_id,
            principal.owner_id,
            is_admin=principal.is_admin,
            file_prefix=file_prefix,
            relationship_type=relationship_type,
            limit=limit,
        )
    )
