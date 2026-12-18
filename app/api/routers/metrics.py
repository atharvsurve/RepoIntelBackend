"""Prometheus /metrics endpoint (low-cardinality API, agent, LLM, retrieval, indexing)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.api.deps import Principal, require_scope
from app.infra.jobs import JobStore
from app.infra.runs_db import RunStore
from app.observability.prometheus import ObservabilityMetrics, get_metrics_registry

router = APIRouter(tags=["observability"])

ApiMetricsRegistry = ObservabilityMetrics


@router.get(
    "/metrics",
    operation_id="get_metrics",
    summary="Prometheus metrics endpoint (admin only)",
)
def get_metrics(
    request: Request,
    _principal: Principal = Depends(require_scope("admin")),  # noqa: B008
) -> Response:
    settings = getattr(request.app.state, "settings", None)
    if settings is not None and not getattr(settings, "prometheus_enabled", True):
        raise HTTPException(status_code=404, detail="Prometheus metrics are disabled.")
    metrics: ObservabilityMetrics = getattr(
        request.app.state, "metrics", get_metrics_registry()
    )
    job_store: JobStore = request.app.state.job_store
    run_store: RunStore = request.app.state.run_store
    metrics.queue_depth.set(job_store.queue_depth())
    metrics.active_runs.set(run_store.active_runs_count())
    metrics.app_health.set(1)
    body = generate_latest(metrics.registry)
    return Response(content=body, media_type=CONTENT_TYPE_LATEST)
