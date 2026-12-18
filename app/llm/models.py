"""Pydantic message, token usage, and response models for the LLM layer.

Provides a provider-agnostic boundary so agents, cassettes, and evals never depend
on vendor-specific response payloads.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class LLMMessage(BaseModel):
    """Single chat message passed to an LLMClient."""

    role: Literal["system", "user", "assistant"]
    content: str


class TokenUsage(BaseModel):
    """Input, output, and total token counts reported or estimated for an LLM call."""

    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)


class LLMResponse(BaseModel):
    """Normalized response returned by every LLMClient implementation."""

    text: str
    parsed: Any | None = None
    usage: TokenUsage = Field(default_factory=TokenUsage)
    latency_ms: float = Field(default=0.0, ge=0.0)
    model: str
    model_version: str = ""
    cost_usd: float = Field(default=0.0, ge=0.0)
    actual_cost_usd: float | None = None
    usage_is_estimated: bool = False
    provider: str = ""
    request_id: str = ""
    finish_reason: str = ""
    ttft_ms: float | None = None
    temperature_effective: float | None = None
    cached: bool = False
    retries: int = Field(default=0, ge=0)
