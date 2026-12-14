# Chapter 02 — Indexing Pipeline

## 1. Purpose

Before RepoIntel can search or answer questions about a repository, it must discover safe source files, parse their syntax into structured symbols and relationships, slice them into AST-aware chunks, and store both lexical and vector representations locally (or in Pinecone). All of this runs **offline with zero LLM calls** (`AGENTS.md`). SQLite (`.repointel/index.db`) is the single source of truth so derived FAISS/Pinecone vector indexes and the NetworkX dependency graph can always be rebuilt from SQLite.

## 2. Diagram

```mermaid
flowchart LR
    Repo["Target Repo"] --> Scanner["scan_repository()<br/>app/repository/scanner.py"]
    Scanner -->|"git ls-files or os.walk"| Guard["safeguards.py<br/>(env, keys, binary)"]
    Guard --> Parse["dispatch_parse()<br/>app/parsing/dispatcher.py"]
    Parse -->|"Tree-sitter .scm"| Chunk["chunk_file()<br/>app/chunking/chunker.py"]
    Chunk --> SQLite[("SQLite WAL + FK<br/>app/storage/sqlite_store.py")]
    SQLite --> FTS[("FTS5 fts_entries<br/>porter + split_tokens")]
    Chunk --> Cache[("embedding_cache<br/>(hash, model, ver)")]
    Cache -->|"cache miss"| Embed["FastEmbed / Hash<br/>app/embeddings/provider.py"]
    Embed --> Vec[("FAISS or Pinecone<br/>vector_store.py / pinecone_store.py")]
```

## 3. Walkthrough of the Code

| File | One-Line Job | Key Symbols & Line Refs | Inputs → Outputs |
|---|---|---|---|
| `app/repository/scanner.py` | Discovers repository files via Git or `os.walk` with ignore/safeguard filters | `RepositoryScanner`, `scan_repository` | `repo_root: Path`, `Settings` → `ScanResult` (`files: list[ScannedFile]`, `skipped`) (`app/models/repository.py`) |
| `app/repository/safeguards.py` | Blocks binary extensions, `.env`/key filenames, and secret literals | `BINARY_EXTENSIONS` (`:L8-L60`), `SENSITIVE_EXACT_NAMES` (`:L62`), `check_sensitive_filename`, `check_sensitive_content` | `rel_path` / file text → `str | None` (reason if blocked) |
| `app/parsing/dispatcher.py` | Routes `.py` and `.java` files to Tree-sitter parsers | `dispatch_parse` | `ScannedFile` → `ParseResult` (`symbols`, `imports`, `relationships`) (`app/models/parsing.py`) |
| `app/parsing/python_parser.py` & `java_parser.py` | Extracts symbols & relationships using `.scm` queries (`app/parsing/queries/`) | `PythonParser`, `JavaParser` | Source text → `Symbol` (ID = `language|file_path|symbol_type|qualified_name|signature`), `RawRelationship` (`confidence`, `resolution_status`) |
| `app/chunking/chunker.py` | Slices parsed files at AST/heading boundaries without mid-method cuts | `approx_tokens` (`:L22-L26`), `_make_chunk` (`:L33`), `chunk_file` | `ParseResult` → `list[CodeChunk]` (`id`, `header_text`, `content_hash`, `token_count`) (`app/models/chunking.py`) |
| `app/storage/sqlite_store.py` | Persists metadata, symbols, FTS5, embedding cache, and spans in SQLite WAL | `SCHEMA_VERSION = 3` (`:L28`), `_SCHEMA_SQL` (`:L30-L199`), `SQLiteStore.connect` | `ParseResult`, `CodeChunk`, `SearchHit` → persisted rows & BM25 `SearchHit`s |
| `app/storage/fts.py` | Splits `camelCase`/`snake_case` tokens and builds safe FTS5 queries | `split_identifier`, `build_fts_query` | Raw identifier → space-separated tokens & escaped FTS5 `MATCH` query |
| `app/embeddings/provider.py` | Local ONNX (`FastEmbedProvider`) and deterministic (`HashEmbeddingProvider`) vectors | `EmbeddingProvider` (`:L20-L33`), `resolve_model_prefixes` (`:L36-L45`), `FastEmbedProvider` (`:L55`) | Texts → L2-normalized `384`-d float vectors (`BAAI/bge-small-en-v1.5`) |
| `app/embeddings/vector_store.py` & `pinecone_store.py` | Derived vector stores (local FAISS `IndexIDMap2(IndexFlatIP)` or Pinecone serverless) | `FaissVectorStore`, `PineconeVectorStore` | `CodeChunk` vectors → top-K cosine similarity `SearchHit`s |
| `app/graph/dependency_graph.py` | Builds NetworkX graph, resolves imports/calls/implements, filters `TESTS` edges | `build_dependency_graph`, `is_real_test_symbol` | `SQLiteStore` → `nx.DiGraph` |
| `app/storage/pipeline.py` | Orchestrates full and SHA-256 incremental indexing | `index_repository`, `index_repository_incremental` | `repo_root`, `Settings` → `(ScanResult, IndexReport, stats)` |

