"""Optional SQLite-backed LLM response cache keyed by request hash.

Disabled by default during evals; when enabled, speeds up deterministic reruns
while storing entries inside the existing SQLiteStore database.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime

from pydantic import BaseModel

from app.llm.models import LLMMessage, LLMResponse
from app.storage.sqlite_store import SQLiteStore


def compute_request_hash(
    model: str,
    messages: list[LLMMessage],
    temperature: float,
    response_model: type[BaseModel] | None = None,
) -> str:
    """Build a stable SHA-256 cache/cassette key from model, messages, temperature, and schema."""
    payload = {
        "model": model,
        "temperature": round(temperature, 4),
        "schema": response_model.__name__ if response_model is not None else "",
        "messages": [m.model_dump() for m in messages],
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class LLMResponseCache:
    """Reads and writes cached LLMResponse payloads in SQLite ``llm_cache``."""

    def __init__(self, store: SQLiteStore) -> None:
        self.store = store

    def get(
        self,
        request_hash: str,
        response_model: type[BaseModel] | None = None,
    ) -> LLMResponse | None:
        """Return a cached LLMResponse if present, rehydrating ``parsed`` when requested."""
        with self.store.connect() as conn:
            row = conn.execute(
                "SELECT response_json FROM llm_cache WHERE request_hash = ?",
                (request_hash,),
            ).fetchone()
        if row is None:
            return None
        resp = LLMResponse.model_validate_json(str(row["response_json"]))
        if response_model is not None and resp.parsed is not None:
            resp = resp.model_copy(update={"parsed": response_model.model_validate(resp.parsed)})
        return resp.model_copy(update={"cached": True})

    def put(self, request_hash: str, response: LLMResponse) -> None:
        """Persist ``response`` under ``request_hash``."""
        serializable = response.model_copy(update={"cached": False})
        with self.store.connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO llm_cache(request_hash, model, response_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    request_hash,
                    response.model,
                    serializable.model_dump_json(),
                    datetime.now(UTC).isoformat(),
                ),
            )
