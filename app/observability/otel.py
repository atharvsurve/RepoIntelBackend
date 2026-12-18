"""Optional OpenTelemetry OTLP/HTTP span exporter adapter.

Implements ``SpanExporter`` so ``RunTracer`` remains the primary tracing interface.
Disabled by default; failures are isolated so collector outages never crash runs.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime
from typing import Any

import httpx

from app.observability.models import RunMetrics, Span

logger = logging.getLogger(__name__)


def _iso_to_unix_ns(iso_ts: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_ts)
        return str(int(dt.timestamp() * 1_000_000_000))
    except ValueError:
        return "0"


def _hex_id(seed: str, length: int) -> str:
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:length]


def _to_otlp_attr(key: str, val: Any) -> dict[str, Any]:
    if isinstance(val, bool):
        return {"key": key, "value": {"boolValue": val}}
    if isinstance(val, int):
        return {"key": key, "value": {"intValue": str(val)}}
    if isinstance(val, float):
        return {"key": key, "value": {"doubleValue": val}}
    return {"key": key, "value": {"stringValue": str(val)}}


class OtlpSpanExporter:
    """Non-blocking OTLP/HTTP JSON ``SpanExporter`` with bounded batching and safe fallback."""

    def __init__(
        self,
        endpoint: str,
        *,
        service_name: str = "repointel",
        timeout_seconds: float = 5.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.endpoint = endpoint.rstrip("/")
        self.traces_url = (
            self.endpoint if self.endpoint.endswith("/v1/traces") else f"{self.endpoint}/v1/traces"
        )
        self.service_name = service_name
        self.timeout_seconds = timeout_seconds
        self._http_client = http_client
        self._buffer: list[Span] = []

    def export_span(self, span: Span) -> None:
        """Buffer span and flush in small batches; never raise on exporter failure."""
        self._buffer.append(span)
        if len(self._buffer) >= 16:
            self.flush()

    def export_run_metrics(self, metrics: RunMetrics) -> None:
        """Flush buffered spans at the end of a run."""
        self.flush()

    def flush(self) -> None:
        """Send buffered spans to the configured OTLP/HTTP endpoint safely."""
        if not self._buffer:
            return
        batch = list(self._buffer)
        self._buffer.clear()
        payload = self._build_otlp_payload(batch)
        try:
            if self._http_client is not None:
                self._http_client.post(self.traces_url, json=payload, timeout=self.timeout_seconds)
            else:
                with httpx.Client(timeout=self.timeout_seconds) as client:
                    client.post(self.traces_url, json=payload)
        except Exception as exc:  # noqa: BLE001
            logger.warning("OTLP export failed (isolated): %s", type(exc).__name__)

    def shutdown(self) -> None:
        """Flush remaining spans on graceful shutdown."""
        self.flush()

    def _build_otlp_payload(self, spans: list[Span]) -> dict[str, Any]:
        otlp_spans = []
        for sp in spans:
            item: dict[str, Any] = {
                "traceId": _hex_id(sp.run_id, 32),
                "spanId": _hex_id(sp.span_id, 16),
                "name": sp.name,
                "kind": 1,
                "startTimeUnixNano": _iso_to_unix_ns(sp.start_time),
                "endTimeUnixNano": _iso_to_unix_ns(sp.end_time),
                "attributes": [_to_otlp_attr(k, v) for k, v in sp.attributes.items()],
                "status": {"code": 2 if sp.status == "error" else 1},
            }
            if sp.parent_id:
                item["parentSpanId"] = _hex_id(sp.parent_id, 16)
            otlp_spans.append(item)

        return {
            "resourceSpans": [
                {
                    "resource": {
                        "attributes": [_to_otlp_attr("service.name", self.service_name)]
                    },
                    "scopeSpans": [
                        {
                            "scope": {"name": "repointel.observability"},
                            "spans": otlp_spans,
                        }
                    ],
                }
            ]
        }
