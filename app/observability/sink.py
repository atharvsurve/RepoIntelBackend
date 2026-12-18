"""SpanExporter protocol plus SQLite and JSONL trace persistence.

Provides a clean Exporter interface (ready for future OpenTelemetry integration)
and persists local traces to SQLite and ``.repointel/traces/<run_id>.jsonl``.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from app.observability.models import RunMetrics, Span
from app.storage.sqlite_store import SQLiteStore


class SpanExporter(Protocol):
    """Interface for exporting spans and run metrics."""

    def export_span(self, span: Span) -> None:
        """Persist or forward a single completed Span."""
        ...

    def export_run_metrics(self, metrics: RunMetrics) -> None:
        """Persist or forward run-level summary metrics."""
        ...


class SQLiteAndJsonlSink:
    """Writes spans and run metrics to SQLiteStore and per-run JSONL files."""

    def __init__(
        self,
        store: SQLiteStore,
        trace_dir: Path | str,
        *,
        sqlite_enabled: bool = True,
        jsonl_enabled: bool = True,
    ) -> None:
        self.store = store
        self.trace_dir = Path(trace_dir)
        self.sqlite_enabled = sqlite_enabled
        self.jsonl_enabled = jsonl_enabled
        if self.jsonl_enabled:
            self.trace_dir.mkdir(parents=True, exist_ok=True)

    def export_span(self, span: Span) -> None:
        """Insert span into SQLite ``spans`` and/or append to ``<run_id>.jsonl``."""
        if self.sqlite_enabled:
            with self.store.connect() as conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO spans(
                        span_id, run_id, parent_id, name, kind,
                        start_time, end_time, duration_ms, status, attributes_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        span.span_id,
                        span.run_id,
                        span.parent_id,
                        span.name,
                        span.kind,
                        span.start_time,
                        span.end_time,
                        span.duration_ms,
                        span.status,
                        json.dumps(span.attributes, ensure_ascii=True),
                    ),
                )
        if self.jsonl_enabled:
            jsonl_path = self.trace_dir / f"{span.run_id}.jsonl"
            with jsonl_path.open("a", encoding="utf-8") as fh:
                fh.write(span.model_dump_json() + "\n")

    def export_run_metrics(self, metrics: RunMetrics) -> None:
        """Persist summary metrics in SQLite ``run_summaries``."""
        if not self.sqlite_enabled:
            return
        created = metrics.created_at or datetime.now(UTC).isoformat()
        with self.store.connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO run_summaries(
                    run_id, task, mode, stop_reason, total_latency_ms,
                    input_tokens, output_tokens, total_tokens, cost_usd,
                    tool_calls, retries, verifier_outcome, cassette_path, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    metrics.run_id,
                    metrics.task,
                    metrics.mode,
                    metrics.stop_reason,
                    metrics.total_latency_ms,
                    metrics.input_tokens,
                    metrics.output_tokens,
                    metrics.total_tokens,
                    metrics.cost_usd,
                    metrics.tool_calls,
                    metrics.retries,
                    metrics.verifier_outcome,
                    metrics.cassette_path,
                    created,
                ),
            )


def load_run_spans(store: SQLiteStore, run_id: str) -> list[Span]:
    """Load all spans for ``run_id`` ordered chronologically."""
    with store.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM spans WHERE run_id = ? ORDER BY start_time, span_id",
            (run_id,),
        ).fetchall()
    return [
        Span(
            run_id=str(r["run_id"]),
            span_id=str(r["span_id"]),
            parent_id=r["parent_id"],
            name=str(r["name"]),
            kind=r["kind"],
            start_time=str(r["start_time"]),
            end_time=str(r["end_time"]),
            duration_ms=float(r["duration_ms"]),
            status=r["status"],
            attributes=json.loads(str(r["attributes_json"])),
        )
        for r in rows
    ]


def list_runs(store: SQLiteStore, limit: int = 20) -> list[RunMetrics]:
    """Return recent recorded runs ordered newest first."""
    with store.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM run_summaries ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [RunMetrics.model_validate(dict(r)) for r in rows]


def format_span_tree(spans: list[Span], run_state: object | None = None) -> str:
    """Format spans as an indented execution tree plus per-agent token and time breakdown."""
    if not spans:
        return "No spans found."
    children_map: dict[str | None, list[Span]] = {}
    span_ids = {s.span_id for s in spans}
    for sp in spans:
        parent = sp.parent_id if sp.parent_id in span_ids else None
        children_map.setdefault(parent, []).append(sp)

    lines: list[str] = []

    def _walk(parent_id: str | None, depth: int) -> None:
        for sp in children_map.get(parent_id, []):
            indent = "  " * depth
            attrs = ", ".join(f"{k}={v}" for k, v in list(sp.attributes.items())[:5])
            suffix = f" ({attrs})" if attrs else ""
            lines.append(
                f"{indent}[{sp.kind}] {sp.name} status={sp.status} "
                f"{sp.duration_ms:.1f}ms{suffix}"
            )
            _walk(sp.span_id, depth + 1)

    _walk(None, 0)

    # Per-agent token & time breakdown
    by_stage: dict[str, dict[str, float]] = {}
    for sp in spans:
        if sp.kind == "llm_call":
            stage = str(sp.attributes.get("prompt_name") or sp.name.removeprefix("llm:"))
            bucket = by_stage.setdefault(
                stage, {"calls": 0, "in": 0, "out": 0, "total": 0, "ms": 0.0, "cost": 0.0}
            )
            in_t = int(sp.attributes.get("input_tokens") or 0)
            out_t = int(sp.attributes.get("output_tokens") or 0)
            tot_t = int(sp.attributes.get("total_tokens") or (in_t + out_t))
            bucket["calls"] += 1
            bucket["in"] += in_t
            bucket["out"] += out_t
            bucket["total"] += tot_t
            bucket["ms"] += sp.duration_ms
            bucket["cost"] += float(sp.attributes.get("cost_usd") or 0.0)
        elif sp.kind == "agent":
            stage = sp.name.removeprefix("agent:")
            bucket = by_stage.setdefault(
                stage, {"calls": 0, "in": 0, "out": 0, "total": 0, "ms": 0.0, "cost": 0.0}
            )
            bucket["ms"] = max(bucket["ms"], sp.duration_ms)

    if by_stage or run_state is not None:
        lines.append("\n--- Token & Time Breakdown ---")
        if by_stage:
            for stage, b in by_stage.items():
                lines.append(
                    f"  {stage:<10} calls={int(b['calls'])} in={int(b['in'])} "
                    f"out={int(b['out'])} total={int(b['total'])} "
                    f"cost=${b['cost']:.5f} time={b['ms']:.1f}ms"
                )
        elif run_state is not None and getattr(run_state, "agent_tokens", None):
            for stage, tok in run_state.agent_tokens.items():  # type: ignore[attr-defined]
                ms = run_state.agent_latencies_ms.get(stage, 0.0)  # type: ignore[attr-defined]
                lines.append(f"  {stage:<10} tokens={tok} time={ms:.1f}ms")

    ret_spans = [sp for sp in spans if sp.kind in {"retrieval", "context"}]
    err_spans = [sp for sp in spans if sp.status == "error" or "error_category" in sp.attributes]
    corr_ids = sorted(
        {
            str(sp.attributes["http_request_id"])
            for sp in spans
            if sp.attributes.get("http_request_id")
        }
    )
    if ret_spans or err_spans or corr_ids:
        lines.append("\n--- Retrieval, Correlation & Error Summary ---")
        if corr_ids:
            lines.append(f"  http_request_ids: {', '.join(corr_ids)}")
        for rsp in ret_spans:
            c_in = rsp.attributes.get("candidates_retrieved", "-")
            c_out = rsp.attributes.get(
                "candidates_retained", rsp.attributes.get("final_evidence_count", "-")
            )
            lines.append(
                f"  {rsp.name:<28} {rsp.duration_ms:>6.1f}ms retrieved={c_in} retained={c_out}"
            )
        for esp in err_spans:
            cat = esp.attributes.get("error_category", "INTERNAL_ERROR")
            lines.append(f"  ERROR [{cat}] in {esp.name}: {esp.attributes.get('error_type', '')}")

    return "\n".join(lines)
