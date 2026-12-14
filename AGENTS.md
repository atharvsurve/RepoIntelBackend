# AGENTS.md

Engineering invariants and conventions for contributors and coding agents working in RepoIntel.

## Scope & Hard Constraints

- **Engine isolation (no LLM calls in engine modules):** Repository indexing, parsing, SQLite/FTS5, embeddings, vector retrieval, graph analysis, and context assembly (`app/repository/`, `app/parser/`, `app/storage/`, `app/chunking/`, `app/embeddings/`, `app/retrieval/`, `app/graph/`, `app/context/`) never call LLMs. Multi-agent orchestration lives strictly above the engine in `app/llm/` and `app/agents/`.
- **Vector storage:** Semantic vectors default to **Pinecone serverless** (`PineconeVectorStore`) when `PINECONE_API_KEY` is configured (or `--vector-backend pinecone`), with local **FAISS** (`--vector-backend faiss`) automatically available as an offline/local fallback.
- **SQLite is the source of truth:** All derived vector indices (Pinecone namespaces or `.repointel/vectors.faiss`) and the NetworkX dependency graph remain rebuildable from `.repointel/index.db`.
- **Every SQLite connection** must enable `PRAGMA foreign_keys = ON` and `WAL` mode via `SQLiteStore.connect()`.
- **Sensitive-file safeguards:** Never bypass `app/repository/safeguards.py`; secrets detected by filename (such as `.env` inside indexed target repositories) or content pattern must never enter SQLite, FTS5, chunks, or embeddings. Runtime `.env` credentials (`GEMINI_API_KEY`, `PINECONE_API_KEY`) are loaded solely by `Settings` for API authentication.
- **Syntactic accuracy honesty:** Tree-sitter call/inheritance relationships are syntactic heuristics unless resolved; always preserve `confidence` and `resolution_status`.
- **No mid-method truncation:** Context Assembly must emit complete AST spans `[start_line..end_line]` or fall back to `signature + docstring` under `excluded_or_summarized`.

## Verification

Before concluding any change, run:
```bash
uv run pytest
uv run ruff check .
```
