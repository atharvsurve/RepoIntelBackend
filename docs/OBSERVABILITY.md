# Observability & Tracing (`app/observability/`)

Every `ask`, `review`, and `eval` execution records structured spans and run-level metrics locally with zero external dependencies.

## Data Model (`app/observability/models.py`)
- **`Span`:** `run_id`, `span_id`, `parent_id`, `name`, `kind` (`run`, `agent`, `llm_call`, `tool_call`, `guardrail`), `start_time`, `end_time`, `duration_ms`, `status`, `attributes`.
  - `llm_call` spans capture `model`, `prompt_name`, `prompt_version` (`version@sha256`), `input_tokens`, `output_tokens`, `cost_usd`, `retries`, and `cached`.
  - `tool_call` spans capture `tool`, `args`, `ok`, `item_count`, `token_count`, `truncated`, and `error`.
- **`RunMetrics`:** `run_id`, `task`, `mode`, `stop_reason`, `total_latency_ms`, token totals, `cost_usd`, `tool_calls`, `retries`, `verifier_outcome`, and `cassette_path`.

## Storage & Exporter Interface (`app/observability/sink.py`)
- `SQLiteAndJsonlSink` implements `SpanExporter`, writing spans/metrics into SQLite (`spans`, `run_summaries` via `SQLiteStore.connect()`) and appending per-run JSONL files under `.repointel/traces/<run_id>.jsonl`.
- `JsonTraceFormatter` propagates `run_id` and `span_id` via `contextvars` and redacts secrets before writing log lines.

## LangGraph Parity, Streaming & Cloud-Tracing Guard

- **`traced_node` (`app/agents/graph/tracing.py`):** Wraps every LangGraph node inside a `RunTracer` span (`agent:<name>`, `guardrail:<name>`, `node:<name>`) recording `run_id`, `agent`, `prompt_name`, `prompt_version`, `tokens`, `latency_ms`, `cost_usd`, and `retries`. Both `--engine legacy` and `--engine langgraph` emit the same `agent:*` span schema and `RunMetrics`, so `trace list` and `trace show <run_id>` work identically.
- **Progress Streaming:** When `--engine langgraph` runs without `--json`, `graph.stream(..., stream_mode="updates")` emits concise `[progress] ...` lines to `stderr` before printing the final answer and footer.
- **Cloud Tracing Guard:** `enforce_no_cloud_tracing()` refuses to run at startup if `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGCHAIN_TRACING_V2`, or `LANGCHAIN_API_KEY` is set unless `--allow-cloud` is passed.
- **API Observability & Prometheus (`/metrics`):** Request-ID middleware (`X-Request-ID`), secret-redacted JSON access logs (`app/api/middleware.py`), typed SSE `run_events` (`EventSpanExporter`), and admin-only Prometheus metrics (`repointel_http_requests_total`, `repointel_http_request_duration_seconds`, `repointel_jobs_queue_depth`, `repointel_active_runs`).

## CLI Inspection & Replay

```powershell
uv run python -m app.main trace list --repo ./sample-project
uv run python -m app.main trace show <run_id> --repo ./sample-project
uv run python -m app.main trace replay <run_id> --repo ./sample-project
```
