# Architectural Decisions

Short records of key design and engineering decisions made while building RepoIntel.

---

## ADR-001: Local Environment & Packaging (`uv`, Python 3.11+, `hatchling`)
- **Decision:** Use `uv` with `pyproject.toml` (`requires-python = ">=3.11"`) and a project-local `.venv`.
- **Rationale:** System Python may be older (3.10) or shared; `uv` manages Python 3.11+ and lockfiles strictly inside the project directory without polluting global site-packages.

## ADR-002: Typed Configuration via `pydantic-settings`
- **Decision:** Centralize all runtime, indexing, retrieval, and budget parameters in `app/config.py` using `Settings(BaseSettings)` with `REPOINTEL_` env overrides.
- **Rationale:** Keeps defaults explicit, validated at startup, and easy to override cleanly in tests and CLI invocations.

## ADR-003: Standard Library Logging
- **Decision:** Use Python's built-in `logging` under the `app` logger namespace (`app/logging_config.py`) rather than third-party logging frameworks.
- **Rationale:** Minimal dependencies, zero runtime overhead, predictable formatting, and easy per-module filtering.

## ADR-004: Git-Preferred Discovery with Filesystem Fallback & Mandatory Safeguards
- **Decision:** Prefer `git ls-files` when Git is present and fall back cleanly to `os.walk` + `pathspec`; run sensitive-file filename and content checks unconditionally on every candidate before hashing/indexing.
- **Rationale:** Matches Git's exact ignore semantics where available, remains 100% functional outside Git repositories, and prevents secrets from ever entering SQLite, FTS5, or embeddings.

## ADR-005: Tree-sitter `.scm` Queries & Signature-Inclusive Symbol IDs
- **Decision:** Extract symbols via `tree-sitter` `.scm` query files (`QueryCursor.matches`), compute symbol IDs using `language|file_path|symbol_type|qualified_name|signature`, and mark parsed call relationships as `unresolved` with explicit confidence scores.
- **Rationale:** Keeps extraction declarative and maintainable across languages, guarantees unique stable IDs across Java overloads and duplicate method names, and avoids false claims of semantic call-graph precision.

## ADR-006: SQLite WAL + Identifier-Split FTS5
- **Decision:** Enforce `PRAGMA foreign_keys=ON` and `WAL` mode on every SQLite connection, track schema via `user_version`, and store both raw identifiers and split camelCase/snake_case tokens in `fts_entries`.
- **Rationale:** Guarantees referential integrity on cascading deletes/re-indexes while enabling exact-symbol and natural-language keyword queries without extra search servers.

## ADR-007: AST-Aware Structural Chunker
- **Decision:** Chunk code by parsed AST boundaries (one chunk per method/function, skeleton-only class chunks, module top-level chunks, heading/statement splits for Markdown/SQL/YAML) rather than fixed sliding windows.
- **Rationale:** Preserves syntactic completeness, avoids truncating mid-method, and keeps embedding headers rich with file path, qualified name, signature, and docstring.

## ADR-008: Local Embeddings (`fastembed`), SQLite Cache & Flat FAISS Index
- **Decision:** Use `fastembed` (ONNX Runtime) as the default local embedding backend alongside a deterministic `HashEmbeddingProvider` for zero-network tests, cache vectors in SQLite by `(content_hash, model_name, model_version)`, and use exact `faiss.IndexIDMap2(faiss.IndexFlatIP)` as a rebuildable derived index.
- **Rationale:** `fastembed` runs locally on CPU without PyTorch bloat; SQLite caching prevents redundant embedding work; flat exact search avoids approximate index drift on codebases.

## ADR-009: Three-Channel RRF Fusion + Optional Cross-Encoder Reranker
- **Decision:** Combine keyword (FTS5), semantic (FAISS), and structural (query-identifier/path extraction) via Reciprocal Rank Fusion (`k=60`), keeping graph expansion downstream of top fused seeds and keeping cross-encoder reranking disabled behind config.
- **Rationale:** Natural-language queries lack explicit graph seed nodes before initial retrieval, while fusing exact structural matches with FTS5 and dense vectors raises both Recall@K and MRR cleanly.

