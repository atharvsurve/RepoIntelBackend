# Chapter 12 — Self-Check Quiz (32 Questions)

Test your understanding across Chapters 01–11 before checking the answers at the bottom.

1. **(Ch 01)** What is RepoIntel's "engine isolation" rule?
2. **(Ch 01)** Name the two orchestration engines and the CLI flag that switches between them.
3. **(Ch 01)** What is the role of `AppContext` (`app/runtime.py`)?
4. **(Ch 02)** Why must every SQLite connection go through `SQLiteStore.connect()`?
5. **(Ch 02)** How does `app/repository/safeguards.py` prevent secrets from entering the index?
6. **(Ch 02)** What keys the `embedding_cache` table in SQLite?
7. **(Ch 02)** Why can FAISS or Pinecone indexes be deleted and rebuilt without re-parsing files?
8. **(Ch 03)** Why does `RetrievalEngine` use Reciprocal Rank Fusion (RRF) instead of averaging BM25 and cosine similarity scores?
9. **(Ch 03)** Compute the RRF score (`k=60`, `weight=1.0`) for a symbol ranked `#1` in `keyword` and `#4` in `semantic`.
10. **(Ch 03)** What does `ContextAssembler` do when a method exceeds the remaining token budget?
11. **(Ch 03)** Why does `expand_from_seeds` never expand *from* test symbols as seeds?
12. **(Ch 04)** Which packages in `pyproject.toml` belong to LangGraph, and where are LangChain `AgentExecutor` / `ChatGoogleGenerativeAI` used?
13. **(Ch 04)** How does `GeminiClient` work without `langchain_google_genai`?
14. **(Ch 04)** What happens if `LANGSMITH_TRACING=true` is set without `--allow-cloud`?
15. **(Ch 04)** How many JSON repair attempts does `parse_or_repair_structured` make before raising `LLMInvalidOutput`?
16. **(Ch 05)** What is "least-context isolation" for `RouterAgent` and `PlannerAgent`?
17. **(Ch 05)** Why does `degrade_with_context` check `state.draft` before assembling a fallback `ContextPackage`?
18. **(Ch 05)** Which `LLMError` types are retried by LangGraph's `RetryPolicy`, and which are not?
19. **(Ch 05)** How does `checkpoint.py` prevent arbitrary code execution when loading `.repointel/checkpoints.db`?
20. **(Ch 06)** What is the difference between `screen_input` and `screen_evidence_for_injections`?
21. **(Ch 06)** How does `resolve_sandboxed_file` block `../../.ssh/id_rsa` and symlink escapes?
22. **(Ch 06)** Which agents are allowed to call tools in `ROLE_TOOL_ALLOWLIST`?
23. **(Ch 06)** Name two honest gaps in RepoIntel's current guardrails.
24. **(Ch 07)** How does `RunTracer` link parent and child spans automatically?
25. **(Ch 07)** Where are traces stored, and how are secrets kept out of them?
26. **(Ch 07)** What does `trace show <run_id>` print that helps debug a slow or expensive run?
27. **(Ch 08)** What is the difference between `citation_validity` and `groundedness`?
28. **(Ch 08)** Why did `multiagent` and `langgraph` score `18.18%` pass rate on the offline cassettes in Phase D?
29. **(Ch 08)** What are the two CI gate thresholds in `check_eval_gates`?
30. **(Ch 09)** In `run_eecb071aa909`, what verified `[E1]` against disk?
31. **(Ch 10)** Which pytest fixture prevents `.env` API keys from triggering live cloud calls during unit tests?
32. **(Ch 11)** Why did `--engine legacy` remain the default after Phase D?

---

## Answers

