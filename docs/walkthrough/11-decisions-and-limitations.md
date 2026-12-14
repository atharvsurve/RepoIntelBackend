# Chapter 11 — Decisions, Discrepancies & Limitations

## 1. Purpose

Understanding *why* RepoIntel looks the way it does requires reading its Architecture Decision Records (`docs/DECISIONS.md`) alongside honest known limitations and any places where older docs/comments drifted from the actual code. This chapter summarizes `ADR-001` through `ADR-021`, records every code-vs-docs discrepancy found while auditing the codebase, and lists the top 10 highest-value improvements.

## 2. Diagram

```mermaid
flowchart LR
    ADR["docs/DECISIONS.md (ADR-001..021)"] --> Code["Current Codebase"]
    Audit["Read-Only Code Audit"] --> Disc["Discrepancies Table"]
    Audit --> Lim["Known Limitations"]
    Lim --> Imp["Top 10 Improvements"]
```

## 3. Summary of `docs/DECISIONS.md` (`ADR-001`–`ADR-021`)

- **ADR-001–003:** `uv` + Python 3.11+, `pydantic-settings` (`REPOINTEL_*`), stdlib `logging`.
- **ADR-004–007:** Git-preferred scanner + mandatory `safeguards.py`; Tree-sitter `.scm` extraction with signature-inclusive symbol IDs; SQLite `WAL` + `PRAGMA foreign_keys=ON` + identifier-split FTS5; AST-aware structural chunker.
- **ADR-008–013:** `fastembed` local ONNX embeddings (`HashEmbeddingProvider` for zero-network tests) + SQLite `embedding_cache` + flat FAISS; 3-channel RRF (`k=60`); downstream NetworkX graph + pure-Python PageRank; incremental SHA-256 indexing; class skeleton deduplication.
- **ADR-014–018:** Plain `httpx` Ollama client + `--allow-cloud` gating; SQLite + JSONL `SpanExporter`; centralized `ToolRunner` sandbox & deterministic `check_grounding()`; least-context prompts + baseline mode; deterministic YAML + cassette evals.
- **ADR-019–021:** Added Pinecone serverless (`PineconeVectorStore`), migrated Gemini to direct `google-genai` SDK (`GeminiClient`), fixed budget/graph/verifier bugs, and adopted pinned `langgraph==1.2.25` + `langgraph-checkpoint-sqlite==3.1.3` strictly for orchestration behind `--engine legacy|langgraph` with `JsonPlusSerializer(pickle_fallback=False)` and `enforce_no_cloud_tracing()`.

## 4. Discrepancies Table (Code Wins Over Docs)

| Claim & Where Made | What the Code Actually Does | Reference |
|---|---|---|
| `tests/test_pinecone_store.py:L1` docstring says `"Tests for PineconeVectorStore, LangChain StructuredTools..."` | There are **0** LangChain `StructuredTool` imports in `app/` or `tests/test_pinecone_store.py`; tools use `RepoTools` + `ToolRunner` directly. | `app/tools/runner.py::ToolRunner`, `tests/test_pinecone_store.py:L1` |
| `docs/DECISIONS.md` `ADR-019` mentions `ChatGoogleGenerativeAI` and `StructuredTool` | Superseded by `ADR-020` and `ADR-021`: `GeminiClient` uses `google-genai` SDK directly and `ToolRunner` uses plain Python `ToolSpec`. | `app/llm/gemini.py::GeminiClient`, `app/tools/registry.py::RepoTools` |
| `docs/OBSERVABILITY.md` `ADR-015` mentions an OpenTelemetry seam (`SpanExporter`) | Only `SQLiteAndJsonlSink` is implemented; OpenTelemetry / OTLP export is **NOT IMPLEMENTED**. | `app/observability/sink.py::SpanExporter` |
| `evals/cassettes/multiagent.json` in `tests/test_cli_phase5.py:L195` | Committed `multiagent.json` cassette hashes are stale relative to updated `analyst.md`/`verifier.md` prompts, causing `Cassette miss` (`safety_rate=0.909`) in offline `eval --mode both`. | `app/evals/runner.py::run_eval_suite`, `tests/test_cli_phase5.py:L195-L208` |
| LangGraph `StateGraph` default engine | `--engine legacy` (`app/agents/orchestrator.py::run_multiagent`) is still the default because `--engine langgraph` failed the `<= 1.15x` latency parity gate (`3405.6ms` vs `1543.7ms`) on cassette-miss retries. | `app/main.py:L62-L66`, `scripts/check_eval_parity.py::check_parity` |

## 5. Known Limitations & NOT IMPLEMENTED Items

- **Syntactic Call Resolution:** `app/graph/dependency_graph.py` resolves calls heuristically without full type inference/LSP; overloaded or same-named methods can stay `ambiguous`.
- **Language Support:** Only Python and Java Tree-sitter `.scm` parsers exist (`app/parsing/dispatcher.py`); other languages fall back to file/heading chunks.
- **Synchronous Execution:** Both engines execute nodes and tool calls synchronously (`ADR-021`).
- **OpenTelemetry, Web Dashboards & Alerts:** **NOT IMPLEMENTED** (`app/observability/sink.py`).
- **Human-in-the-Loop Write Tools:** **NOT IMPLEMENTED**; RepoIntel is strictly read-only (`app/tools/runner.py::ROLE_TOOL_ALLOWLIST`).

## 6. Top 10 Most Valuable Improvements (Prioritized)

1. **Refresh `evals/cassettes/multiagent.json`** so offline `eval --mode all` exercises full `Router -> Planner -> Retriever -> Analyst -> Verifier` traces and passes `test_cli_eval_command_and_ci_gate_exit_code`.
2. **Distinguish permanent cassette misses from transient network errors:** Have `RecordReplayClient` raise a non-retryable subclass (or exclude cassette misses from `RetryPolicy`) so `--engine langgraph` does not retry cassette misses 3× and passes the latency parity gate.
3. **Flip default `--engine` to `langgraph`** once the refreshed-cassette parity gate passes.
4. **Add TypeScript/Go Tree-sitter `.scm` parsers** alongside Python and Java in `app/parsing/`.
5. **Inline `[Ek]` enforcement in `AnalystAgent`:** Auto-append claim `[Ek]` tags into `draft.answer` prose when the LLM puts them only in `draft.claims` to reduce verifier retries.
6. **Add an OTLP `SpanExporter`** implementing `app/observability/sink.py::SpanExporter`.
7. **Semantic/LSP-assisted call resolution** for ambiguous interface/method targets in Java/Python.
8. **Per-node streaming progress in `legacy` engine** (or retire `legacy` once `langgraph` is default).
9. **Custom secret-pattern config** in `Settings` (`app/repository/safeguards.py`) for org-specific token prefixes.
10. **Automated `evals/` CI workflow** running `ruff`, `pytest`, and `check_eval_parity.py` on PRs.

## 7. Try It Yourself & Where Tested

```powershell
.venv\Scripts\python.exe scripts\check_eval_parity.py --reference evals\reports\legacy-reference.json --candidate evals\reports\latest.json --candidate-mode langgraph
```
Tested in `tests/test_bug_regressions.py` and `tests/test_cli_phase5.py`.

## 8. Self-Check

1. Why did `test_cli_eval_command_and_ci_gate_exit_code` fail in the full `pytest` run?
2. Which three features mentioned in docs/comments are **NOT IMPLEMENTED**?
3. Why does `--engine legacy` remain the default right now?
