"""Record-and-replay LLM wrapper for deterministic offline evals and CI.

Wraps any LLMClient, saving (request_hash -> response) to a JSON cassette file,
and replays from the cassette when ``replay_only=True`` or on subsequent runs.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from app.llm.cache import compute_request_hash
from app.llm.client import LLMClient
from app.llm.errors import LLMUnavailable
from app.llm.models import LLMMessage, LLMResponse

TModel = TypeVar("TModel", bound=BaseModel)


class RecordReplayClient:
    """Records live LLM responses to disk and replays them deterministically offline."""

    def __init__(
        self,
        cassette_path: Path | str,
        inner: LLMClient | None = None,
        *,
        model_name: str | None = None,
        replay_only: bool = False,
    ) -> None:
        self.cassette_path = Path(cassette_path)
        self.inner = inner
        self.replay_only = replay_only
        loaded_model, entries = self._load()
        self._entries: dict[str, dict[str, object]] = entries
        self.model_name = model_name or (
            inner.model_name if inner is not None else (loaded_model or "replay-cassette")
        )

    def _load(self) -> tuple[str | None, dict[str, dict[str, object]]]:
        if not self.cassette_path.is_file():
            return None, {}
        data = json.loads(self.cassette_path.read_text(encoding="utf-8"))
        return data.get("model_name"), dict(data.get("entries", {}))

    def _save(self) -> None:
        self.cassette_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"model_name": self.model_name, "entries": self._entries}
        self.cassette_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def complete(
        self,
        messages: list[LLMMessage],
        *,
        response_model: type[TModel] | None = None,
        temperature: float = 0.0,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        """Return recorded response for matching request hash, or record from ``inner``."""
        req_hash = compute_request_hash(self.model_name, messages, temperature, response_model)
        if req_hash in self._entries:
            resp = LLMResponse.model_validate(self._entries[req_hash])
            if response_model is not None and resp.parsed is not None:
                resp = resp.model_copy(
                    update={"parsed": response_model.model_validate(resp.parsed)}
                )
            return resp.model_copy(update={"cached": True})

        if self.replay_only or self.inner is None:
            raise LLMUnavailable(
                f"Cassette miss for hash {req_hash[:12]} in {self.cassette_path}"
            )

        resp = self.inner.complete(
            messages,
            response_model=response_model,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        self._entries[req_hash] = resp.model_dump(mode="json")
        self._save()
        return resp
