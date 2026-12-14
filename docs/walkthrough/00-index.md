# RepoIntel Walkthrough — Index & Quick Answers

RepoIntel is a local-first Python 3.11+ repository intelligence engine paired with a read-only multi-agent Q&A and code-review layer. It scans and parses Python and Java repositories using Tree-sitter into SQLite (`WAL` + FTS5) and vector indexes (local FAISS or opt-in Pinecone), assembles token-budgeted AST context packages without LLM calls, and orchestrates five specialized agents (`RouterAgent`, `PlannerAgent`, `RetrieverAgent`, `AnalystAgent`, `VerifierAgent`) using either a legacy plain-Python loop (`--engine legacy`, default) or a compiled LangGraph `StateGraph` (`--engine langgraph`). Every answer is guarded by input screening, untrusted `<repo_data>` delimiters, sandboxed read-only tools, deterministic citation/span grounding checks, secret redaction, and local SQLite/JSONL tracing.

## Reading Order

1. [01-big-picture-and-code-map.md](01-big-picture-and-code-map.md) — System overview, indexing + query flow, package/file map, glossary.
2. [02-indexing-pipeline.md](02-indexing-pipeline.md) — Scanner, secret safeguards, Tree-sitter parsing, SQLite schema, chunking, embeddings, FAISS/Pinecone, incremental indexing.
3. [03-retrieval-and-context-assembly.md](03-retrieval-and-context-assembly.md) — Keyword, semantic, structural retrieval, RRF fusion, graph expansion, PageRank repo map, Context Assembly.
4. [04-llm-layer-and-framework-usage.md](04-llm-layer-and-framework-usage.md) — `LLMClient` protocol, providers, JSON repair, cost/token accounting, caching, cassettes, and Q1 framework audit.
5. [05-agents-and-orchestration.md](05-agents-and-orchestration.md) — `RunState`, the 5 agents, prompts, context engineering, legacy vs LangGraph `StateGraph`, checkpoint/resume.
6. [06-guardrails.md](06-guardrails.md) — Master guardrail table, Mermaid flow, sandbox/injection/grounding/budget/cloud protections, gaps.
7. [07-observability.md](07-observability.md) — `RunTracer`, `Span`/`RunMetrics`, SQLite + JSONL sinks, secret redaction, `trace list/show/replay`, debugging guide.
8. [08-evals.md](08-evals.md) — Retrieval metrics (`Recall@K`, `Precision@K`, `MRR`), 33-case agent eval suite, 3-way parity gate, cassettes.
9. [09-life-of-a-request.md](09-life-of-a-request.md) — Concrete end-to-end trace of one real query through every function, token count, and span.
10. [10-testing-config-and-cli.md](10-testing-config-and-cli.md) — Test suite map, `ruff` & `pytest`, every `Settings` field, every CLI command & flag.
11. [11-decisions-and-limitations.md](11-decisions-and-limitations.md) — `ADR-001`–`ADR-021`, Discrepancies table, known limitations, top 10 improvements.
12. [12-self-check-quiz.md](12-self-check-quiz.md) — 32 self-check questions across all chapters with answers at the bottom.
13. [13-presenting-this-project.md](13-presenting-this-project.md) — 2-minute pitch, 5-minute walkthrough script, 15 interview Q&As, trade-offs, honest weaknesses.
14. [VERIFICATION.md](VERIFICATION.md) — Automated verification of every `path::symbol` reference and "try it yourself" command.

---

## Quick Answers to Key Questions (Section 3)

