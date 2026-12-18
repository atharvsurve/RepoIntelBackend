# Chapter 07 — Observability (Q3)

## 1. Purpose

**Observability** has three pillars: **logs** (timestamped event records), **metrics** (aggregated counts, tokens, costs, and latencies), and **traces** (nested parent-child spans showing what each step did and how long it took). LLM multi-agent runs are non-deterministic and multi-step, so without observability you cannot tell why a run was slow, where tokens went, or why an answer failed. RepoIntel captures all three locally via `RunTracer` (`app/observability/tracer.py`) and persists them to SQLite and `.jsonl` files with zero external tracing servers.

## 2. Diagram

```mermaid
flowchart LR
    Code["Orchestrator / Agents / ToolRunner / Guardrails"] -->|"with tracer.span(name, kind, **attrs)"| Tracer["RunTracer<br/>app/observability/tracer.py"]
    Tracer -->|"set_trace_context(run_id, span_id)"| Logs["JsonTraceFormatter<br/>app/observability/logging_json.py"]
    Tracer -->|"redact_attributes(attrs)"| Sink["SQLiteAndJsonlSink<br/>app/observability/sink.py"]
    Sink --> DB[("SQLite: spans & run_summaries<br/>.repointel/index.db")]
    Sink --> JSONL[(".repointel/traces/&lt;run_id&gt;.jsonl")]
    DB --> CLI["trace list / show / replay<br/>app/cli_agents.py"]
```

## 3. Walkthrough of the Code

- **Models (`app/observability/models.py`):**
  - `Span`: `run_id`, `span_id` (`sp_<12hex>`), `parent_id`, `name`, `kind` (`"run" | "agent" | "llm_call" | "tool_call" | "guardrail"`), `start_time`, `end_time`, `duration_ms`, `status` (`"ok" | "error"`), `attributes: dict[str, Any]`.
  - `RunMetrics`: `run_id`, `task`, `mode`, `stop_reason`, `total_latency_ms`, `input_tokens`, `output_tokens`, `total_tokens`, `cost_usd`, `tool_calls`, `retries`, `verifier_outcome`, `cassette_path`.
- **Span Lifecycle (`app/observability/tracer.py::RunTracer`):**
  - `new_id("run_")` (`:L25-L28`) generates `run_id`; each `with tracer.span(...)` (`:L45-L88`) generates `span_id = new_id("sp_")`, pushes onto `self._stack` (automatically linking `parent_id = self._stack[-1]`), sets `contextvars` via `set_trace_context(self.run_id, span_id)`, times the block, catches/records any exception (`status = "error"`, `error_type`, `error_message`), calls `redact_attributes(attrs)`, and exports via `SQLiteAndJsonlSink`.
- **Where Spans Are Opened:**
  - Root `run` span: `app/agents/orchestrator.py:L145` (`multiagent_run`) and `app/agents/graph/runner.py:L176-L178`.
  - Agent/node spans: `app/agents/graph/tracing.py::traced_node` (LangGraph) and `app/agents/orchestrator.py` (legacy).
  - LLM call spans (`llm_call`): `app/agents/evidence.py::run_agent_llm_call` (`model`, `prompt_name`, `prompt_version`, `est_input_tokens`, `max_output_tokens`).
  - Tool call spans (`tool_call`): `app/tools/runner.py::ToolRunner.run` (`tool`, `args`, `ok`, `item_count`, `token_count`, `truncated`, `error`).
  - Guardrail spans (`guardrail`): `screen_input`, `screen_evidence_for_injections`, `check_grounding`.
- **Storage & Secret Redaction:**
  - `SQLiteAndJsonlSink` (`app/observability/sink.py:L30-L65`) inserts into SQLite `spans` and `run_summaries` (`app/storage/sqlite_store.py:L155-L185`) AND appends JSON lines to `.repointel/traces/<run_id>.jsonl`.
  - `redact_attributes()` and `JsonTraceFormatter` (`app/observability/logging_json.py`) scrub secret patterns before writing logs or span attributes.

## 4. Worked Example: Reading `trace show` Line by Line

