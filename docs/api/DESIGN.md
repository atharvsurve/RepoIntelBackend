# RepoIntel API Architecture & Design (`docs/api/DESIGN.md`)

## 1. Architecture Overview

RepoIntel's FastAPI layer (`app/api/`) and CLI (`app/main.py`, `app/cli_agents.py`) are two thin front doors over a single `app/services/` layer. Dependencies flow strictly one way: **`api` / `cli` → `services` → `engine` & `infra`**. The engine never imports FastAPI or HTTP types.

```mermaid
flowchart TB
    Client["Frontend / CLI / Scripts"] -->|"/api/v1/* + Bearer Key"| MW["Middleware<br/>Request-ID, Body Limit, CORS, Access Log"]
    MW --> Routers["FastAPI Routers (app/api/routers/)<br/>Thin endpoints (def / threadpool)"]
    Routers -->|"Depends()"| Services["Service Layer (app/services/)<br/>Repository, Ingestion, Search, Run, Eval, Usage, Retention"]
    CLI["CLI (app/main.py)"] --> Services

    Services --> Infra["Infrastructure (app/infra/)<br/>App DB (SQLite), Jobs, Events, Git, Archive, Storage, RateLimit"]
    Services --> Engine["Existing Engine & Agents<br/>Scanner, Parser, Retrieval, Context, LLMClient, Graph, RunTracer"]
    Worker["Embedded / Standalone Worker (app/worker.py)"] -->|"atomic claim"| Infra
    Worker -->|"ingest / eval / run"| Services
    Services -->|"SSE tail"| Events[("run_events (SQLite)")]
```

---

## 2. Workspace Disk Layout

Each repository gets an isolated directory under `<storage_root>/workspaces/{repository_id}/`:
```text
data/workspaces/{repository_id}/
  source/           # cloned Git repo or extracted ZIP contents
  index.db          # per-repo SQLite WAL + FTS5 + symbols + chunks + spans
  faiss/            # derived FAISS index (vectors.faiss)
  checkpoints.db    # LangGraph SqliteSaver checkpoints (pickle_fallback=False)
  traces/           # per-run JSONL span logs
  metadata.json     # workspace manifest (repo_id, source_type, commit_sha)
```
Deleting a repository removes this entire directory, its app-DB rows, and (if Pinecone is enabled) its per-repository Pinecone namespace.

---

## 3. App Database Data Model (`app/infra/db.py`, `PRAGMA user_version`)

Separate from per-repository `index.db` files. Uses plain `sqlite3` with `PRAGMA foreign_keys = ON` and `WAL` mode, plus versioned SQL migrations (`app/infra/migrations/`):

- **`repositories`**: `id`, `owner_id`, `name`, `source_type` (`git|upload|local`), `source_url` (credentials stripped), `ref`, `commit_sha`, `status` (`queued|cloning|indexing|ready|failed|deleting`), `stats_json` (files, symbols, languages, skipped_sensitive), `error_message`, `created_at`, `updated_at`, `last_used_at`.
- **`jobs`**: `id`, `type` (`ingest|reindex|delete|eval|cleanup|run`), `repository_id`, `status` (`queued|running|succeeded|failed|cancelled`), `progress` (`0..100`), `stage` (short label), `payload_json`, `error_message`, `attempts`, `max_attempts`, `locked_by`, `created_at`, `started_at`, `finished_at`, `updated_at`.
- **`runs`**: `id` (`run_<12hex>`), `repository_id`, `owner_id`, `task_type` (`ask|review`), `query`, `mode` (`baseline|multiagent`), `engine` (`legacy|langgraph`), `provider`, `cloud_used` (`0|1`), `status` (`queued|running|completed|failed|cancelled`), `stop_reason`, `verified`, `verification_status`, `result_json` (answer, claims, findings, excluded_or_summarized), `tokens_total`, `tokens_by_agent_json`, `cost_usd`, `latency_ms`, `cancel_requested` (`0|1`), `created_at`, `started_at`, `finished_at`.
- **`run_events`**: `id`, `run_id`, `seq` (monotonic per `run_id`, `UNIQUE(run_id, seq)`), `type`, `payload_json`, `created_at`.
- **`api_keys`**: `id`, `name`, `key_prefix`, `key_hash` (SHA-256), `scopes_json` (`read`, `write`, `admin`), `owner_id`, `revoked_at`, `created_at`, `last_used_at`.
- **`idempotency_keys`**: `key`, `owner_id`, `method`, `path`, `request_hash`, `status_code`, `response_json`, `created_at`, `PRIMARY KEY (key, owner_id, method, path)`.
- **`usage`**: `id`, `run_id` (`UNIQUE`), `repository_id`, `owner_id`, `provider`, `cloud_used`, `tokens_total`, `tokens_by_agent_json`, `cost_usd`, `latency_ms`, `created_at`.

