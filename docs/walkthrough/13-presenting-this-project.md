# Chapter 13 — Presenting This Project in Interviews

## 1. 2-Minute Pitch

> "I built **RepoIntel**, a local-first repository intelligence engine and guarded multi-agent system for Python and Java codebases. Most code-QA demos just chunk files with sliding windows and dump them into an LLM. In RepoIntel, I separated a **zero-LLM deterministic indexing and retrieval engine** from a **read-only 5-agent layer** (`Router`, `Planner`, `Retriever`, `Analyst`, `Verifier`).
>
> The engine parses code with Tree-sitter into SQLite (`WAL` + FTS5) and vector indexes (local ONNX `fastembed` + FAISS, or opt-in Pinecone), fuses keyword, semantic, and structural search with Reciprocal Rank Fusion, expands 1–2 hops on a NetworkX dependency graph, and packs complete AST spans under a strict token budget without slicing methods in half.
>
> On top of that, I implemented orchestration both as a plain-Python loop and as a **LangGraph `StateGraph`** with SQLite checkpointing/resume, per-node transient retry policies, update streaming, and strict guardrails: prompt-injection screening, `<repo_data>` untrusted delimiters, sandboxed read-only tools, deterministic `[Ek]` and disk-line grounding checks, and full SQLite/JSONL observability plus a 33-case eval suite."

## 2. 5-Minute Technical Walkthrough Script

1. **Problem & Core Invariant (45s):** Explain why engine isolation (`AGENTS.md`) matters — `index`, `search`, and `context` work deterministically offline, and `--mode baseline` vs `--mode multiagent` measures whether agents earn their token cost.
2. **Indexing & Hybrid Retrieval (75s):** Walk through `Scanner` + `safeguards.py` → Tree-sitter `.scm` → AST chunker → SQLite WAL + FTS5 + `embedding_cache` + FAISS/Pinecone → 3-channel RRF (`k=60`) → NetworkX expansion + Personalized PageRank → `ContextAssembler` (no mid-method truncation, 15% safety margin).
3. **Multi-Agent Orchestration & LangGraph (75s):** Explain least-context isolation across the 5 agents over `RunState`, and how `app/agents/graph/` adds `StateGraph`, `RetryPolicy` (transient only), `SqliteSaver` (`pickle_fallback=False`), `resume`, `runs prune`, and `enforce_no_cloud_tracing()` behind `--engine legacy|langgraph`.
4. **Guardrails, Observability & Evals (65s):** Highlight `screen_input`, `ToolRunner` sandbox, `check_grounding()`, `RunTracer` spans + `trace show`, and the 33-case YAML/cassette eval suite + parity gate.

## 3. 15 Likely Interview Questions & Code-Grounded Answers

1. **Why not just use LangChain `create_react_agent` for everything?** We wanted exact control over token budgets, 1-shot JSON repair, least-context isolation, and deterministic stop reasons (`ADR-020`, `ADR-021`). LangGraph is used strictly for graph state/checkpointing/retries, while prompts, `LLMClient`, and `ToolRunner` remain plain Python.
2. **How do you prevent prompt injection from malicious code comments?** Three layers: `screen_input()` blocks direct injections, `<repo_data>` frames code as untrusted data + `screen_evidence_for_injections()` flags it in spans, and `ToolRunner` gives agents zero write/shell tools.
3. **How do you stop an LLM from hallucinating file paths or line numbers?** `check_grounding()` (`app/guardrails/output_guard.py`) parses `[Ek]` citations and `path:start-end` spans and checks them against `evidence_locations` and actual line counts on disk.
4. **Why RRF instead of weighted score sum?** BM25 and cosine similarity have incompatible scales; `1/(k + rank)` (`app/retrieval/fusion.py`) is parameter-light and scale-invariant.
5. **How do you avoid cutting methods in half when packing context?** `ContextAssembler` (`app/context/assembler.py`) includes full `[start_line..end_line]` AST spans or falls back to `signature + docstring` under `EXCLUDED OR SUMMARIZED`.
6. **What happens if a run hits its token budget or the LLM goes down mid-way?** `degrade_with_context()` (`app/agents/baseline.py`) preserves any completed `draft` (`verified=False`) or returns the engine's `ContextPackage` instead of throwing away work.
7. **How does checkpoint/resume stay safe from deserialization attacks?** `app/agents/graph/checkpoint.py` passes `JsonPlusSerializer(pickle_fallback=False)` to `SqliteSaver`, explicitly disabling pickle.
8. **How do you prevent accidental cloud data leakage?** `--allow-cloud` is required for Gemini, OpenRouter, Pinecone, and LangSmith/LangChain tracing env vars (`enforce_no_cloud_tracing()`), and `safeguards.py` blocks `.env`/keys at index time.
9. **Why did you keep `--engine legacy` as default after building LangGraph?** Our Phase D parity gate (`scripts/check_eval_parity.py`) caught that `RetryPolicy` retrying cassette-miss `LLMUnavailable` errors pushed median latency above `1.15x` legacy (`3405.6ms` vs `1543.7ms`).
10. **How do you debug a slow or expensive agent run?** Run `trace show <run_id>` (`app/cli_agents.py`) to inspect the nested `RunTracer` span tree and per-agent token/latency breakdown.
11. **How does incremental indexing avoid re-embedding unchanged files?** SHA-256 file hashes skip unchanged files (`app/storage/pipeline.py`), and `embedding_cache` keys vectors by `(content_hash, model_name, model_version)`.
12. **How did you fix the retriever repeated-tool-call loop?** `prefetch_sub_questions` and `RetrieverAgent` (`app/agents/retriever.py`) reuse existing `base_context` `[Ek]` IDs, mark `PlanStep.status`, block duplicate `(tool, args)` calls, and fall back once to `search_code`.
13. **How do you evaluate an agent without paying for LLM calls on every CI run?** `RecordReplayClient` (`app/llm/cassette.py`) replays recorded JSON responses by prompt+model hash across the 33-case `evals/core.yaml` benchmark.
14. **What is the biggest limitation of your dependency graph?** Tree-sitter call resolution is syntactic without full type inference/LSP, so same-named methods can be `ambiguous` (tracked explicitly via `confidence` and `resolution_status`).
15. **Where would you add human-in-the-loop approval if you added write tools?** Place an `interrupt_before` / `approval_gate` node after `verifier`/`output_guard` and before any write node, backed by `SqliteSaver` and `resume --run-id`.

## 4. Trade-offs You Can Defend & Honest Weaknesses

- **Defendable Trade-offs:** Synchronous execution for debuggability; SQLite source-of-truth + rebuildable vector stores; strangler `--engine` flag gated by automated parity checks; deterministic regex/span guardrails before LLM judges.
- **Honest Weaknesses:** Stale `evals/cassettes/multiagent.json` hashes currently fail `test_cli_eval_command_and_ci_gate_exit_code`; regex injection guards are heuristic; Python/Java only; no OTLP exporter or web UI yet.
