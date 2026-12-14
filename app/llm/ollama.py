"""Local Ollama HTTP client using plain ``httpx`` (no vendor SDK required).

Serves as the default free, local-first LLM provider for RepoIntel Phase 2.
"""

from __future__ import annotations

import time
from typing import TypeVar

import httpx
from pydantic import BaseModel

from app.config import Settings
from app.llm.client import call_with_transient_retry, parse_or_repair_structured
from app.llm.errors import LLMRateLimit, LLMTimeout, LLMUnavailable
from app.llm.models import LLMMessage, LLMResponse, TokenUsage

TModel = TypeVar("TModel", bound=BaseModel)


class OllamaClient:
    """Synchronous Ollama ``/api/chat`` client over ``httpx``."""

    def __init__(self, settings: Settings | None = None) -> None:
        cfg = settings or Settings()
        self.base_url = cfg.ollama_base_url.rstrip("/")
        self.model_name = cfg.ollama_model
        self.timeout_seconds = cfg.ollama_timeout_seconds
        self.max_retries = cfg.llm_max_retries

    def _raw_complete(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float,
        max_tokens: int,
        json_mode: bool,
    ) -> LLMResponse:
        payload: dict[str, object] = {
            "model": self.model_name,
            "messages": [m.model_dump() for m in messages],
            "stream": False,
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        if json_mode:
            payload["format"] = "json"

        def _do_request() -> LLMResponse:
            t0 = time.perf_counter()
            try:
                with httpx.Client(timeout=self.timeout_seconds) as client:
                    resp = client.post(f"{self.base_url}/api/chat", json=payload)
            except httpx.TimeoutException as exc:
                raise LLMTimeout(f"Ollama timed out after {self.timeout_seconds}s") from exc
            except httpx.HTTPError as exc:
                raise LLMUnavailable(f"Ollama unreachable at {self.base_url}: {exc}") from exc

            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            if resp.status_code == 429:
                raise LLMRateLimit("Ollama rate limited request (HTTP 429)")
            if resp.status_code >= 500:
                raise LLMUnavailable(f"Ollama server error HTTP {resp.status_code}")
            if resp.status_code >= 400:
                raise LLMUnavailable(f"Ollama request rejected ({resp.status_code}): {resp.text}")

            data = resp.json()
            text = str(data.get("message", {}).get("content", ""))
            in_tok = int(data.get("prompt_eval_count") or 0)
            out_tok = int(data.get("eval_count") or 0)
            return LLMResponse(
                text=text,
                usage=TokenUsage(
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    total_tokens=in_tok + out_tok,
                ),
                latency_ms=elapsed_ms,
                model=self.model_name,
                model_version=str(data.get("model", self.model_name)),
                cost_usd=0.0,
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
        """Complete a chat prompt via Ollama, validating JSON if ``response_model`` is given."""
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
