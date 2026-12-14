"""Google Gemini API client using the official ``google-genai`` SDK.

Owns timeouts, transient retries, structured JSON parsing/repair, exact token
accounting, effective-temperature tracking, and explicit ``--allow-cloud`` gating.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, TypeVar

from pydantic import BaseModel

from app.config import Settings
from app.llm.client import (
    call_with_transient_retry,
    estimate_cost_usd,
    parse_or_repair_structured,
)
from app.llm.errors import LLMRateLimit, LLMTimeout, LLMUnavailable
from app.llm.models import LLMMessage, LLMResponse, TokenUsage
from app.logging_config import get_logger
from app.runtime import warn_cloud_once

TModel = TypeVar("TModel", bound=BaseModel)
logger = get_logger("llm.gemini")


def _supports_native_gemini_schema(model_cls: type[BaseModel]) -> bool:
    """Return False when schema uses ``additionalProperties`` (unsupported in Developer API)."""
    schema_text = json.dumps(model_cls.model_json_schema())
    return "additionalProperties" not in schema_text


def _extract_usage(resp: Any) -> TokenUsage:
    meta = getattr(resp, "usage_metadata", None)
    if meta is None:
        return TokenUsage()
    in_tok = int(getattr(meta, "prompt_token_count", 0) or 0)
    out_tok = int(getattr(meta, "candidates_token_count", 0) or 0)
    thought_tok = int(getattr(meta, "thoughts_token_count", 0) or 0)
    total = int(getattr(meta, "total_token_count", 0) or (in_tok + out_tok + thought_tok))
    return TokenUsage(input_tokens=in_tok, output_tokens=out_tok, total_tokens=total)


class GeminiClient:
    """Gemini API client backed directly by ``google-genai`` (no agent frameworks)."""

    def __init__(self, settings: Settings | None = None, *, allow_cloud: bool = False) -> None:
        self.settings = settings or Settings()
        self.model_name = self.settings.gemini_model
        if not (allow_cloud or self.settings.allow_cloud):
            raise LLMUnavailable(
                "Gemini API is disabled; pass --allow-cloud "
                "(or set REPOINTEL_ALLOW_CLOUD=true) because it sends snippets to Google Cloud."
            )
        api_key = (
            self.settings.gemini_api_key
            or os.getenv("GEMINI_API_KEY")
            or os.getenv("GOOGLE_API_KEY")
        )
        if not api_key:
            raise LLMUnavailable(
                "GEMINI_API_KEY (or GOOGLE_API_KEY) is not set in environment or .env."
            )
        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise LLMUnavailable(
                "google-genai is not installed; run `uv sync --extra cloud`."
            ) from exc

        warn_cloud_once(
            "gemini",
            f"Sending selected repository snippets/prompts to Google Gemini ({self.model_name}).",
        )
        timeout_ms = max(1000, int(self.settings.gemini_timeout_seconds * 1000))
        self._types = types
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=timeout_ms),
        )

    def _effective_temperature(self, requested: float) -> float | None:
        if "2.5" in self.model_name:
            warn_cloud_once(
                f"gemini_temp:{self.model_name}",
                f"Model '{self.model_name}' uses fixed sampling defaults; requested "
                f"temperature={requested} may not be deterministic (use cassettes for evals).",
            )
            return None
        return requested

    def _invoke(
        self,
        messages: list[LLMMessage],
        *,
        response_model: type[TModel] | None,
        temperature: float,
        max_tokens: int,
    ) -> LLMResponse:
        types = self._types
        sys_parts = [m.content for m in messages if m.role == "system"]
        contents = [
            f"[{m.role.upper()}]\n{m.content}" if m.role != "user" else m.content
            for m in messages
            if m.role != "system"
        ]
        temp_eff = self._effective_temperature(temperature)
        cfg_kwargs: dict[str, Any] = {
            "max_output_tokens": max_tokens,
        }
        if sys_parts:
            cfg_kwargs["system_instruction"] = "\n\n".join(sys_parts)
        if temp_eff is not None:
            cfg_kwargs["temperature"] = temp_eff
        if response_model is not None:
            cfg_kwargs["response_mime_type"] = "application/json"
            if _supports_native_gemini_schema(response_model):
                cfg_kwargs["response_schema"] = response_model
        gen_cfg = types.GenerateContentConfig(**cfg_kwargs)

        def _do_call() -> LLMResponse:
            t0 = time.perf_counter()
            try:
                raw = self._client.models.generate_content(
                    model=self.model_name,
                    contents="\n\n".join(contents),
                    config=gen_cfg,
                )
            except TimeoutError as exc:
                raise LLMTimeout(f"Gemini request timed out: {exc}") from exc
            except Exception as exc:  # noqa: BLE001
                msg = str(exc).lower()
                if "timeout" in msg or "timed out" in msg or "deadline" in msg:
                    raise LLMTimeout(f"Gemini request timed out: {exc}") from exc
                if "429" in msg or "rate" in msg or "quota" in msg or "resource_exhausted" in msg:
                    raise LLMRateLimit(f"Gemini rate limited: {exc}") from exc
                raise LLMUnavailable(f"Gemini API error: {exc}") from exc

            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            usage = _extract_usage(raw)
            text = getattr(raw, "text", None) or ""
            return LLMResponse(
                text=text,
                usage=usage,
                latency_ms=elapsed_ms,
                model=self.model_name,
                model_version=self.model_name,
                cost_usd=estimate_cost_usd(self.model_name, usage, self.settings),
                temperature_effective=temp_eff,
            )

        resp, retries = call_with_transient_retry(
            _do_call, max_retries=self.settings.llm_max_retries
        )
        return resp.model_copy(update={"retries": retries})

    def complete(
        self,
        messages: list[LLMMessage],
        *,
        response_model: type[TModel] | None = None,
        temperature: float = 0.0,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        """Complete a chat prompt via ``google-genai`` with optional schema repair."""
        if response_model is None:
            return self._invoke(
                messages,
                response_model=None,
                temperature=temperature,
                max_tokens=max_tokens,
            )
        return parse_or_repair_structured(
            lambda msgs: self._invoke(
                msgs,
                response_model=response_model,
                temperature=temperature,
                max_tokens=max_tokens,
            ),
            messages,
            response_model,
        )
