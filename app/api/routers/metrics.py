"""Prometheus /metrics endpoint (low-cardinality HTTP, job, and run metrics)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)

from app.api.deps import Principal, require_scope
from app.infra.jobs import JobStore
from app.infra.runs_db import RunStore

router = APIRouter(tags=["observability"])


class ApiMetricsRegistry:
    """Holds low-cardinality Prometheus metrics for one FastAPI app instance."""

    def __init__(self) -> None:
        self.registry = CollectorRegistry()
        self.http_requests = Counter(
            "repointel_http_requests_total",
            "Total HTTP requests by method, route template, and status.",
            ["method", "route", "status"],
            registry=self.registry,
        )
        self.http_latency = Histogram(
            "repointel_http_request_duration_seconds",
            "HTTP request latency in seconds.",
            ["method", "route"],
            registry=self.registry,
        )
        self.queue_depth = Gauge(
            "repointel_jobs_queue_depth",
            "Number of queued jobs.",
            registry=self.registry,
        )
        self.active_runs = Gauge(
            "repointel_active_runs",
            "Number of queued or running ask/review runs.",
            registry=self.registry,
        )


@router.get(
    "/metrics",
    operation_id="get_metrics",
    summary="Prometheus metrics endpoint (admin only)",
)
def get_metrics(
    request: Request,
    _principal: Principal = Depends(require_scope("admin")),  # noqa: B008
) -> Response:
    metrics: ApiMetricsRegistry = request.app.state.metrics
    job_store: JobStore = request.app.state.job_store
    run_store: RunStore = request.app.state.run_store
    metrics.queue_depth.set(job_store.queue_depth())
    metrics.active_runs.set(run_store.active_runs_count())
    body = generate_latest(metrics.registry)
    return Response(content=body, media_type=CONTENT_TYPE_LATEST)
