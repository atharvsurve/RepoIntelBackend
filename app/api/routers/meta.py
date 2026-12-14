"""Metadata and usage endpoints (/api/v1/meta/providers, /api/v1/usage)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import Principal, get_settings, get_usage_service, require_scope
from app.api.schemas.meta import ProvidersMetaResponse, UsageResponse
from app.config import Settings
from app.services.usage_service import UsageService

router = APIRouter(tags=["meta"])


@router.get(
    "/meta/providers",
    operation_id="get_meta_providers",
    response_model=ProvidersMetaResponse,
    summary="Get available engines, providers, cloud policy, and default budgets",
)
def get_meta_providers(
    _principal: Principal = Depends(require_scope("read")),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> ProvidersMetaResponse:
    providers = ["ollama"]
    if settings.allow_cloud:
        if settings.gemini_api_key:
            providers.append("gemini")
        if settings.openrouter_api_key:
            providers.append("openrouter")
    return ProvidersMetaResponse(
        engines=["langgraph"],
        providers=providers,
        default_engine="langgraph",
        default_provider=settings.llm_provider,
        server_allow_cloud=settings.allow_cloud,
        default_max_run_tokens=settings.max_run_tokens,
        default_max_run_cost_usd=settings.max_run_cost_usd,
    )


@router.get(
    "/usage",
    operation_id="get_usage",
    response_model=UsageResponse,
    summary="Get token and cost usage by day and by repository",
)
def get_usage(
    principal: Principal = Depends(require_scope("read")),  # noqa: B008
    svc: UsageService = Depends(get_usage_service),  # noqa: B008
) -> UsageResponse:
    summary = svc.get_usage(owner_id=principal.owner_id, is_admin=principal.is_admin)
    return UsageResponse.model_validate(summary)