## ADR-010: Downstream Graph Expansion & Pure-Python PageRank Map
- **Decision:** Run 1–2 hop NetworkX expansion only on top RRF seeds with hop/edge/confidence decay, and use NetworkX's pure-Python power-iteration PageRank (`_pagerank_python`) for repo maps.
- **Rationale:** Avoids pulling in `scipy` just for PageRank on small/medium code graphs while preserving personalized query-biased ranking.

## ADR-011: Hash-Based Incremental Indexing & No-Truncation Context Assembly
- **Decision:** Detect added, modified, deleted, and renamed files via SHA-256 comparison (independent of Git), and never slice method bodies mid-way in Context Assembly (falling back to signature + docstring instead).
- **Rationale:** Works identically in non-Git directories and guarantees downstream consumers never receive syntactically broken half-methods.

## ADR-012: Class Skeleton Deduplication in Context Assembly
- **Decision:** When both a class/interface symbol and one or more of its child methods/constructors are retrieved, omit the full class body from `relevant_symbols`/`dependency_information` and record a compact class skeleton (signature, docstring, fields) under `excluded_or_summarized`.
- **Rationale:** Prevents large classes (e.g., Spring `@RestController`s) from repeating every method body and starving other relevant files of token budget while preserving field/type context.

## ADR-013: Default `fastembed` Neural Embeddings with `--provider hash` Fallback
- **Decision:** Keep `FastEmbedProvider` (`BAAI/bge-small-en-v1.5`, local ONNX) as the default `embedding_provider` in `Settings`, and reserve `HashEmbeddingProvider` (`--provider hash`) strictly for zero-network CI tests and quick smoke checks.
- **Rationale:** Real semantic embeddings map conceptual queries (such as `"creation"` to `registerCustomer`) accurately, whereas feature hashing only approximates lexical overlap.

## ADR-014: Plain `httpx` for Ollama & Optional `[cloud]` Extra for Gemini
- **Decision:** Implement `OllamaClient` directly over `httpx` (already present in the environment) and keep `google-genai` inside an optional `[project.optional-dependencies] cloud` extra gated by `--allow-cloud` and an explicit env API key.
- **Rationale:** Keeps local-first defaults lightweight without vendor SDK lock-in, prevents accidental cloud code exfiltration, and shares one uniform JSON-repair/retry pipeline.

## ADR-015: SQLite + JSONL Spans (`SpanExporter` Protocol)
- **Decision:** Persist execution spans to SQLite (`spans`, `run_summaries`) via `SQLiteStore.connect()` and per-run `.jsonl` files behind a `SpanExporter` protocol.
- **Rationale:** Enables offline `trace list` / `trace show` / `trace replay` with zero external tracing infrastructure while leaving a clean seam for OpenTelemetry export later.

## ADR-016: Centralized `ToolRunner` Sandbox & Deterministic Grounding Guardrails
- **Decision:** Enforce path sandboxing, sensitive-file blocking, role allowlists, line-boundary output caps, and loop detection inside `ToolRunner`, and validate final citations deterministically against disk lines before accepting an answer.
- **Rationale:** Centralizing security checks prevents individual tools from drifting, while deterministic citation checking catches hallucinated `[Ek]` IDs and line numbers at zero LLM cost.

## ADR-017: Deterministic State Orchestrator, Least-Context Prompts & Baseline Mode
- **Decision:** Orchestrate Router → Base Context → Planner → Retriever → Analyst ↔ Verifier (max 1 retry) via plain Python functions mutating a shared Pydantic `RunState`, framing all repo content in `<repo_data>` delimiters, and keeping a single-pass `baseline` mode alongside `multiagent`.
- **Rationale:** Explicit state transitions without agent frameworks make every failure mode and stop reason deterministic, debuggable, and directly comparable against single-pass context assembly.

