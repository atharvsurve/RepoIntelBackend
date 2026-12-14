"""Request and response schemas for admin evaluation endpoints."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class StartEvalRequest(BaseModel):
    """Request payload to trigger an evaluation run."""

    dataset: str = Field(default="evals/core.yaml", min_length=1)
    mode: Literal["baseline", "multiagent", "langgraph", "both", "all"] = "both"


class EvalDatasetResponse(BaseModel):
    """Available evaluation dataset descriptor."""

    name: str
    path: str


class EvalRunResponse(BaseModel):
    """Status and optional report of an evaluation job."""

    id: str
    status: str
    progress: int
    stage: str
    error_message: str | None = None
    report: dict[str, Any] | None = None