---

## 4. Job & Event Model

- **Job Queue (`app/infra/jobs.py`):** Workers claim jobs atomically with `UPDATE jobs SET status='running', locked_by=?, started_at=?, attempts=attempts+1 WHERE id = (SELECT id FROM jobs WHERE status='queued' ... LIMIT 1) AND status='queued' RETURNING *`. Embedded in API by default (`EMBEDDED_WORKER=true`), or standalone via `python -m app.worker`. Startup recovery marks or requeues jobs stuck in `running`.
- **Per-Repository Locking:** At most one `ingest` / `reindex` / `delete` job can be `queued` or `running` per `repository_id` (returns `409 Conflict` with `code=repository_job_conflict`). Searches/runs during `cloning`/`indexing`/`deleting` return `409` (`code=repository_not_ready`) or read the last ready index during incremental `reindex` (configurable; default `409 repository_not_ready` while `status != 'ready'`).
- **Typed `run_events`:** `run.started`, `agent.started`, `agent.completed`, `tool.called`, `evidence.added`, `guardrail.triggered`, `verifier.result`, `run.completed`, `run.failed`, `run.cancelled`. Payloads contain IDs/counts/paths only (no raw secrets or full file dumps).
- **SSE (`GET /api/v1/runs/{id}/events`):** Implemented with Starlette `StreamingResponse`, `Cache-Control: no-cache`, `X-Accel-Buffering: no`. Replays from `Last-Event-ID`, tails with short polling, sends `: heartbeat` comments, closes cleanly on terminal events or client disconnect.

---

## 5. Final Endpoint Table (`/api/v1`)

