"""Response schemas for metadata and usage endpoints."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class ProvidersMetaResponse(BaseModel):
    """Available orchestration engines, LLM providers, cloud policy, and default budgets."""

    engines: list[str]
    providers: list[str]
    default_engine: str
    default_provider: str
    server_allow_cloud: bool
    default_max_run_tokens: int
    default_max_run_cost_usd: float


class UsageResponse(BaseModel):
    """Aggregated token and cost usage for the caller (or all callers for admin)."""

    total_runs: int
    total_tokens: int
    total_cost_usd: float
    by_day: list[dict[str, Any]]
    by_repository: list[dict[str, Any]]
