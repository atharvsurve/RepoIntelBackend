"""OpenRouter HTTP client over plain ``httpx`` (OpenAI-compatible chat completions).

Requires explicit ``--allow-cloud`` opt-in and ``OPENROUTER_API_KEY`` from
environment or ``.env``, keeping retries, timeouts, and token accounting local.
"""

from __future__ import annotations

import os
import time
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel

from app.config import Settings
from app.llm.client import (
    call_with_transient_retry,
    estimate_cost_usd,
    parse_or_repair_structured,
)
from app.llm.errors import LLMRateLimit, LLMTimeout, LLMUnavailable
from app.llm.models import LLMMessage, LLMResponse, TokenUsage
from app.runtime import warn_cloud_once

TModel = TypeVar("TModel", bound=BaseModel)


class OpenRouterClient:
    """Synchronous OpenRouter ``/chat/completions`` client over ``httpx``."""

    def __init__(self, settings: Settings | None = None, *, allow_cloud: bool = False) -> None:
        self.settings = settings or Settings()
        self.base_url = self.settings.openrouter_base_url.rstrip("/")
        self.model_name = self.settings.openrouter_model
        self.timeout_seconds = self.settings.openrouter_timeout_seconds
        self.max_retries = self.settings.llm_max_retries

        if not (allow_cloud or self.settings.allow_cloud):
            raise LLMUnavailable(
                "OpenRouter API is disabled; pass --allow-cloud "
                "(or set REPOINTEL_ALLOW_CLOUD=true) because it sends snippets to OpenRouter."
            )
        api_key = self.settings.openrouter_api_key or os.getenv("OPENROUTER_API_KEY")
        if not api_key:
            raise LLMUnavailable(
                "OPENROUTER_API_KEY is not set in environment or .env."
            )
        self._api_key = api_key
        warn_cloud_once(
            "openrouter",
            f"Sending selected repository snippets/prompts to OpenRouter ({self.model_name}).",
        )

    def _raw_complete(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float,
        max_tokens: int,
        json_mode: bool,
    ) -> LLMResponse:
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/repointel",
            "X-Title": "RepoIntel",
        }
        payload: dict[str, Any] = {
            "model": self.model_name,
            "messages": [m.model_dump() for m in messages],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        def _do_request() -> LLMResponse:
            t0 = time.perf_counter()
            try:
                with httpx.Client(timeout=self.timeout_seconds) as client:
                    resp = client.post(
                        f"{self.base_url}/chat/completions",
                        headers=headers,
                        json=payload,
                    )
            except httpx.TimeoutException as exc:
                raise LLMTimeout(f"OpenRouter timed out after {self.timeout_seconds}s") from exc
            except httpx.HTTPError as exc:
                raise LLMUnavailable(f"OpenRouter unreachable: {exc}") from exc

            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            if resp.status_code == 429:
                raise LLMRateLimit(f"OpenRouter rate limited request (HTTP 429): {resp.text}")
            if resp.status_code >= 500:
                raise LLMUnavailable(f"OpenRouter server error HTTP {resp.status_code}")
            if resp.status_code >= 400:
                raise LLMUnavailable(
                    f"OpenRouter request rejected ({resp.status_code}): {resp.text}"
                )

            data = resp.json()
            choices = data.get("choices") or []
            if not choices:
                raise LLMUnavailable(f"OpenRouter returned empty choices: {data}")
            content = choices[0].get("message", {}).get("content", "")
            text = content if isinstance(content, str) else str(content)

            usage_raw = data.get("usage") or {}
            in_tok = int(usage_raw.get("prompt_tokens") or 0)
            out_tok = int(usage_raw.get("completion_tokens") or 0)
            tot_tok = int(usage_raw.get("total_tokens") or (in_tok + out_tok))
            usage = TokenUsage(input_tokens=in_tok, output_tokens=out_tok, total_tokens=tot_tok)

            raw_cost = usage_raw.get("cost")
            cost_usd = (
                float(raw_cost)
                if raw_cost is not None
                else estimate_cost_usd(self.model_name, usage, self.settings)
            )
            return LLMResponse(
                text=text,
                usage=usage,
                latency_ms=elapsed_ms,
                model=self.model_name,
                model_version=str(data.get("model", self.model_name)),
                cost_usd=cost_usd,
                temperature_effective=temperature,
            )

        response, retries = call_with_transient_retry(
            _do_request, max_retries=self.max_retries
        )
        return response.model_copy(update={"retries": retries})

    def complete(
        self,
        messages: list[LLMMessage],
        *,
        response_model: type[TModel] | None = None,
        temperature: float = 0.0,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        """Complete a chat prompt via OpenRouter, validating JSON if ``response_model`` is set."""
        if response_model is None:
            return self._raw_complete(
                messages, temperature=temperature, max_tokens=max_tokens, json_mode=False
            )
        return parse_or_repair_structured(
            lambda msgs: self._raw_complete(
                msgs, temperature=temperature, max_tokens=max_tokens, json_mode=True
            ),
            messages,
            response_model,
        )
