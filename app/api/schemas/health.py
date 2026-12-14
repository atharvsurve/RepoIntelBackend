"""Health and readiness response schemas."""

from __future__ import annotations

from pydantic import BaseModel


class HealthLiveResponse(BaseModel):
    """Liveness probe response."""

    status: str


class HealthReadyResponse(BaseModel):
    """Readiness probe response reporting dependency states."""

    status: str
    checks: dict[str, bool]