| Method & Path | `operation_id` | Purpose | Success | Scope |
|---|---|---|---|---|
| `GET /api/v1/health/live` | `health_live` | Process liveness | `200` | public |
| `GET /api/v1/health/ready` | `health_ready` | DB, storage, embedding model, worker check | `200` / `503` | public |
| `POST /api/v1/repositories` | `create_repository` | Add repository by Git URL (async ingest) | `202` | `write` |
| `POST /api/v1/repositories/upload` | `upload_repository` | Add repository by ZIP stream (async ingest) | `202` | `write` |
| `GET /api/v1/repositories` | `list_repositories` | List owned repositories (paginated, filter `status`) | `200` | `read` |
| `GET /api/v1/repositories/{repository_id}` | `get_repository` | Repository detail + stats | `200` | `read` |
| `DELETE /api/v1/repositories/{repository_id}` | `delete_repository` | Async delete (source, index, vectors, runs, checkpoints) | `202` | `write` |
| `POST /api/v1/repositories/{repository_id}/reindex` | `reindex_repository` | Incremental or `full: true` reindex job | `202` | `write` |
| `GET /api/v1/repositories/{repository_id}/files` | `list_repository_files` | Paginated file inventory (`language`, `category`) | `200` | `read` |
| `GET /api/v1/repositories/{repository_id}/files/content` | `get_repository_file_content` | Sandboxed file text by `path` + line range | `200` | `read` |
| `GET /api/v1/repositories/{repository_id}/map` | `get_repository_map` | PageRank repo map (`token_budget`) | `200` | `read` |
| `GET /api/v1/repositories/{repository_id}/symbols` | `list_repository_symbols` | Search/filter parsed symbols | `200` | `read` |
| `GET /api/v1/repositories/{repository_id}/symbols/{symbol_id}` | `get_repository_symbol` | Symbol detail | `200` | `read` |
| `GET /api/v1/repositories/{repository_id}/symbols/{symbol_id}/relations` | `get_symbol_relations` | Callers/callees/parents/impls/tests | `200` | `read` |
| `GET /api/v1/repositories/{repository_id}/graph` | `get_repository_graph` | Capped filtered graph nodes & edges | `200` | `read` |
| `POST /api/v1/repositories/{repository_id}/search` | `search_repository` | Hybrid RRF / keyword / semantic / structural search | `200` | `read` |
| `POST /api/v1/repositories/{repository_id}/context` | `build_context_package` | Assemble token-budgeted ContextPackage | `200` | `read` |
| `POST /api/v1/repositories/{repository_id}/runs` | `create_run` | Start `ask` or `review` run (async) | `202` | `write` |
| `GET /api/v1/runs` | `list_runs` | List owned runs (`repository_id`, `status`) | `200` | `read` |
| `GET /api/v1/runs/{run_id}` | `get_run` | Run detail (answer, claims, verified, stop_reason, usage) | `200` | `read` |
| `GET /api/v1/runs/{run_id}/events` | `stream_run_events` | SSE stream (`Last-Event-ID` resumable) | `200` | `read` |
| `GET /api/v1/runs/{run_id}/evidence` | `get_run_evidence` | Evidence pack (`[Ek]`, paths, lines, snippets) | `200` | `read` |
| `GET /api/v1/runs/{run_id}/trace` | `get_run_trace` | Span tree for run | `200` | `read` |
| `POST /api/v1/runs/{run_id}/cancel` | `cancel_run` | Cooperative run cancellation | `202` | `write` |
| `POST /api/v1/runs/{run_id}/resume` | `resume_run` | Resume LangGraph checkpointed run (409 if legacy) | `202` | `write` |
| `GET /api/v1/jobs` | `list_jobs` | List jobs | `200` | `read` |
| `GET /api/v1/jobs/{job_id}` | `get_job` | Job detail & progress | `200` | `read` |
| `POST /api/v1/jobs/{job_id}/cancel` | `cancel_job` | Cancel queued/running job | `202` | `write` |
| `POST /api/v1/evals/runs` | `start_eval_run` | Trigger eval suite | `202` | `admin` |
| `GET /api/v1/evals/runs/{eval_run_id}` | `get_eval_run` | Eval run status & report | `200` | `admin` |
| `GET /api/v1/evals/datasets` | `list_eval_datasets` | Available eval datasets | `200` | `admin` |
| `GET /api/v1/meta/providers` | `get_meta_providers` | Available engines, providers, cloud status, default budgets | `200` | `read` |
| `GET /api/v1/usage` | `get_usage` | Token & cost totals by day and repository | `200` | `read` |
| `GET /metrics` | `get_metrics` | Prometheus text metrics (optional internal/admin) | `200` | `admin` |

---

## 6. Schemas Layout (`app/api/schemas/`)

One module per resource, completely decoupled from DB and engine models:
- `common.py`: `PaginatedResponse[T]`, `ProblemDetail` (RFC 9457: `type`, `title`, `status`, `detail`, `code`, `request_id`, `errors`).
- `health.py`: `HealthLiveResponse`, `HealthReadyResponse`.
- `repositories.py`: `CreateRepositoryGitRequest`, `RepositoryResponse`, `FileEntryResponse`, `FileContentResponse`, `RepoMapResponse`, `SymbolResponse`, `SymbolRelationsResponse`, `GraphResponse`.
- `search.py`: `SearchRequest`, `SearchHitResponse`, `SearchResponse`, `ContextRequest`, `ContextPackageResponse`.
- `runs.py`: `CreateRunRequest`, `RunResponse`, `RunDetailResponse`, `EvidenceItemResponse`, `TraceResponse`.
- `jobs.py`: `JobResponse`.
- `evals.py`: `StartEvalRequest`, `EvalDatasetResponse`, `EvalRunResponse`.
- `meta.py`: `ProvidersMetaResponse`, `UsageResponse`.

---

## 7. Security Threat Model

