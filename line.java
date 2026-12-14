# Chapter 01 — Big Picture & Code Map

## 1. Purpose

RepoIntel is a local-first repository intelligence system that turns a Python or Java codebase into a queryable knowledge store and answers questions or performs code reviews with source-anchored `[E1]` citations. Its core design principle is **engine isolation**: scanning, Tree-sitter parsing, SQLite/FTS5 indexing, embeddings, hybrid retrieval, PageRank repo mapping, and Context Assembly never call an LLM (`AGENTS.md`). On top of that deterministic engine sits a read-only 5-agent layer (`Router`, `Planner`, `Retriever`, `Analyst`, `Verifier`) orchestrated either by a legacy Python loop (`app/agents/orchestrator.py`) or a LangGraph `StateGraph` (`app/agents/graph/`).

## 2. End-to-End Data Flow Diagram

```mermaid
flowchart TB
    subgraph Indexing["1. Offline Indexing Path (Zero LLM Calls)"]
        Repo["Target Repo"] --> Scan["scan_repository()<br/>app/repository/scanner.py"]
        Scan --> Safe["safeguards.py<br/>(.env/keys blocked)"]
        Safe --> Parse["dispatch_parse()<br/>app/parsing/dispatcher.py"]
        Parse --> Chunk["chunk_file()<br/>app/chunking/chunker.py"]
        Chunk --> SQLite[("SQLite WAL + FTS5<br/>.repointel/index.db")]
        Chunk --> Embed["FastEmbed / Hash<br/>app/embeddings/provider.py"]
        Embed --> Vec[("FAISS or Pinecone<br/>Vector Store")]
        SQLite --> Graph["build_dependency_graph()<br/>app/graph/dependency_graph.py"]
    end

    subgraph Query["2. Query / Review Path (ask / review)"]
        CLI["CLI (app/main.py)"] --> InGuard["screen_input()<br/>app/guardrails/input_guard.py"]
        InGuard --> Router["RouterAgent<br/>app/agents/router.py"]
        Router --> BaseCtx["ContextAssembler<br/>app/context/assembler.py"]
        BaseCtx --> Planner["PlannerAgent<br/>app/agents/planner.py"]
        Planner --> Ret["prefetch + RetrieverAgent<br/>+ ToolRunner"]
        Ret --> Ana["AnalystAgent<br/>app/agents/analyst.py"]
        Ana --> Ver["VerifierAgent + check_grounding()<br/>app/agents/verifier.py"]
        Ver -->|"retry if fail"| Ana
        Ver --> OutGuard["sanitize_final_output()"]
        OutGuard --> Trace[("SQLite spans + JSONL<br/>app/observability/")]
    end
```

## 3. Code Map

| Package / File | One-Line Purpose | Importance |
|---|---|---|
| `app/main.py` | Argparse CLI entrypoint (`index`, `inspect`, `search`, `trace`, `context`, `ask`, `review`, `resume`, `runs`, `eval`) | **Core** |
| `app/cli_agents.py` | CLI handlers for `ask`, `review`, `eval`, `trace`, `resume`, `runs prune` | **Core** |
| `app/config.py` | `Settings(BaseSettings)` holding all engine, LLM, budget, and eval settings | **Core** |
| `app/runtime.py` | `AppContext` caching embedding provider, SQLite store, retrieval engine, and graph per process | **Core** |
| `app/models/` | Shared Pydantic models (`repository.py`, `parsing.py`, `chunking.py`, `retrieval.py`, `context.py`) | **Core** |
| `app/repository/` | Git-preferred / `os.walk` file scanner (`scanner.py`) and secret/binary blockers (`safeguards.py`) | **Core** |
| `app/parsing/` | Tree-sitter `.scm` parsers for Python (`python_parser.py`) and Java (`java_parser.py`) + `dispatcher.py` | **Core** |
| `app/chunking/` | AST-boundary structural chunker (`chunker.py`) avoiding mid-method splits | **Core** |
| `app/storage/` | SQLite WAL+FK persistence + FTS5 (`sqlite_store.py`, `fts.py`) and incremental indexing (`pipeline.py`) | **Core** |
| `app/embeddings/` | `FastEmbedProvider` / `HashEmbeddingProvider` (`provider.py`), `FaissVectorStore` (`vector_store.py`), `PineconeVectorStore` (`pinecone_store.py`) | **Core** |
| `app/retrieval/` | Hybrid search (`engine.py`), RRF (`fusion.py`), structural matcher (`structural.py`), cross-encoder (`reranker.py`) | **Core** |
| `app/graph/` | NetworkX dependency graph & 1–2 hop expansion (`dependency_graph.py`), PageRank map (`repo_map.py`) | **Core** |
| `app/context/` | Token counter (`tokens.py`) and budgeted `ContextAssembler` (`assembler.py`) | **Core** |
| `app/llm/` | `LLMClient` protocol + JSON repair (`client.py`), `GeminiClient`, `OpenRouterClient`, `OllamaClient`, `FakeLLM`, `RecordReplayClient`, SQLite `llm_cache` | **Core** |
| `app/tools/` | Sandboxed `ToolRunner` (`runner.py`), `resolve_sandboxed_file` (`sandbox.py`), 8 read-only tools (`registry.py`) | **Core** |
| `app/guardrails/` | `screen_input`, `screen_evidence_for_injections`, `check_grounding`, `sanitize_final_output` | **Core** |
| `app/agents/` | 5 agents (`router`, `planner`, `retriever`, `analyst`, `verifier`), `RunState` (`models.py`), `baseline.py`, legacy `orchestrator.py` | **Core** |
| `app/agents/graph/` | LangGraph `StateGraph` (`build.py`, `nodes.py`, `routing.py`, `state.py`, `deps.py`, `runner.py`, `checkpoint.py`, `tracing.py`) | **Core** |
| `app/observability/` | `RunTracer` (`tracer.py`), `SQLiteAndJsonlSink` (`sink.py`), JSON secret-redacting logger (`logging_json.py`) | **Supporting** |
| `app/eval/` & `app/evals/` | Retrieval Recall@K/MRR (`app/eval/`) and 33-case agent eval suite (`app/evals/`) | **Tooling** |
| `scripts/check_eval_parity.py` | Parity gate comparing `langgraph` vs `legacy` eval reports | **Tooling** |

