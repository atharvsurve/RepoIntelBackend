"""Response schemas for background jobs."""

from __future__ import annotations

from pydantic import BaseModel


class JobResponse(BaseModel):
    """Public representation of a queued/running/terminal background job."""

    id: str
    type: str
    repository_id: str | None = None
    owner_id: str
    status: str
    progress: int
    stage: str
    error_message: str | None = None
    attempts: int
    max_attempts: int
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None
    updated_at: str
