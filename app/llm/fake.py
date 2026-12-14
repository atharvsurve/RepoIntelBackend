"""Deterministic scripted FakeLLM double for unit and integration testing.

Allows tests to script strings, Pydantic models, dicts, or transient/fatal errors
in sequence without network calls or local model runtimes.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, TypeVar

from pydantic import BaseModel

from app.llm.client import call_with_transient_retry, parse_or_repair_structured
from app.llm.errors import LLMUnavailable
from app.llm.models import LLMMessage, LLMResponse, TokenUsage

TModel = TypeVar("TModel", bound=BaseModel)


@dataclass
class RecordedCall:
    """Captured invocation arguments for test assertions."""

    messages: list[LLMMessage]
    response_model_name: str | None
    temperature: float
    max_tokens: int


class FakeLLM:
    """Scripted LLMClient returning queued items or raising scripted exceptions."""

    def __init__(
        self,
        responses: Sequence[str | BaseModel | dict[str, Any] | Exception],
        *,
        model_name: str = "fake-llm",
        max_retries: int = 2,
    ) -> None:
        self._queue: list[str | BaseModel | dict[str, Any] | Exception] = list(responses)
        self.model_name = model_name
        self.max_retries = max_retries
        self.calls: list[RecordedCall] = []

    def _pop_next(
        self,
        messages: list[LLMMessage],
        *,
        response_model_name: str | None,
        temperature: float,
        max_tokens: int,
    ) -> LLMResponse:
        self.calls.append(
            RecordedCall(
                messages=list(messages),
                response_model_name=response_model_name,
                temperature=temperature,
                max_tokens=max_tokens,
            )
        )
        if not self._queue:
            raise LLMUnavailable("FakeLLM scripted queue exhausted")
        item = self._queue.pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, BaseModel):
            text = item.model_dump_json()
        elif isinstance(item, dict):
            import json

            text = json.dumps(item)
        else:
            text = str(item)

        in_tok = max(1, sum(len(m.content) for m in messages) // 4)
        out_tok = max(1, len(text) // 4)
        return LLMResponse(
            text=text,
            usage=TokenUsage(
                input_tokens=in_tok,
                output_tokens=out_tok,
                total_tokens=in_tok + out_tok,
            ),
            latency_ms=1.0,
            model=self.model_name,
            model_version="fake-v1",
            cost_usd=0.0,
            temperature_effective=temperature,
        )

    def complete(
        self,
        messages: list[LLMMessage],
        *,
        response_model: type[TModel] | None = None,
        temperature: float = 0.0,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        """Pop scripted responses with retry and structured-repair matching real clients."""
        schema_name = response_model.__name__ if response_model else None

        def _invoke(msgs: list[LLMMessage]) -> LLMResponse:
            resp, retries = call_with_transient_retry(
                lambda: self._pop_next(
                    msgs,
                    response_model_name=schema_name,
                    temperature=temperature,
                    max_tokens=max_tokens,
                ),
                max_retries=self.max_retries,
                base_delay_s=0.0,
            )
            return resp.model_copy(update={"retries": retries})

        if response_model is None:
            return _invoke(messages)
        return parse_or_repair_structured(_invoke, messages, response_model)
