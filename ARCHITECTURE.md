# RepoIntel Architecture

## End-to-End Overview

```mermaid
flowchart LR
    Repo["Target Repository"] --> Scanner["Scanner + Safeguards<br/>(app/repository)"]
    Scanner --> Parser["Tree-sitter Parsers<br/>Python & Java (.scm)"]
    Parser --> SQLite["SQLite (WAL + FK)<br/>+ FTS5 (porter + split)"]
    Parser --> Chunker["AST Structural Chunker<br/>(app/chunking)"]
    Chunker --> Cache["SQLite Embedding Cache<br/>(hash, model, version)"]
    Cache --> VectorDB["Pinecone Serverless<br/>(or FAISS fallback)"]

    Query["Task (ask / review)"] --> LG["LangGraph StateGraph"]
    LG --> GuardIn["input_guard<br/>(app/guardrails)"]
    GuardIn --> Router["router"]
    Router --> Context["base_context<br/>(ContextAssembler + PageRank Map)"]
    Context --> Planner["planner"]
    Planner --> Retriever["retriever<br/>(LangChain StructuredTool + ToolRunner)"]
    Retriever --> Analyst["analyst"]
    Analyst --> Verifier["verifier<br/>(LLM + check_grounding)"]
    Verifier -->|"pass"| Out["finalize (Sanitized Answer + Trace)"]
    Verifier -->|"retry once"| Analyst
```

## Module Responsibilities

| Module | Responsibility | Key Invariants |
|---|---|---|
| `app/config.py` | Typed `pydantic-settings` configuration (`.env` aware) | `REPOINTEL_` overrides; Gemini, Pinecone & fastembed defaults |
| `app/repository/` | Discovery, classification, ignore & secret safeguards | Git optional; `.env`/keys/secret literals blocked pre-hash |
| `app/parsing/` | Tree-sitter `.scm` extraction for Python & Java | Signature-inclusive symbol IDs; syntax-error tolerant |
| `app/storage/` | SQLite WAL persistence, FTS5, incremental indexing | `PRAGMA foreign_keys=ON`, `user_version=3`, atomic transactions |
| `app/chunking/` | AST-aware method chunks, class skeletons, doc/config splits | No fixed windows; trivial getters/setters omitted |
| `app/embeddings/` | `FastEmbedProvider` / `HashEmbeddingProvider`, cache, Pinecone & FAISS | `PineconeVectorStore` (default serverless) + `FaissVectorStore` fallback rebuildable from SQLite |
| `app/retrieval/` | Keyword, semantic, structural search, RRF fusion, reranker | Per-source ranks/scores and explanations preserved |
| `app/graph/` | NetworkX resolution, trace, expansion, PageRank map | Downstream of RRF seeds; confidence & resolution status tracked |
| `app/context/` | Token estimation and budgeted Context Assembly | Class skeleton dedup; no mid-method cuts; 15% safety margin |
| `app/llm/` | `GeminiClient` (`ChatGoogleGenerativeAI`), `OllamaClient`, `FakeLLM`, `RecordReplayClient` | Retry transient errors only; 1-shot JSON repair; `.env` key loading |
| `app/tools/` | 8 read-only tools + centralized `ToolRunner` + LangChain `StructuredTool` wrappers | Path/symlink sandbox, secret blocks, role allowlists, loop detection |
| `app/guardrails/` | Input screening, evidence injection flags, grounding, redaction | Deterministic `[Ek]` & `file:line` checks; flag without silent deletion |
| `app/agents/` | `Router`, `Planner`, `Retriever`, `Analyst`, `Verifier` + `graph/` (`StateGraph`, checkpoints, streaming) + legacy `orchestrator.py` + `baseline` | Explicit conditional transitions over `RunState`; graceful context degradation; `--engine legacy|langgraph` |
| `app/api/` | Versioned FastAPI (`/api/v1`) REST + SSE routers, `problem+json` errors, auth, rate-limit, `/metrics` | Thin routers (`api -> services -> engine & infra`), lifespan singletons, `openapi.json` contract |
| `app/services/` & `app/infra/` | Use-case services, SQLite `app.db` (`PRAGMA user_version`), safe Git/ZIP, job worker, event store | Isolated `data/workspaces/{id}/` per repo, atomic job claiming, cooperative cancel |
| `app/observability/` | Nested `Span` & `RunMetrics` in SQLite + JSONL, JSON logging | `SpanExporter` interface; secret redaction on spans and logs |
| `app/evals/` | 32-case YAML suite, offline cassettes, Markdown/JSON reports | CI gates on safety rate and citation validity |

## Known Limitations

1. **Syntactic Call Resolution:** Without full type inference or LSP/bytecode resolution, calls like `obj.method()` can resolve to `ambiguous` across classes sharing a method name; `confidence` and `resolution_status` make uncertainty explicit.
2. **Vector Backend Tradeoff:** Pinecone serverless (`PineconeVectorStore`) provides managed cloud persistence and namespace isolation, while local FAISS (`IndexFlatIP` fallback) runs offline with zero network calls up to ~100k chunks.
3. **Synchronous Execution:** V1 executes tool calls and LangGraph node turns synchronously for clarity and debuggability.
4. **Regex-Based Guardrails:** Input injection, indirect evidence flags, and line-level uncited-claim checks rely on deterministic patterns plus the LLM Verifier; clever paraphrased attacks remain a risk area tested in evals.
5. **Single-Pass Baseline vs Multi-Agent on Small Repos:** On compact repositories where `ContextAssembler` already captures all relevant files, `baseline` achieves similar accuracy at roughly half the token budget; `multiagent` primarily earns its extra cost on multi-hop tracing and verification retries.
