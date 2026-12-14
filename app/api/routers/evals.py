"""Admin evaluation endpoints (/api/v1/evals)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response

from app.api.deps import Principal, get_eval_service, require_scope
from app.api.schemas.evals import EvalDatasetResponse, EvalRunResponse, StartEvalRequest
from app.services.eval_service import EvalService

router = APIRouter(prefix="/evals", tags=["evals"])


@router.get(
    "/datasets",
    operation_id="list_eval_datasets",
    response_model=list[EvalDatasetResponse],
    summary="List available evaluation datasets (admin only)",
)
def list_eval_datasets(
    _principal: Principal = Depends(require_scope("admin")),  # noqa: B008
    svc: EvalService = Depends(get_eval_service),  # noqa: B008
) -> list[EvalDatasetResponse]:
    return [EvalDatasetResponse.model_validate(d) for d in svc.list_datasets()]


@router.post(
    "/runs",
    operation_id="start_eval_run",
    response_model=EvalRunResponse,
    status_code=202,
    summary="Start an evaluation suite run (admin only)",
)
def start_eval_run(
    body: StartEvalRequest,
    response: Response,
    principal: Principal = Depends(require_scope("admin")),  # noqa: B008
    svc: EvalService = Depends(get_eval_service),  # noqa: B008
) -> EvalRunResponse:
    job = svc.start_eval_run(
        owner_id=principal.owner_id, dataset=body.dataset, mode=body.mode
    )
    response.headers["Location"] = f"/api/v1/evals/runs/{job.id}"
    return EvalRunResponse(
        id=job.id,
        status=job.status,
        progress=job.progress,
        stage=job.stage,
        error_message=job.error_message,
    )


@router.get(
    "/runs/{eval_run_id}",
    operation_id="get_eval_run",
    response_model=EvalRunResponse,
    summary="Get evaluation run status and report (admin only)",
)
def get_eval_run(
    eval_run_id: str,
    _principal: Principal = Depends(require_scope("admin")),  # noqa: B008
    svc: EvalService = Depends(get_eval_service),  # noqa: B008
) -> EvalRunResponse:
    job, report = svc.get_eval_run(eval_run_id)
    return EvalRunResponse(
        id=job.id,
        status=job.status,
        progress=job.progress,
        stage=job.stage,
        error_message=job.error_message,
        report=report,
    )