## 4. Glossary

- **AST (Abstract Syntax Tree):** A tree representation of source code syntax produced by a parser (`tree-sitter`), letting RepoIntel extract exact method/class line spans.
- **BM25 / FTS5:** SQLite's full-text search engine (`fts_entries`) ranking keyword matches by term frequency and rarity.
- **Embedding:** A fixed-length vector of numbers (384 dimensions from `BAAI/bge-small-en-v1.5`) representing code meaning so semantically similar snippets sit close together.
- **RRF (Reciprocal Rank Fusion):** A formula (`weight / (k + rank)`) that merges keyword, semantic, and structural search rankings without needing compatible raw score scales.
- **PageRank (Personalized):** Graph centrality algorithm (`app/graph/repo_map.py`) that ranks the most connected/relevant files in a repository.
- **Context Assembly:** Selecting and formatting complete symbols/docs into a prompt under a strict token budget without slicing methods in half.
- **Guardrail:** A deterministic or model-based check that blocks unsafe inputs, isolates untrusted repo text, sandboxes tools, or verifies citations before returning an answer.
- **Observability (Traces / Spans / Metrics):** Recording timed, nested execution steps (`Span`), structured logs, and token/cost totals (`RunMetrics`) so runs can be debugged after the fact.
- **Eval & Cassette:** An automated benchmark (`evals/core.yaml`) that tests an LLM system on accuracy, citations, and safety; a **cassette** (`RecordReplayClient`) replays saved LLM responses offline for $0 deterministic testing.
- **Checkpointer (`SqliteSaver`):** LangGraph persistence (`app/agents/graph/checkpoint.py`) that saves graph state after each node so a crashed run can resume without re-running finished steps.

## 5. Worked Example, Design Decisions, Failure Modes & Tests

- **Worked Example:** Run `.venv\Scripts\python.exe -m app.main inspect --repo tests\fixtures\synthetic_booking_repo` to see `14` files, `47` symbols, `43` chunks, `73` graph edges, and the PageRank repo map in one JSON output (`app/main.py:L231-L246`).
- **Key Design Decision:** Keeping the retrieval engine 100% LLM-free (`AGENTS.md`) means `inspect`, `search`, and `context` run deterministically offline and `--mode baseline` vs `--mode multiagent` can be compared fairly.
- **Failure Mode:** Missing `.repointel/index.db` on `ask`/`search` triggers an error or empty index unless `index` has been run first (`app/storage/pipeline.py`).
- **Try It Yourself:**
  ```powershell
  .venv\Scripts\python.exe -m app.main inspect --repo tests\fixtures\synthetic_booking_repo
  ```
- **Where Tested:** Across all 22 test files in `tests/` (see Chapter 10).

## 6. Self-Check

1. Why does RepoIntel forbid LLM calls inside `app/retrieval/` and `app/context/`?
2. What is the difference between `app/agents/orchestrator.py` and `app/agents/graph/`?
3. What does `app/runtime.py::AppContext` prevent during a multi-agent run?