- **Git Ingestion:** HTTPS-only by default (+ optional host allowlist); reject `file://`, `ssh://`, `git://`, and embedded URL credentials; resolve DNS and block private/loopback/link-local/metadata IPs before clone and across redirects; subprocess list with `GIT_TERMINAL_PROMPT=0`, `--depth`, no submodules, hooks/fsmonitor disabled, hard timeout & max clone size; token passed via single-call env askpass/header and redacted everywhere.
- **ZIP Upload:** Middleware body limit + streaming to temp file with size cap; safe extraction rejecting `..`, absolute paths, drive letters, symlinks, device files, excessive file count, total uncompressed size, and zip-bomb ratio; strip single top-level directory; normalize `/` separators; run `safeguards.py` during scan.
- **File Content Endpoint:** Uses `resolve_sandboxed_file` (`app/tools/sandbox.py`), blocking traversal, symlink escape, `.repointel/`, binary files, and sensitive filenames/secrets, capping lines and bytes.
- **Auth & Quotas:** Bearer API keys (`SHA-256` hashed in `api_keys`, scopes `read`/`write`/`admin`, `AUTH_DISABLED=true` allowed only when `ENV=dev`); per-key rate limiting + daily run/token/concurrency quotas (`429` + `Retry-After`).
- **Cloud & Tracing Policy:** Cloud providers and Pinecone blocked unless **both** server config and request `allow_cloud=true` allow them; `enforce_no_cloud_tracing` stays active.

---

## 8. Engine Seams Required (Minimal, Tested)

1. **Storage Root & `AppContext` in Indexing (`app/storage/pipeline.py`):** Accept `app_context: AppContext | None = None` in `index_repository_incremental` so the lifespan-loaded embedding model is reused; support `faiss/` subdirectory creation in `resolve_faiss_path`; expose `delete_repo_namespace` on `PineconeVectorStore` (`app/embeddings/pinecone_store.py`).
2. **Indexing Progress & Cancellation (`app/storage/pipeline.py`):** Optional `progress_callback(pct: int, stage: str)` and `cancel_check() -> bool` during `scan`, `parse`, `chunk`, `embed`, `index`, `graph`.
3. **Run Cooperative Cancellation (`app/agents/evidence.py`, `app/agents/graph/nodes.py`, `app/agents/orchestrator.py`):** Optional `cancel_check() -> bool` checked at node boundaries and before each LLM call in `run_agent_llm_call`.
4. **Live Event Emission (`app/observability/tracer.py` & `app/agents/graph/runner.py`):** Attach an API `SpanExporter` to `RunTracer` alongside `SQLiteAndJsonlSink` and wire `stream_callback` so spans and node updates emit typed `run_events` in real time.

---

## 9. CLI → Service Layer Migration

The following CLI logic in `app/main.py` and `app/cli_agents.py` will move into `app/services/` so CLI and API share one implementation:
- `index` (`app/main.py:L175-L190`) → `IngestionService.index_local_sync(...)`
- `inspect` (`app/main.py:L231-L246`) → `RepositoryService.inspect_repo(...)`
- `search` (`app/main.py:L248-L269`) → `SearchService.search(...)`
- `context` (`app/main.py:L284-L286`) → `SearchService.build_context(...)`
- `trace` (`app/main.py:L271-L282`, `app/cli_agents.py:L166-L246`) → `RunService.list_runs(...)`, `get_trace(...)`, `replay_run(...)`
- `ask` / `review` / `resume` (`app/cli_agents.py:L60-L136`, `:L270-L311`) → `RunService.execute_run_sync(...)` / `resume_run_sync(...)`
- `eval` (`app/cli_agents.py:L139-L164`) → `EvalService.run_eval(...)`

---

## 10. Scaling Notes & Known Limits (v1)

- **Single API Process (v1):** Embedded worker (`EMBEDDED_WORKER=true`), SQLite WAL app database, and in-memory token-bucket rate limiter assume one API process.
- **Horizontal Scaling Path:** Because the `jobs` table is the queue with atomic `UPDATE ... RETURNING`, standalone `python -m app.worker` processes can already run separately; scaling to multiple API replicas later only requires swapping SQLite (`app/infra/db.py`) for Postgres and the rate limiter (`app/infra/rate_limit.py`) for Redis.
