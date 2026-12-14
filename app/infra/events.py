"""SQLite run event store and SpanExporter adapter for live SSE streaming."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from typing import Any, Protocol

from app.infra.db import AppDatabase, utc_now_iso
from app.observability.models import RunMetrics, Span


@dataclass(frozen=True)
class RunEventRecord:
    """Single persisted run lifecycle event."""

    id: int
    run_id: str
    seq: int
    type: str
    payload: dict[str, Any]
    created_at: str


class EventStore(Protocol):
    """Protocol for appending and tailing monotonic per-run events."""

    def append(self, run_id: str, event_type: str, payload: dict[str, Any] | None = None) -> int:
        """Append an event and return its monotonic sequence number."""
        ...

    def list_after(
        self, run_id: str, *, after_seq: int = 0, limit: int = 100
    ) -> list[RunEventRecord]:
        """Return events for ``run_id`` with ``seq > after_seq``."""
        ...


def _row_to_event(row: sqlite3.Row) -> RunEventRecord:
    return RunEventRecord(
        id=int(row["id"]),
        run_id=str(row["run_id"]),
        seq=int(row["seq"]),
        type=str(row["type"]),
        payload=json.loads(str(row["payload_json"] or "{}")),
        created_at=str(row["created_at"]),
    )


class SQLiteEventStore:
    """SQLite-backed ``run_events`` store with monotonic per-run ``seq``."""

    def __init__(self, db: AppDatabase) -> None:
        self.db = db

    def append(self, run_id: str, event_type: str, payload: dict[str, Any] | None = None) -> int:
        now = utc_now_iso()
        body = json.dumps(payload or {}, ensure_ascii=True, default=str)
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(seq), 0) + 1 AS next_seq FROM run_events WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            seq = int(row["next_seq"]) if row is not None else 1
            conn.execute(
                """
                INSERT INTO run_events (run_id, seq, type, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (run_id, seq, event_type, body, now),
            )
            return seq

    def list_after(
        self, run_id: str, *, after_seq: int = 0, limit: int = 100
    ) -> list[RunEventRecord]:
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM run_events
                WHERE run_id = ? AND seq > ?
                ORDER BY seq ASC
                LIMIT ?
                """,
                (run_id, after_seq, limit),
            ).fetchall()
        return [_row_to_event(r) for r in rows]


class EventSpanExporter:
    """Maps completed ``RunTracer`` spans to safe typed ``run_events``."""

    def __init__(self, event_store: EventStore) -> None:
        self.event_store = event_store

    def export_span(self, span: Span) -> None:
        attrs = span.attributes
        if span.kind == "agent":
            agent_name = str(attrs.get("agent") or span.name.split(":", 1)[-1])
            self.event_store.append(
                span.run_id,
                "agent.completed",
                {
                    "agent": agent_name,
                    "duration_ms": span.duration_ms,
                    "tokens": attrs.get("tokens", 0),
                    "status": span.status,
                },
            )
            if agent_name == "verifier":
                self.event_store.append(
                    span.run_id,
                    "verifier.result",
                    {
                        "retries": attrs.get("retries", 0),
                        "status": span.status,
                    },
                )
        elif span.kind == "tool_call":
            self.event_store.append(
                span.run_id,
                "tool.called",
                {
                    "tool": attrs.get("tool", span.name),
                    "ok": attrs.get("ok", False),
                    "item_count": attrs.get("item_count", 0),
                },
            )
        elif span.kind == "guardrail":
            self.event_store.append(
                span.run_id,
                "guardrail.triggered",
                {
                    "guardrail": span.name,
                    "allowed": attrs.get("allowed"),
                    "valid": attrs.get("valid"),
                    "flagged_count": attrs.get("flagged_count", 0),
                },
            )

    def export_run_metrics(self, metrics: RunMetrics) -> None:
        # Terminal run.completed / run.failed / run.cancelled events are emitted by RunService.
        _ = metrics