Real output from `.venv\Scripts\python.exe -m app.main trace show run_377555e7a22d --repo tests\fixtures\synthetic_booking_repo`:
```text
[run] multiagent_run status=ok 3865.4ms (task=How are refunds handled?, mode=multiagent, engine=langgraph)
  [guardrail] guardrail:input_guard status=ok 94.8ms (run_id=run_377555e7a22d, agent=input_guard, latency_ms=94.77, tokens=0, cost_usd=0.0)
    [guardrail] guardrail:input status=ok 0.0ms (allowed=True, flags=[], reason=ok)
  [agent] agent:router status=ok 64.0ms (run_id=run_377555e7a22d, agent=router, latency_ms=64.05, tokens=268, cost_usd=0.0)
    [llm_call] llm:router status=ok 0.2ms (model=offline-eval-cassette-v1, prompt_name=router, prompt_version=1.0@1abaf50ea398, est_input_tokens=227, max_output_tokens=256)
  [agent] node:base_context status=ok 564.3ms (...)
  [agent] agent:planner status=ok 68.0ms (..., tokens=838, cost_usd=0.0)
  [agent] node:prefetch status=ok 0.8ms (...)
  [agent] agent:retriever status=error 70.6ms (..., error_type=LLMUnavailable, error_message=Cassette miss...)
  ... (retried 2 more times by RetryPolicy: 101.3ms, 104.6ms)
--- Token & Time Breakdown ---
  router     calls=1 in=253 out=15 total=268 cost=$0.00000 time=64.2ms
  planner    calls=1 in=802 out=36 total=838 cost=$0.00000 time=68.2ms
  retriever  calls=3 in=0 out=0 total=0 cost=$0.00000 time=104.8ms
```
Notice how indentation shows parent-child nesting (`multiagent_run` → `agent:router` → `llm:router`), and the footer summarizes per-agent calls, tokens, cost, and time (`app/observability/sink.py::format_span_tree`).

## 5. How to Debug Three Realistic Problems

1. **Slow run:** Run `trace show <run_id>` and check `duration_ms` on each top-level child span (`node:base_context 564.3ms` vs `agent:retriever 70.6ms + 101.3ms + 104.6ms`). Multiple `agent:retriever` error spans reveal retry backoff or repeated tool calls.
2. **Expensive run:** Check the `--- Token & Time Breakdown ---` table for which agent had high `in=`/`out=` tokens or `calls > 1`, and check `est_input_tokens` on `llm_call` spans.
3. **Wrong answer:** Check `guardrail:grounding` (`missing_ids`, `uncited_count`), `guardrail:evidence_injection` (`flagged_count`), `tool_call` spans (`item_count`, `error`), or re-run offline with `trace replay <run_id>` (`app/cli_agents.py:L181-L226`).

## 6. Design Decisions, Failure Modes & Missing Features

- **Design Decision (`ADR-015`):** `SpanExporter` protocol decouples `RunTracer` from storage so SQLite + JSONL works offline while keeping an OpenTelemetry seam.
- **What Is Missing (NOT IMPLEMENTED):**
  - **OpenTelemetry (OTLP) exporter:** Only `SQLiteAndJsonlSink` exists; no OTLP exporter is implemented (**NOT IMPLEMENTED**).
  - **Web dashboards & live alerts:** No UI dashboard or alerting webhook exists (**NOT IMPLEMENTED**); inspection is CLI-only (`trace list/show/replay`).

## 7. Try It Yourself

```powershell
.venv\Scripts\python.exe -m app.main trace list --repo tests\fixtures\synthetic_booking_repo --limit 5
.venv\Scripts\python.exe -m app.main trace show run_377555e7a22d --repo tests\fixtures\synthetic_booking_repo
```

## 8. Where It Is Tested

- `tests/test_llm_and_observability.py` — `RunTracer` nesting, secret redaction, SQLite + JSONL export, `load_run_spans`, `format_span_tree`.
- `tests/test_langgraph_features.py` — `test_streaming_and_trace_schema_parity` verifying identical `agent:*` spans across `legacy` and `langgraph`.

## 9. Self-Check

1. How does `RunTracer` know which `parent_id` to assign to an `llm_call` span?
2. Where are trace spans persisted on disk, and what prevents secrets from appearing in them?
3. How do `trace show` and `trace replay` differ?

## 10. Production Observability Extensions

- **Nested Retrieval & Context Spans:** `app/retrieval/engine.py` and `app/context/assembler.py` attach nested `retrieval:*` and `context:*` child spans via `active_span()` (`app/observability/tracer.py`).
- **Enhanced LLM Telemetry:** `app/agents/evidence.py::run_agent_llm_call` records provider, estimated vs actual tokens, cache hit/miss, finish reason, request ID, and error category without storing raw prompts.
- **Prometheus Metrics:** `app/observability/prometheus.py::ObservabilityMetrics` exposes bounded-label API, agent, LLM, retrieval, indexing, and infrastructure metrics at admin-only `GET /metrics`.
- **HTTP Correlation & Error Classification:** `app/api/middleware.py` binds `request_id` into ContextVars (`set_correlation_context`) and `app/observability/errors.py::classify_exception` maps failures to 17 canonical `ErrorCategory` values.
- **Optional OTLP Export:** `app/observability/otel.py::OtlpSpanExporter` implements `SpanExporter` for OTLP/HTTP export when `REPOINTEL_OTEL_ENABLED=true`, isolating collector failures.
- **Tests:** `tests/test_observability_prod.py` covers nested retrieval spans, LLM accounting, Prometheus `/metrics`, concurrent correlation isolation, `ErrorCategory`, and OTLP failure isolation.