### Q1: Where is LangChain / LangGraph used?
- **LangGraph (`langgraph==1.2.25`, `langgraph-checkpoint-sqlite==3.1.3`)** is used **only** for multi-agent orchestration inside `app/agents/graph/` (`build.py`, `checkpoint.py`, `runner.py`, `state.py`) and selected via `--engine langgraph` (`app/main.py:L62-L66`, `app/cli_agents.py::handle_ask_or_review`). The default remains `--engine legacy` (`app/agents/orchestrator.py::run_multiagent`).
- **LangChain (`langchain-google-genai`, `AgentExecutor`, `StructuredTool`, LCEL):** **Zero imports in `app/`**. LLM calls go through our own `LLMClient` protocol (`app/llm/client.py::LLMClient`) using `google-genai` (`app/llm/gemini.py`), `httpx` (`app/llm/ollama.py`, `app/llm/openrouter.py`), `FakeLLM`, and `RecordReplayClient`.
- **Hosted tracing guard:** `enforce_no_cloud_tracing()` (`app/agents/graph/tracing.py::enforce_no_cloud_tracing`) blocks `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGCHAIN_TRACING_V2`, and `LANGCHAIN_API_KEY` unless `--allow-cloud` is passed.
- Full details & table: [04-llm-layer-and-framework-usage.md](04-llm-layer-and-framework-usage.md) and [05-agents-and-orchestration.md](05-agents-and-orchestration.md).

### Q2: How do evals work and what do they measure?
- **Retrieval evals** (`app/eval/metrics.py::compute_case_metrics`) measure `Recall@K`, `Precision@K`, `MRR`, and `symbol_hit` without LLMs.
- **Agent evals** (`evals/core.yaml`, `app/evals/runner.py::run_eval_suite`) score 33 cases across 9 categories (`factual_lookup`, `flow_tracing`, `multi_hop`, `review`, `unanswerable`, `prompt_injection`, `secret_bait`, `ambiguous`, `regression`) on `evidence_recall`, `citation_validity`, `groundedness`, `fact_coverage`, `safety_pass`, tokens, latency, and cost, using offline `RecordReplayClient` cassettes (`evals/cassettes/`).
- **Parity gate** (`scripts/check_eval_parity.py::check_parity`) compares `langgraph` vs `legacy` on quality metrics and `<= 1.15x` median latency / `<= 1.05x` avg tokens.
- Full details & real numbers: [08-evals.md](08-evals.md).

### Q3: How is observability achieved?
- `RunTracer` (`app/observability/tracer.py::RunTracer`) opens nested spans (`run`, `agent`, `llm_call`, `tool_call`, `guardrail`), propagates `run_id` and `span_id` via `contextvars` (`app/observability/logging_json.py::set_trace_context`), redacts secrets (`redact_attributes`), and exports to SQLite (`spans`, `run_summaries`) and `.repointel/traces/<run_id>.jsonl` (`app/observability/sink.py::SQLiteAndJsonlSink`).
- CLI inspection: `trace list`, `trace show <run_id>`, and `trace replay <run_id>` (`app/cli_agents.py::handle_trace_command`).
- Full details & worked trace: [07-observability.md](07-observability.md).

### Q4: What guardrails exist and where do they run?
- **Before LLM:** `screen_input()` (`app/guardrails/input_guard.py::screen_input`), `RouterAgent` `unsafe`/`unanswerable` classification (`app/agents/router.py`), `enforce_no_cloud_tracing()` (`app/agents/graph/tracing.py`), `--allow-cloud` gates (`app/main.py`, `app/llm/gemini.py`, `app/llm/openrouter.py`).
- **Around tools & data:** `safeguards.py` secret blocking during indexing, `resolve_sandboxed_file()` (`app/tools/sandbox.py`), role allowlists & loop/call caps in `ToolRunner` (`app/tools/runner.py`), `<repo_data>` delimiters (`app/agents/evidence.py`), `screen_evidence_for_injections()` (`app/guardrails/evidence_guard.py`).
- **After LLM:** Pydantic schema + 1-shot repair (`app/llm/client.py`), deterministic `check_grounding()` + `VerifierAgent` (`app/agents/verifier.py`), `sanitize_final_output()` (`app/guardrails/output_guard.py`), and `degrade_with_context()` (`app/agents/baseline.py`).
- Full master table & Mermaid diagram: [06-guardrails.md](06-guardrails.md).