## ADR-018: Deterministic Agent Evals with YAML Dataset & Replay Cassettes
- **Decision:** Declare `pyyaml` (already present transitively) to load `evals/core.yaml`, compute deterministic citation/groundedness/recall/fact/safety metrics without an LLM judge, and drive offline CI evaluation via `RecordReplayClient` cassettes.
- **Rationale:** Keeps eval gating fast, free, and reproducible while isolating optional LLM-as-judge rubric scoring behind `eval_judge_enabled=False`.

## ADR-019: Production Stack — Pinecone Vector Storage, LangGraph Orchestration & LangChain Gemini API
- **Decision:** Upgrade the production stack to:
  1) **Pinecone** (`pinecone>=10.3.0`, `PineconeVectorStore` in `app/embeddings/pinecone_store.py`) as the default vector storage backend, keeping local **FAISS** (`--vector-backend faiss`) for offline runs and hash-provider tests.
  2) **LangGraph `StateGraph`** (`build_multiagent_graph` in `app/agents/orchestrator.py`) + **LangChain `StructuredTool`** (`app/tools/langchain_tools.py`) for deployable, inspectable multi-agent orchestration over `RunState`.
  3) **Gemini API via LangChain `ChatGoogleGenerativeAI`** (`langchain-google-genai`) as the default `llm_provider="gemini"`, loading `.env` credentials (`GEMINI_API_KEY` / `GOOGLE_API_KEY` and `PINECONE_API_KEY`) via `pydantic-settings`, while retaining `FakeLLM`, `RecordReplayClient`, and optional `OllamaClient` for offline testing and local fallback.
- **Rationale:** Pinecone decouples vector storage onto managed serverless infrastructure without losing SQLite rebuildability; LangGraph `StateGraph` retains explicit node-by-node determinism, conditional retry edges, and trace observability with standard deployment ergonomics; and `ChatGoogleGenerativeAI` standardizes Gemini structured outputs and tool bindings while preserving exact offline replay parity.

## ADR-020: Direct `google-genai` SDK, Plain Orchestrator, Strict Cloud Gates & Bug Fixes (`run_591f15e2f0df`)
- **Decision:** Replace `langchain-google-genai` and `langgraph` with the official `google-genai` SDK directly inside `GeminiClient` (`app/llm/gemini.py`) and our plain-Python deterministic orchestrator (`app/agents/orchestrator.py`); gate **both** Gemini and Pinecone behind `--allow-cloud`; split cumulative vs per-call/per-agent token budgets with ~80% soft skip and 100% draft preservation; introduce `AppContext` (`app/runtime.py`) for single-init embeddings; and harden graph/assembler/repo-map filtering (clean `@Test`/`test_*` `TESTS` edges, `IMPLEMENTS` implementation promotion, multi-part sub-question decomposition, and excluding tests from main PageRank).
- **Rationale:** Removing framework wrappers restores the zero-agent-framework rule, puts retries, timeouts, `usage_metadata`, and `temperature_effective` directly under `LLMClient` control, prevents wasted budget/overruns from discarding completed drafts, eliminates 32s duplicate model loads, and stops test mocks/DTO getters from drowning core call chains (`Controller -> Service -> Impl -> Repository`).

