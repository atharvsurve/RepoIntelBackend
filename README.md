# RepoIntel — Repository Intelligence Engine & Read-Only Multi-Agent Layer

A local-first Python 3.11+ engine that scans, parses, indexes, and retrieves from software repositories, paired with a deterministic, guarded, observable read-only multi-agent layer (`ask`, `review`, `eval`, `trace`).

## Capabilities

- **Engine (Phase 0–1):** Git-preferred/filesystem scanner with secret blocking, Python & Java Tree-sitter `.scm` parsing, SQLite WAL + FTS5 (`porter unicode61`, raw + split identifiers), AST-aware chunker, local ONNX embeddings (`fastembed`, `--provider hash` offline test fallback), **Pinecone serverless** vector storage (default when `PINECONE_API_KEY` is configured, with local `--vector-backend faiss` fallback), RRF hybrid retrieval, NetworkX dependency graph & Personalized PageRank repo map, token-budgeted Context Assembly (no mid-method truncation), and SHA-256 incremental indexing.
- **Multi-Agent Layer (Phase 2):**
  - **Providers (`app/llm/`):** **Gemini API** via LangChain `ChatGoogleGenerativeAI` (default `--provider gemini`, reading `GEMINI_API_KEY` / `GOOGLE_API_KEY` from env or `.env`), optional local `OllamaClient`, deterministic `FakeLLM`, and `RecordReplayClient` cassettes.
  - **Read-Only Tools & Guardrails (`app/tools/`, `app/guardrails/`):** Sandboxed `ToolRunner` exposed via LangChain `StructuredTool` with path/symlink/secret protection, role allowlists, loop detection, indirect injection flagging, deterministic `[Ek]` + `file:line` grounding checks, and secret redaction.
  - **Agents (`app/agents/`):** **LangGraph `StateGraph`** orchestrating `RunState` (`input_guard -> router -> base_context -> planner -> retriever -> analyst <-> verifier -> finalize`), plus single-pass `baseline` mode and graceful fallback to the engine's context package.
  - **Observability & Evals (`app/observability/`, `app/evals/`):** Nested spans in SQLite + JSONL, structured JSON logging, 32-case benchmark (`evals/core.yaml`) with offline cassettes and CI safety/citation gates.

## Setup & Environment Variables

```bash
uv sync --python 3.11
```

Create a `.env` file (or export environment variables) for production Gemini + Pinecone:

```env
GEMINI_API_KEY=your_gemini_api_key
PINECONE_API_KEY=your_pinecone_api_key
# Optional overrides:
# REPOINTEL_PINECONE_INDEX_NAME=repointel
# REPOINTEL_PINECONE_CLOUD=aws
# REPOINTEL_PINECONE_REGION=us-east-1
# REPOINTEL_GEMINI_MODEL=gemini-2.5-flash
```

### Offline Model Pre-cache (One-time download)

`fastembed` (`BAAI/bge-small-en-v1.5`) is the default embedding provider and downloads ~67 MB once on first use, running 100% offline thereafter. Pass `--provider hash` before subcommands for zero-download tests.

```powershell
uv run python -c "from fastembed import TextEmbedding; list(TextEmbedding('BAAI/bge-small-en-v1.5').embed(['warmup']))"
```

## CLI Usage

```powershell
# 1. Index a repository into SQLite + Pinecone (pass `--vector-backend faiss` for local offline mode)
uv run python -m app.main index --repo ./tests/fixtures/synthetic_booking_repo

# 2. Engine-only inspection, search, trace, and context assembly (no LLM)
uv run python -m app.main inspect --repo ./tests/fixtures/synthetic_booking_repo
uv run python -m app.main search --repo ./tests/fixtures/synthetic_booking_repo --query "Where is booking created?"
uv run python -m app.main trace --repo ./tests/fixtures/synthetic_booking_repo --symbol "BookingService.createBooking"
uv run python -m app.main context --repo ./tests/fixtures/synthetic_booking_repo --query "Review booking cancellation" --budget 4000

# 3. Read-only multi-agent Q&A and code review (supports --mode baseline|multiagent and --engine legacy|langgraph)
uv run python -m app.main ask --repo ./tests/fixtures/synthetic_booking_repo --query "How does createBooking work?" --engine langgraph
uv run python -m app.main review --repo ./tests/fixtures/synthetic_booking_repo --query "Review booking cancellation" --mode multiagent --engine langgraph

# 3b. Resume a checkpointed LangGraph run or prune old checkpoints
uv run python -m app.main resume --run-id <run_id> --repo ./tests/fixtures/synthetic_booking_repo
uv run python -m app.main runs prune --older-than 7 --repo ./tests/fixtures/synthetic_booking_repo

# 4. Run offline evaluation suite (baseline, multiagent, langgraph, both, or all)
uv run python -m app.main eval --mode all --dataset evals/core.yaml

# 5. Inspect or replay recorded agent runs
uv run python -m app.main trace list --repo ./tests/fixtures/synthetic_booking_repo

# 6. Start the FastAPI REST + SSE service (dev mode) and manage API keys
uv run python -m app.main api-key create --name local-dev --scopes read,write,admin
uv run uvicorn app.api.main:create_app --factory --host 127.0.0.1 --port 8000
# Optional standalone worker:
uv run python -m app.worker
uv run python -m app.main trace show <run_id> --repo ./tests/fixtures/synthetic_booking_repo
uv run python -m app.main trace replay <run_id> --repo ./tests/fixtures/synthetic_booking_repo
```

## Documentation

- [ARCHITECTURE.md](file:///c:/RepoIntel/ARCHITECTURE.md) | [docs/DECISIONS.md](file:///c:/RepoIntel/docs/DECISIONS.md)
- Engine: [docs/INDEXING.md](file:///c:/RepoIntel/docs/INDEXING.md), [docs/PARSING.md](file:///c:/RepoIntel/docs/PARSING.md), [docs/RETRIEVAL.md](file:///c:/RepoIntel/docs/RETRIEVAL.md), [docs/CONTEXT_ASSEMBLY.md](file:///c:/RepoIntel/docs/CONTEXT_ASSEMBLY.md)
- Agents & Safety: [docs/AGENTS.md](file:///c:/RepoIntel/docs/AGENTS.md), [docs/CONTEXT_ENGINEERING.md](file:///c:/RepoIntel/docs/CONTEXT_ENGINEERING.md), [docs/GUARDRAILS.md](file:///c:/RepoIntel/docs/GUARDRAILS.md), [docs/OBSERVABILITY.md](file:///c:/RepoIntel/docs/OBSERVABILITY.md), [docs/EVALS.md](file:///c:/RepoIntel/docs/EVALS.md), [docs/SECURITY.md](file:///c:/RepoIntel/docs/SECURITY.md)

## Testing & Linting

```powershell
.venv\Scripts\python.exe -m pytest -v
.venv\Scripts\python.exe -m ruff check .
```
