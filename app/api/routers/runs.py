"""Run lifecycle, SSE streaming, evidence, trace, cancel, and resume endpoints."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, StreamingResponse

from app.api.deps import (
    Principal,
    get_event_store,
    get_idempotency_store,
    get_run_service,
    rate_limit,
    require_scope,
)
from app.api.errors import ConflictError, ErrorCode
from app.api.pagination import PaginationParams, get_pagination, paginate
from app.api.schemas.common import PaginatedResponse
from app.api.schemas.jobs import JobResponse
from app.api.schemas.runs import (
    CreateRunRequest,
    EvidenceItemResponse,
    RunDetailResponse,
    RunResponse,
    TraceResponse,
)
from app.infra.events import SQLiteEventStore
from app.infra.repos_db import IdempotencyStore
from app.infra.runs_db import RunRecord
from app.services.run_service import RunService

router = APIRouter(tags=["runs"])

_TERMINAL_EVENTS = frozenset({"run.completed", "run.failed", "run.cancelled"})


def _to_run_response(run: RunRecord, *, job_id: str | None = None) -> RunResponse:
    return RunResponse(
        id=run.id,
        repository_id=run.repository_id,
        owner_id=run.owner_id,
        task_type=run.task_type,
        query=run.query,
        mode=run.mode,
        engine=run.engine,
        provider=run.provider,
        cloud_used=run.cloud_used,
        status=run.status,
        stop_reason=run.stop_reason,
        verified=run.verified,
        verification_status=run.verification_status,
        tokens_total=run.tokens_total,
        tokens_by_agent=run.tokens_by_agent,
        cost_usd=run.cost_usd,
        latency_ms=run.latency_ms,
        job_id=job_id,
        created_at=run.created_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
    )


def _to_run_detail(run: RunRecord) -> RunDetailResponse:
    base = _to_run_response(run).model_dump()
    res = run.result or {}
    return RunDetailResponse(
        **base,
        answer=str(res.get("answer", "")),
        claims=list(res.get("claims", [])),
        findings=list(res.get("findings", [])),
        excluded_or_summarized=list(res.get("excluded_or_summarized", [])),
        error_detail=str(res.get("error_detail", "")),
    )


@router.post(
    "/repositories/{repository_id}/runs",
    operation_id="create_run",
    response_model=RunResponse,
    status_code=202,
    summary="Start an ask or review run",
)
def create_run(
    repository_id: str,
    body: CreateRunRequest,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    principal: Principal = Depends(require_scope("write")),  # noqa: B008
    _rl: Principal = Depends(rate_limit("run")),  # noqa: B008
    svc: RunService = Depends(get_run_service),  # noqa: B008
    idem: IdempotencyStore = Depends(get_idempotency_store),  # noqa: B008
) -> RunResponse | JSONResponse:
    req_path = f"/api/v1/repositories/{repository_id}/runs"
    req_hash = idem.hash_payload(body.model_dump())
    if idempotency_key:
        hit = idem.lookup(
            key=idempotency_key, owner_id=principal.owner_id, method="POST", path=req_path
        )
        if hit is not None:
            saved_hash, code, saved_body = hit
            if saved_hash != req_hash:
                raise ConflictError(
                    "Idempotency-Key reused with different run parameters.",
                    code=ErrorCode.IDEMPOTENCY_CONFLICT,
                )
            return JSONResponse(
                status_code=code,
                content=saved_body,
                headers={"Location": f"/api/v1/runs/{saved_body['id']}"},
            )
    run, job = svc.create_run(
        repository_id=repository_id,
        owner_id=principal.owner_id,
        is_admin=principal.is_admin,
        task_type=body.task_type,
        query=body.query,
        mode=body.mode,
        engine=body.engine,
        provider=body.provider,
        budget_tokens=body.budget_tokens,
        allow_cloud=body.allow_cloud,
    )
    out = _to_run_response(run, job_id=job.id)
    if idempotency_key:
        idem.save(
            key=idempotency_key,
            owner_id=principal.owner_id,
            method="POST",
            path=req_path,
            request_hash=req_hash,
            status_code=202,
            response_body=out.model_dump(),
        )
    response.headers["Location"] = f"/api/v1/runs/{run.id}"
    return out


@router.get(
    "/runs",
    operation_id="list_runs",
    response_model=PaginatedResponse[RunResponse],
    summary="List ask/review runs",
)
def list_runs(
    repository_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    pagination: PaginationParams = Depends(get_pagination),  # noqa: B008
    principal: Principal = Depends(require_scope("read")),  # noqa: B008
    svc: RunService = Depends(get_run_service),  # noqa: B008
) -> PaginatedResponse[RunResponse]:
    items, total = svc.list_runs(
        owner_id=principal.owner_id,
        is_admin=principal.is_admin,
        repository_id=repository_id,
        status=status,
        limit=pagination.limit,
        offset=pagination.offset,
    )
    return paginate([_to_run_response(r) for r in items], total, pagination)


@router.get(
    "/runs/{run_id}",
    operation_id="get_run",
    response_model=RunDetailResponse,
    summary="Get run detail, answer, claims, verification, and usage",
)
def get_run(
    run_id: str,
    principal: Principal = Depends(require_scope("read")),  # noqa: B008
    svc: RunService = Depends(get_run_service),  # noqa: B008
) -> RunDetailResponse:
    return _to_run_detail(svc.get_run(run_id, principal.owner_id, is_admin=principal.is_admin))


@router.get(
    "/runs/{run_id}/events",
    operation_id="stream_run_events",
    summary="Stream live run lifecycle events via Server-Sent Events",
)
async def stream_run_events(
    run_id: str,
    request: Request,
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    principal: Principal = Depends(require_scope("read")),  # noqa: B008
    svc: RunService = Depends(get_run_service),  # noqa: B008
    event_store: SQLiteEventStore = Depends(get_event_store),  # noqa: B008
) -> StreamingResponse:
    await run_in_threadpool(svc.get_run, run_id, principal.owner_id, is_admin=principal.is_admin)
    start_seq = 0
    if last_event_id and last_event_id.isdigit():
        start_seq = int(last_event_id)

    async def _gen() -> AsyncIterator[str]:
        cursor = start_seq
        idle_ticks = 0
        while True:
            if await request.is_disconnected():
                break
            events = await run_in_threadpool(event_store.list_after, run_id, after_seq=cursor)
            terminal_seen = False
            for ev in events:
                cursor = ev.seq
                idle_ticks = 0
                data = json.dumps(
                    {
                        "run_id": ev.run_id,
                        "seq": ev.seq,
                        "type": ev.type,
                        "payload": ev.payload,
                        "timestamp": ev.created_at,
                    },
                    ensure_ascii=True,
                )
                yield f"id: {ev.seq}\nevent: {ev.type}\ndata: {data}\n\n"
                if ev.type in _TERMINAL_EVENTS:
                    terminal_seen = True
            if terminal_seen:
                break

            run_row = await run_in_threadpool(
                svc.get_run, run_id, principal.owner_id, is_admin=principal.is_admin
            )
            if run_row.status in {"completed", "failed", "cancelled"} and not events:
                break

            idle_ticks += 1
            if idle_ticks >= 20:
                idle_ticks = 0
                yield ": heartbeat\n\n"
            await asyncio.sleep(0.05)

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get(
    "/runs/{run_id}/evidence",
    operation_id="get_run_evidence",
    response_model=list[EvidenceItemResponse],
    summary="Get source-anchored evidence pack for a run",
)
def get_run_evidence(
    run_id: str,
    principal: Principal = Depends(require_scope("read")),  # noqa: B008
    svc: RunService = Depends(get_run_service),  # noqa: B008
) -> list[EvidenceItemResponse]:
    items = svc.get_run_evidence(run_id, principal.owner_id, is_admin=principal.is_admin)
    return [EvidenceItemResponse.model_validate(i) for i in items]


@router.get(
    "/runs/{run_id}/trace",
    operation_id="get_run_trace",
    response_model=TraceResponse,
    summary="Get span tree for a run",
)
def get_run_trace(
    run_id: str,
    principal: Principal = Depends(require_scope("read")),  # noqa: B008
    svc: RunService = Depends(get_run_service),  # noqa: B008
) -> TraceResponse:
    spans = svc.get_run_trace(run_id, principal.owner_id, is_admin=principal.is_admin)
    return TraceResponse(run_id=run_id, spans=spans)


@router.post(
    "/runs/{run_id}/cancel",
    operation_id="cancel_run",
    response_model=RunResponse,
    status_code=202,
    summary="Request cooperative cancellation of a run",
)
def cancel_run(
    run_id: str,
    principal: Principal = Depends(require_scope("write")),  # noqa: B008
    _rl: Principal = Depends(rate_limit("run")),  # noqa: B008
    svc: RunService = Depends(get_run_service),  # noqa: B008
) -> RunResponse:
    return _to_run_response(svc.cancel_run(run_id, principal.owner_id, is_admin=principal.is_admin))


@router.post(
    "/runs/{run_id}/resume",
    operation_id="resume_run",
    response_model=JobResponse,
    status_code=202,
    summary="Resume a checkpointed LangGraph run",
)
def resume_run(
    run_id: str,
    response: Response,
    principal: Principal = Depends(require_scope("write")),  # noqa: B008
    _rl: Principal = Depends(rate_limit("run")),  # noqa: B008
    svc: RunService = Depends(get_run_service),  # noqa: B008
) -> JobResponse:
    _run, job = svc.resume_run(run_id, principal.owner_id, is_admin=principal.is_admin)
    response.headers["Location"] = f"/api/v1/jobs/{job.id}"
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