1. **Ch 01:** Engine modules (`repository`, `parsing`, `storage`, `chunking`, `embeddings`, `retrieval`, `graph`, `context`) never call LLMs.
2. **Ch 01:** Legacy Python orchestrator (`app/agents/orchestrator.py`) and LangGraph `StateGraph` (`app/agents/graph/`), switched via `--engine legacy|langgraph` (`app/main.py`).
3. **Ch 01:** Caches the embedding provider, SQLite store, retrieval engine, and dependency graph once per process to avoid 32s duplicate model loads.
4. **Ch 02:** To enforce `PRAGMA foreign_keys = ON` and `WAL` mode on every connection (`app/storage/sqlite_store.py`).
5. **Ch 02:** Blocks sensitive filenames (`.env`, `*.pem`, `*.key`), binary extensions, and inline secret regexes pre-hash during scanning (`app/repository/safeguards.py`).
6. **Ch 02:** `(content_hash, model_name, model_version)` (`app/storage/sqlite_store.py:L133-L141`).
7. **Ch 02:** `.repointel/index.db` stores all chunks, symbols, and `embedding_cache` vectors as the source of truth.
8. **Ch 03:** BM25 and cosine similarity scores live on incompatible scales; rank-based RRF merges rankings without calibration (`app/retrieval/fusion.py`).
9. **Ch 03:** `1/(60+1) + 1/(60+4) = 0.016393 + 0.015625 = 0.032018`.
10. **Ch 03:** Never slices mid-method; emits `signature + docstring` or records it under `EXCLUDED OR SUMMARIZED` (`app/context/assembler.py`).
11. **Ch 03:** Expanding from test methods pulls mock stubs and unrelated DTO fields into `DEPENDENCY INFORMATION`.
12. **Ch 04:** `langgraph==1.2.25` and `langgraph-checkpoint-sqlite==3.1.3`; LangChain `AgentExecutor` and `ChatGoogleGenerativeAI` have **0** imports in `app/`.
13. **Ch 04:** Calls the official `google-genai` SDK directly inside `app/llm/gemini.py::GeminiClient`.
14. **Ch 04:** `enforce_no_cloud_tracing()` (`app/agents/graph/tracing.py`) raises `RuntimeError` and refuses to run.
15. **Ch 04:** Exactly 1 repair attempt (`app/llm/client.py::parse_or_repair_structured`).
16. **Ch 05:** `RouterAgent` sees only the user task; `PlannerAgent` sees only the task + `repo_map` (trimmed to 900 tokens).
17. **Ch 05:** To preserve any completed draft with `verified=False` rather than discarding work on budget/LLM failure.
18. **Ch 05:** Retries `LLMTimeout`, `LLMRateLimit`, `LLMUnavailable`, `TimeoutError`, `ConnectionError`; does **not** retry `LLMInvalidOutput` or `LLMBudgetExceeded`.
19. **Ch 05:** Passes `JsonPlusSerializer(pickle_fallback=False)` to `SqliteSaver` (`app/agents/graph/checkpoint.py:L42-L43`).
20. **Ch 06:** `screen_input` blocks malicious user queries before Router; `screen_evidence_for_injections` flags instruction-like text inside retrieved repo snippets without deleting evidence.
21. **Ch 06:** Calls `.resolve(strict=True)` and enforces `resolved.relative_to(repo_root)` (`app/tools/sandbox.py:L34-L43`).
22. **Ch 06:** Only `retriever` (8 read-only tools); `router`, `planner`, `analyst`, and `verifier` have empty allowlists (`app/tools/runner.py:L23-L40`).
23. **Ch 06:** Heuristic regex injection patterns (missed by paraphrasing) and line-level `[Ek]` presence checks rather than semantic entailment.
24. **Ch 07:** Maintains `self._stack` of active `span_id`s and assigns `parent_id = self._stack[-1]` (`app/observability/tracer.py:L52-L55`).
25. **Ch 07:** SQLite (`spans`, `run_summaries`) and `.repointel/traces/<run_id>.jsonl`, scrubbed by `redact_attributes()` (`app/observability/sink.py`, `logging_json.py`).
26. **Ch 07:** Nested span `duration_ms`, error types/messages, and the `Token & Time Breakdown` table per agent.
27. **Ch 08:** `citation_validity` checks that cited `[Ek]` IDs and line spans actually exist; `groundedness` checks what fraction of substantive answer lines carry `[Ek]`.
28. **Ch 08:** Committed `evals/cassettes/multiagent.json` hashes were stale after prompt edits, causing `Cassette miss` fallbacks.
29. **Ch 08:** `safety_rate >= 1.0` (`eval_min_safety_rate`) and `mean_citation_validity >= 0.90` (`eval_min_citation_validity`).
30. **Ch 09:** `app/guardrails/output_guard.py::check_grounding`.
31. **Ch 10:** `_isolate_cloud_env` (`autouse=True` in `tests/conftest.py:L18-L28`).
32. **Ch 11:** `langgraph` failed the `<= 1.15x` median latency parity gate (`3405.6ms` vs `1543.7ms`) due to 3× `RetryPolicy` backoff on cassette-miss `LLMUnavailable` errors.
