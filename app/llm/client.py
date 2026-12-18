"""LLMClient protocol, transient retry backoff, cost calculation, and JSON repair.

Keeps structured JSON extraction and retry policy uniform across Ollama, Gemini,
FakeLLM, and RecordReplayClient without vendor-specific tool-calling APIs.
"""

from __future__ import annotations

import json
import random
import re
import time
from collections.abc import Callable
from typing import Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from app.config import Settings
from app.llm.errors import LLMInvalidOutput, LLMRateLimit, LLMTimeout
from app.llm.models import LLMMessage, LLMResponse, TokenUsage

TModel = TypeVar("TModel", bound=BaseModel)

_FENCE_RE = re.compile(r"^```(?:json)?\s*\n?(.*?)\n?```\s*$", re.DOTALL | re.IGNORECASE)


class LLMClient(Protocol):
    """Minimal synchronous chat completion protocol implemented by all LLM providers."""

    model_name: str

    def complete(
        self,
        messages: list[LLMMessage],
        *,
        response_model: type[TModel] | None = None,
        temperature: float = 0.0,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        """Execute a completion request, optionally validating JSON into ``response_model``."""
        ...


def estimate_cost_usd(model: str, usage: TokenUsage, settings: Settings | None = None) -> float:
    """Compute USD cost using cloud price tables; local models always return 0.0."""
    cfg = settings or Settings()
    in_price = cfg.cloud_input_price_per_1m.get(model, 0.0)
    out_price = cfg.cloud_output_price_per_1m.get(model, 0.0)
    if in_price == 0.0 and out_price == 0.0:
        return 0.0
    cost = (usage.input_tokens * in_price + usage.output_tokens * out_price) / 1_000_000.0
    return round(cost, 8)


def call_with_transient_retry(
    fn: Callable[[], LLMResponse],
    *,
    max_retries: int = 2,
    base_delay_s: float = 0.5,
) -> tuple[LLMResponse, int]:
    """Retry ``fn`` only on LLMTimeout or LLMRateLimit using exponential backoff and jitter."""
    attempts = 0
    while True:
        try:
            return fn(), attempts
        except (LLMTimeout, LLMRateLimit):
            if attempts >= max_retries:
                raise
            delay = base_delay_s * (2**attempts) + random.uniform(0.0, 0.25)
            time.sleep(delay)
            attempts += 1


def extract_json_payload(raw_text: str) -> str:
    """Strip fences, isolate JSON object/array, and fix common LLM JSON typos."""
    stripped = raw_text.strip()
    match = _FENCE_RE.match(stripped)
    if match:
        stripped = match.group(1).strip()
    if not stripped.startswith(("{", "[")):
        start_obj = stripped.find("{")
        end_obj = stripped.rfind("}")
        if start_obj != -1 and end_obj > start_obj:
            stripped = stripped[start_obj : end_obj + 1]
    # Fix unquoted colon-inside-key typo e.g. `"objective: text"` -> `"objective": "text"`
    stripped = re.sub(
        r'([,{\[]\s*)"([A-Za-z_][A-Za-z0-9_]*):\s+([^"\n]*)"',
        r'\1"\2": "\3"',
        stripped,
    )
    # Strip trailing commas before closing brace/bracket
    return re.sub(r",(\s*[}\]])", r"\1", stripped)


def append_schema_instruction(
    messages: list[LLMMessage], response_model: type[BaseModel]
) -> list[LLMMessage]:
    """Attach a concise JSON-only schema instruction to the leading system message."""
    schema_json = json.dumps(response_model.model_json_schema(), ensure_ascii=True)
    instruction = (
        f"Respond ONLY with valid JSON matching this schema ({response_model.__name__}), "
        f"with no surrounding prose:\n{schema_json}"
    )
    if messages and messages[0].role == "system":
        merged = LLMMessage(role="system", content=f"{messages[0].content}\n\n{instruction}")
        return [merged, *messages[1:]]
    return [LLMMessage(role="system", content=instruction), *messages]


def parse_or_repair_structured(
    raw_call: Callable[[list[LLMMessage]], LLMResponse],
    messages: list[LLMMessage],
    response_model: type[TModel],
) -> LLMResponse:
    """Validate structured JSON against ``response_model`` with at most one repair prompt."""
    prompt_msgs = append_schema_instruction(messages, response_model)
    first_resp = raw_call(prompt_msgs)
    try:
        parsed = response_model.model_validate_json(extract_json_payload(first_resp.text))
        return first_resp.model_copy(update={"parsed": parsed})
    except (ValidationError, ValueError) as first_err:
        is_eof = "eof" in str(first_err).lower()
        repair_note = (
            "Your previous output was truncated before closing the JSON object. "
            "Return a COMPLETE, slightly more concise valid JSON object matching the schema "
            "(keep `claims` and `findings` brief so the full JSON fits cleanly)."
            if is_eof
            else (
                "Your previous output was invalid JSON or failed schema validation. "
                f"Fix it and return ONLY valid JSON.\nError: {first_err}"
            )
        )
        prior_text = (
            first_resp.text
            if len(first_resp.text) <= 4000
            else first_resp.text[:1500] + "\n...[truncated]..."
        )
        repair_msgs = [
            *prompt_msgs,
            LLMMessage(role="assistant", content=prior_text),
            LLMMessage(role="user", content=repair_note),
        ]
        second_resp = raw_call(repair_msgs)
        try:
            parsed = response_model.model_validate_json(extract_json_payload(second_resp.text))
        except (ValidationError, ValueError) as second_err:
            raise LLMInvalidOutput(
                f"Failed to validate {response_model.__name__} after repair: {second_err}"
            ) from second_err

        combined_usage = TokenUsage(
            input_tokens=first_resp.usage.input_tokens + second_resp.usage.input_tokens,
            output_tokens=first_resp.usage.output_tokens + second_resp.usage.output_tokens,
            total_tokens=first_resp.usage.total_tokens + second_resp.usage.total_tokens,
        )
        return second_resp.model_copy(
            update={
                "parsed": parsed,
                "usage": combined_usage,
                "latency_ms": round(first_resp.latency_ms + second_resp.latency_ms, 2),
                "cost_usd": round(first_resp.cost_usd + second_resp.cost_usd, 8),
                "retries": first_resp.retries + second_resp.retries + 1,
            }
        )