### SQLite Schema (`app/storage/sqlite_store.py:L30-L199`)
- `repositories` (`:L31-L40`): `id`, `root_path` (UNIQUE), `name`, `is_git_repo`, `discovery_method`, `git_branch`, `git_commit`, `indexed_at`.
- `files` (`:L42-L55`): `id`, `repository_id` (FK CASCADE), `relative_path`, `language`, `category`, `size_bytes`, `sha256`, `mtime_ns`, `git_status`, `has_syntax_errors`, `indexed_at`.
- `symbols` (`:L57-L74`): `id` (PK), `file_id` (FK CASCADE), `name`, `qualified_name`, `symbol_type`, `language`, `file_path`, `start_line`, `end_line`, `signature`, `parent_symbol_id`, `parent_qualified_name`, `parameters_json`, `return_type`, `decorators_json`, `docstring`.
- `imports` (`:L80-L90`): `id`, `file_id` (FK CASCADE), `file_path`, `language`, `module_name`, `imported_names_json`, `alias`, `is_relative`, `line_number`.
- `relationships` (`:L94-L106`): `id`, `file_id` (FK CASCADE), `source_symbol_id`, `source_qualified_name`, `source_file_path`, `target_symbol_id`, `target_name`, `relationship_type`, `confidence`, `resolution_status`, `line_number`.
- `chunks` (`:L112-L128`): `id` (PK), `file_id` (FK CASCADE), `symbol_id` (FK SET NULL), `parent_symbol_id`, `parent_qualified_name`, `file_path`, `language`, `symbol_type`, `qualified_name`, `start_line`, `end_line`, `content`, `header_text`, `content_hash`, `token_count`.
- `embedding_cache` (`:L133-L141`): `(content_hash, model_name, model_version)` PK, `dimensions`, `vector_blob`, `created_at`.
- `index_metadata` (`:L143-L146`), `llm_cache` (`:L148-L153`), `spans` (`:L155-L166`), `run_summaries` (`:L170-L185`), and `fts_entries` (`:L187-L198`, `FTS5` virtual table with `tokenize='porter unicode61'`).

## 4. Worked Example with Real Values

Running `inspect` on `tests\fixtures\synthetic_booking_repo` reads `.repointel\index.db`:
- `files`: `14`, `symbols`: `47`, `imports`: `9`, `relationships`: `26`, `chunks`: `43`, `embedding_cache`: `43`, `fts_entries`: `53`, `schema_version`: `3`, `graph_nodes`: `61`, `graph_edges`: `73`.
- Every `CodeChunk` stores a SHA-256 `content_hash` (`app/chunking/chunker.py:L48`), so re-indexing an unchanged file hits `embedding_cache` (`43/43` cached) and skips ONNX inference completely.

## 5. Design Decisions & Trade-offs

- **SQLite as source of truth (`ADR-006`):** Enforcing `PRAGMA foreign_keys = ON` and `WAL` mode via `SQLiteStore.connect()` makes file deletion cascade cleanly across `symbols`, `imports`, `relationships`, and `chunks`, while keeping FAISS/Pinecone vectors rebuildable. Trade-off: single-writer SQLite concurrency, acceptable for local CLI workloads.
- **AST-aware chunking (`ADR-007`):** Trivial getters/setters (`_TRIVIAL_ACCESSOR_NAME`, `app/chunking/chunker.py:L12-L17`) are omitted and methods are never split mid-body. Trade-off: very long methods produce larger single chunks.
- **Pinecone vs FAISS (`ADR-019`, `ADR-020`):** Pinecone (`--vector-backend pinecone`) requires `--allow-cloud`; FAISS (`--vector-backend faiss`) runs locally offline.

## 6. Failure Modes

- **Sensitive files in target repo:** `.env`, `*.pem`, `*.key`, or inline `AKIA...`/`sk-...` secrets are blocked by `app/repository/safeguards.py` and logged as warnings (`Blocked sensitive filename .env`) without entering SQLite or vectors.
- **Syntax errors in source files:** Tree-sitter parses around errors and marks `files.has_syntax_errors = 1` instead of crashing indexing.
- **Windows FAISS DLL init:** `tests/conftest.py:L12-L13` imports `numpy` before `faiss` to avoid OpenMP/DLL conflicts (`KMP_DUPLICATE_LIB_OK=TRUE`).

## 7. Try It Yourself

```powershell
.venv\Scripts\python.exe -m app.main index --repo tests\fixtures\synthetic_booking_repo --vector-backend faiss
.venv\Scripts\python.exe -m app.main inspect --repo tests\fixtures\synthetic_booking_repo
```
Real trimmed output from `inspect`:
```json
{
  "stats": {
    "repo_name": "synthetic_booking_repo",
    "files": 14,
    "symbols": 47,
    "chunks": 43,
    "embedding_cache": 43,
    "fts_entries": 53,
    "schema_version": 3
  },
  "graph_nodes": 61,
  "graph_edges": 73
}
```

## 8. Where It Is Tested

- `tests/test_scanner.py` — Git/filesystem discovery, `.gitignore`/`.agentignore`, sensitive-file blocking.
- `tests/test_python_parser.py` & `tests/test_java_parser.py` — Tree-sitter symbol IDs, overloads, syntax-error tolerance.
- `tests/test_storage_fts.py` — SQLite WAL, foreign keys, FTS5 `split_identifier` queries.
- `tests/test_chunking_embeddings.py` & `tests/test_pinecone_store.py` — AST chunking, `FastEmbedProvider`/`HashEmbeddingProvider`, FAISS & Pinecone stores.
- `tests/test_incremental_and_cli.py` — SHA-256 incremental re-indexing (add/modify/rename/delete).

## 9. Self-Check

1. Why does `SQLiteStore.connect()` always enable `PRAGMA foreign_keys = ON` and `WAL` mode?
2. What happens if a target repository contains a `.env` file with an API key during `index`?
3. Why are `embedding_cache` rows keyed by `(content_hash, model_name, model_version)`?
