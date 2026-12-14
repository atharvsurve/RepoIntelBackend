"""Liveness and readiness health check endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.api.deps import get_db, get_settings
from app.api.schemas.health import HealthLiveResponse, HealthReadyResponse
from app.config import Settings
from app.infra.db import AppDatabase

router = APIRouter(prefix="/health", tags=["health"])


@router.get(
    "/live",
    operation_id="health_live",
    response_model=HealthLiveResponse,
    summary="Process liveness check",
)
def health_live() -> HealthLiveResponse:
    """Return 200 when the API process is alive."""
    return HealthLiveResponse(status="ok")


@router.get(
    "/ready",
    operation_id="health_ready",
    response_model=HealthReadyResponse,
    summary="Dependency readiness check",
)
def health_ready(
    request: Request,
    settings: Settings = Depends(get_settings),  # noqa: B008
    db: AppDatabase = Depends(get_db),  # noqa: B008
) -> HealthReadyResponse | JSONResponse:
    """Return 200 only when database, storage root, and embedding model are ready."""
    db_ok = False
    try:
        db_ok = db.ping()
    except Exception:  # noqa: BLE001
        db_ok = False

    storage_ok = settings.storage_root.exists() and settings.storage_root.is_dir()
    model_ready = bool(getattr(request.app.state, "model_ready", False))
    worker_ok = bool(getattr(request.app.state, "worker_ready", True))

    checks = {
        "database": db_ok,
        "storage": storage_ok,
        "embedding_model": model_ready,
        "worker": worker_ok,
    }
    all_ok = all(checks.values())
    payload = HealthReadyResponse(status="ready" if all_ok else "not_ready", checks=checks)
    if not all_ok:
        return JSONResponse(status_code=503, content=payload.model_dump())
    return payload
