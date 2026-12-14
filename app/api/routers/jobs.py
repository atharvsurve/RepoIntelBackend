"""Background job status and cancellation endpoints (/api/v1/jobs)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.api.deps import Principal, get_job_service, require_scope
from app.api.pagination import PaginationParams, get_pagination, paginate
from app.api.schemas.common import PaginatedResponse
from app.api.schemas.jobs import JobResponse
from app.infra.jobs import JobRecord
from app.services.job_service import JobService

router = APIRouter(prefix="/jobs", tags=["jobs"])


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


@router.get(
    "",
    operation_id="list_jobs",
    response_model=PaginatedResponse[JobResponse],
    summary="List background jobs",
)
def list_jobs(
    repository_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    pagination: PaginationParams = Depends(get_pagination),  # noqa: B008
    principal: Principal = Depends(require_scope("read")),  # noqa: B008
    svc: JobService = Depends(get_job_service),  # noqa: B008
) -> PaginatedResponse[JobResponse]:
    items, total = svc.list_jobs(
        owner_id=principal.owner_id,
        is_admin=principal.is_admin,
        repository_id=repository_id,
        status=status,
        limit=pagination.limit,
        offset=pagination.offset,
    )
    return paginate([_to_job_response(j) for j in items], total, pagination)


@router.get(
    "/{job_id}",
    operation_id="get_job",
    response_model=JobResponse,
    summary="Get background job status and progress",
)
def get_job(
    job_id: str,
    principal: Principal = Depends(require_scope("read")),  # noqa: B008
    svc: JobService = Depends(get_job_service),  # noqa: B008
) -> JobResponse:
    return _to_job_response(
        svc.get_job(job_id, principal.owner_id, is_admin=principal.is_admin)
    )


@router.post(
    "/{job_id}/cancel",
    operation_id="cancel_job",
    response_model=JobResponse,
    status_code=202,
    summary="Request cooperative cancellation of a job",
)
def cancel_job(
    job_id: str,
    principal: Principal = Depends(require_scope("write")),  # noqa: B008
    svc: JobService = Depends(get_job_service),  # noqa: B008
) -> JobResponse:
    return _to_job_response(
        svc.cancel_job(job_id, principal.owner_id, is_admin=principal.is_admin)
    )
