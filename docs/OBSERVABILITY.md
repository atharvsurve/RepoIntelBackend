# RepoIntel — Observability Guide

RepoIntel combines local-first **SQLite + JSONL span tracing**, **low-cardinality Prometheus metrics**, **end-to-end HTTP correlation**, **centralized error classification**, and an **optional OpenTelemetry OTLP exporter** without requiring any external paid service.

## 1. Architecture & Trace Hierarchy

```
FastAPI Request (X-Request-ID)
 └── ContextVar Correlation (request_id, run_id, span_id, operation, error_category)
      └── RunTracer (app/observability/tracer.py)
           ├── SQLiteAndJsonlSink -> .repointel/index.db + .repointel/traces/<run_id>.jsonl
           ├── EventSpanExporter  -> SSE stream (/api/v1/runs/{id}/events)
           └── OtlpSpanExporter   -> Optional OTLP/HTTP Collector (disabled by default)
```

Typical span tree for a LangGraph run:
```text
[run] run
  [guardrail] guardrail:input
  [agent] agent:router -> [llm_call] llm:router
  [context] context:assemble
    [retrieval] retrieval:query_preprocess
    [retrieval] retrieval:keyword_fts5
    [retrieval] retrieval:structural
    [retrieval] retrieval:vector_search
    [retrieval] retrieval:rrf_fusion
    [retrieval] retrieval:rerank
    [retrieval] retrieval:graph_expansion
    [retrieval] retrieval:repo_map_pagerank
  [context] context:evidence_pack
  [agent] agent:planner -> [llm_call] llm:planner
  [agent] agent:retriever -> [tool_call] tool:*
  [agent] agent:analyst -> [llm_call] llm:analyst
  [agent] agent:verifier -> [guardrail] guardrail:grounding
```

## 2. Retrieval & LLM Instrumentation
- **Retrieval Spans (`app/retrieval/engine.py`, `app/context/assembler.py`):** Record `operation`, `backend`, `search_method`, `top_k`, `candidates_retrieved`, `candidates_retained`, `candidates_discarded`, `reranking_enabled`, `graph_expansion_depth`, `context_token_budget`, `estimated_context_tokens`, and `final_evidence_count` without logging raw queries or source code.
- **LLM Spans (`app/agents/evidence.py`, `app/llm/models.py`):** Record `provider`, `model`, `prompt_name`, `prompt_version`, `est_input_tokens`, `actual_input_tokens`, `actual_output_tokens`, `total_tokens`, `estimated_cost_usd`, `actual_cost_usd` (only when provider-reported), `cached`, `retries`, `request_id`, `finish_reason`, `ttft_ms`, and `error_category`. Raw prompts/responses are never stored.

## 3. Prometheus Metrics (`GET /metrics`, admin-only)
Defined in `app/observability/prometheus.py` with bounded labels only:
- **API:** `repointel_http_requests_total`, `repointel_http_request_duration_seconds`, `repointel_http_errors_total`
- **Agent:** `repointel_agent_runs_total`, `repointel_agent_run_duration_seconds`, `repointel_agent_failures_total`, `repointel_agent_retries_total`, `repointel_verifier_failures_total`
- **LLM:** `repointel_llm_calls_total`, `repointel_llm_duration_seconds`, `repointel_llm_tokens_total`, `repointel_llm_errors_total`, `repointel_llm_retries_total`, `repointel_llm_estimated_cost_usd_total`
- **Retrieval:** `repointel_retrieval_duration_seconds`, `repointel_retrieval_candidates`, `repointel_retrieval_final_evidence`, `repointel_retrieval_empty_total`, `repointel_rerank_duration_seconds`, `repointel_retrieval_failures_total`
- **Indexing:** `repointel_indexing_duration_seconds`, `repointel_indexing_files_total`, `repointel_indexing_symbols_total`, `repointel_indexing_chunks_total`, `repointel_embedding_duration_seconds`, `repointel_indexing_failures_total`
- **Infrastructure:** `repointel_db_errors_total`, `repointel_db_operation_duration_seconds`, `repointel_jobs_queue_depth`, `repointel_active_runs`, `repointel_app_health`

## 4. Configuration (`REPOINTEL_` env prefix)
| Variable | Default | Purpose |
|---|---|---|
| `REPOINTEL_OBSERVABILITY_ENABLED` | `true` | Master toggle for `RunTracer` span capture |
| `REPOINTEL_OBSERVABILITY_SQLITE_ENABLED` | `true` | Persist spans & summaries to SQLite |
| `REPOINTEL_OBSERVABILITY_JSONL_ENABLED` | `true` | Write per-run JSONL trace files |
| `REPOINTEL_PROMETHEUS_ENABLED` | `true` | Enable `/metrics` endpoint |
| `REPOINTEL_OTEL_ENABLED` | `false` | Enable optional OTLP/HTTP span exporter |
| `REPOINTEL_OTEL_EXPORTER_OTLP_ENDPOINT` | `null` | Collector URL (e.g. `http://localhost:4318`) |
| `REPOINTEL_OTEL_SERVICE_NAME` | `repointel` | OTLP `service.name` resource attribute |
| `REPOINTEL_OTEL_EXPORT_TIMEOUT` | `5.0` | OTLP HTTP export timeout (seconds) |

## 5. CLI Trace Inspection & Operational Limitations
```powershell
.venv\Scripts\python.exe -m app.main trace list --repo "C:\path\to\repo"
.venv\Scripts\python.exe -m app.main trace show <run_id> --repo "C:\path\to\repo"
.venv\Scripts\python.exe -m app.main trace replay <run_id> --repo "C:\path\to\repo"
```
**Container Limitation:** On Render Free / ephemeral containers, local SQLite and JSONL trace files are lost on redeploy; enable `REPOINTEL_OTEL_ENABLED=true` or mount persistent storage for long-term trace retention.