## ADR-021: Pinned LangGraph for Orchestration Only (`langgraph==1.2.25`, `langgraph-checkpoint-sqlite==3.1.3`)
- **Decision:** Adopt `langgraph==1.2.25` (`StateGraph`) and `langgraph-checkpoint-sqlite==3.1.3` (`SqliteSaver`) strictly for multi-agent graph orchestration in `app/agents/graph/`, behind a strangler flag (`--engine legacy|langgraph`), while keeping all existing agents, prompts, `RunState`, `LLMClient` providers, `ToolRunner` sandbox, guardrails, and span/trace logging unchanged.
- **Deliberately Not Adopted:** No LangChain agents (`AgentExecutor` / `create_react_agent`), no LangChain tool-calling abstractions, no LCEL chains, no LangChain memory/retriever classes, and no LangSmith/hosted tracing (explicitly blocked at startup unless `--allow-cloud` is passed).
- **Trade-offs:** Gains native SQLite checkpointing/resume (`JsonPlusSerializer(pickle_fallback=False)`), per-node `RetryPolicy` for transient LLM errors, update streaming, and Mermaid graph export; introduces two pinned runtime dependencies and a local `.repointel/` checkpoint SQLite file containing code snippets (managed via `runs prune` and documented in `docs/SECURITY.md`).
- **Rollback:** Pass `--engine legacy` (or revert default engine in `app/main.py` / `app/cli_agents.py`) to run the original `app/agents/orchestrator.py` loop with identical `RunState` and trace schema.
- **Known Limitations & Default Engine Status:** In the Phase D three-way offline eval (`eval --mode all`), `langgraph` matched `legacy` identically on `citation_validity` (`1.0000`), `groundedness` (`0.1818`), `safety_rate` (`0.9091`), `fact_coverage` (`0.2222`), and `avg_tokens` (`989.3`), but failed the `<= 1.15x` median latency parity gate (`3405.6ms` vs `1543.7ms`) because `RetryPolicy` retried cassette-miss `LLMUnavailable` errors 3x with backoff. Per Section 8, `--engine legacy` remains the default until refreshed cassettes / live parity pass.

## ADR-022: FastAPI REST + SSE Layer over Shared Service Layer
- **Decision:** Expose RepoIntel over a versioned FastAPI (`/api/v1`) REST + SSE API backed by `app/services/`, with dependencies strictly flowing `api -> services -> engine & infra`.
- **Rationale:** Keeps the CLI (`app/main.py`) and HTTP API as two thin front doors over identical use-case logic, enforces Pydantic schema separation at the HTTP boundary, and loads heavy singletons (embedding model, DB, worker) once in the FastAPI `lifespan` handler.

## ADR-023: Plain `sqlite3` + `PRAGMA user_version` Migrations vs ORM (App DB)
- **Decision:** Use plain `sqlite3` with explicit repository classes and versioned SQL migrations (`PRAGMA user_version`, `PRAGMA foreign_keys=ON`, `WAL`) for the app database (`app/infra/db.py`) rather than SQLAlchemy/ORM.
- **Rationale:** Consistent with `app/storage/sqlite_store.py`, avoids heavy ORM abstractions and async-session friction, and keeps SQL queries auditable and trivial to port to Postgres later.

## ADR-024: SQLite `jobs` Table Queue vs Redis / Celery
- **Decision:** Use the app database `jobs` table with atomic conditional `UPDATE ... RETURNING` claiming and a bounded thread pool (`EMBEDDED_WORKER=true` by default, plus standalone `python -m app.worker`), instead of Redis + Celery.
- **Rationale:** Zero external broker dependencies for local/single-node deployment while preserving clean worker separation and crash recovery.

## ADR-025: Server-Sent Events (`StreamingResponse`) vs WebSockets
- **Decision:** Stream run progress (`GET /api/v1/runs/{id}/events`) over SSE (`StreamingResponse`) tailed from `run_events` with `Last-Event-ID` replay, rather than WebSockets.
- **Rationale:** Run updates are unidirectional server-to-client, reconnect natively with `Last-Event-ID`, work over standard HTTP/proxies, and pair cleanly with `fetch()` + `ReadableStream` when sending `Authorization: Bearer` headers.

## ADR-026: Single-Process v1, Scoped API Keys (`get_principal`), & Synchronous Engine
- **Decision:** Target single-process v1 (`EMBEDDED_WORKER=true`, in-memory rate limiter), authenticate via SHA-256 hashed Bearer API keys behind a single `get_principal` dependency (seam for future OAuth/OIDC), and keep the retrieval/agent engine synchronous (executed in FastAPI `def` threadpool endpoints or worker threads).
- **Rationale:** Preserves engine simplicity and determinism without rewriting Tree-sitter, SQLite, FAISS, or LangGraph internals to async, while avoiding blocking the asyncio event loop.















