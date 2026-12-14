# Chapter 03 — Retrieval & Context Assembly

## 1. Purpose

Once a repository is indexed, RepoIntel must turn a natural-language query into a compact, syntactically complete set of code snippets that fits inside an LLM's context window. `RetrievalEngine` runs three independent retrieval channels (keyword FTS5, semantic vector similarity, and structural identifier/path matching), fuses them with Reciprocal Rank Fusion (RRF), and optionally reranks them (`app/retrieval/engine.py`). Downstream, `ContextAssembler` expands top seeds 1–2 hops along resolved dependency edges, prioritizes core call chains (`Controller -> Service -> Impl -> Repository`), and packs complete AST spans under a token budget with a 15% safety margin (`app/context/assembler.py:L73-L74`).

## 2. Diagram

```mermaid
flowchart LR
    Q["User Query"] --> KW["FTS5 BM25<br/>SQLite fts_entries"]
    Q --> SEM["Dense Vectors<br/>FAISS / Pinecone"]
    Q --> STR["Structural Match<br/>app/retrieval/structural.py"]
    KW & SEM & STR --> RRF["Reciprocal Rank Fusion (k=60)<br/>app/retrieval/fusion.py"]
    RRF -->|"top seeds"| Graph["1-2 Hop Graph Expansion<br/>app/graph/dependency_graph.py"]
    RRF & Graph --> Pack["ContextAssembler<br/>app/context/assembler.py"]
    Store[("SQLite + Graph")] --> Map["Personalized PageRank Map<br/>app/graph/repo_map.py"]
    Map & Pack --> Pkg["ContextPackage (rendered text / JSON)"]
```

## 3. Walkthrough of the Code

| File | One-Line Job | Key Symbols & Line Refs | Inputs → Outputs |
|---|---|---|---|
| `app/retrieval/engine.py` | Coordinates keyword, semantic, structural search, RRF fusion, and optional reranker | `RetrievalEngine` | `query: str`, `limit: int` → ranked `list[SearchHit]` (`app/models/retrieval.py`) |
| `app/retrieval/fusion.py` | Deduplicates hits across channels and computes RRF scores | `_dedupe_key` (`:L8-L11`), `reciprocal_rank_fusion` (`:L14-L80`) | `dict[source, list[SearchHit]]`, `k=60` → fused `list[SearchHit]` with `per_source_ranks`, `per_source_scores`, `reasons` |
| `app/retrieval/structural.py` | Extracts exact symbol names, `camelCase`/`snake_case` identifiers, and file paths from the query | `structural_search` | `SQLiteStore`, `query` → exact/partial `SearchHit`s |
| `app/retrieval/reranker.py` | Optional local cross-encoder reranker (disabled by default via `enable_reranker=False`) | `CrossEncoderReranker` | `query`, `list[SearchHit]` → re-scored `list[SearchHit]` |
| `app/graph/dependency_graph.py` | Builds NetworkX `DiGraph`, resolves `IMPLEMENTS`/`INHERITS`/`CALLS`/`TESTS`, expands 1–2 hops | `build_dependency_graph`, `expand_from_seeds`, `is_real_test_symbol` | Seeds → neighbor `SearchHit`s (no expansion *from* tests; hop 2 skips unresolved/low-confidence edges) |
| `app/graph/repo_map.py` | Computes pure-Python Personalized PageRank repo map (excluding tests from main rank by default) | `generate_repo_map` | `SQLiteStore`, `nx.DiGraph`, `token_budget` → formatted repo map string |
| `app/context/tokens.py` | Estimates token counts via `tiktoken` (`cl100k_base`) with character fallback | `TokenCounter` | `str` → `int` tokens |
| `app/context/assembler.py` | Packs repo map, `AGENTS.md`, relevant symbols, dependencies, tests, docs, and `EXCLUDED OR SUMMARIZED` | `_read_span` (`:L25-L35`), `_dedupe_candidates` (`:L38-L47`), `ContextAssembler.assemble` (`:L62`) | `repo_root`, `query`, `total_budget` → `ContextPackage` (`app/models/context.py`) |

### RRF Worked Numeric Example (`app/retrieval/fusion.py:L29-L35`)
Formula: `score(item) = sum(weight_s / (k + rank_s))` with default `k = 60` and `weight = 1.0`:
- Suppose `createBooking` ranks **#1** in `keyword` (BM25) and **#1** in `semantic` (FAISS):
  - `1.0 / (60 + 1) + 1.0 / (60 + 1) = 0.016393 + 0.016393 = 0.032787`.
- Compare with a hit ranking **#1** in `keyword` only:
  - `1.0 / (60 + 1) = 0.016393`.
- That matches the real `context` output below (`score=0.0352` when structural/weighted contributions are added)!

## 4. Worked Example with Real Values (Real `FALLBACK CONTEXT PACKAGE` Sections)

Running `.venv\Scripts\python.exe -m app.main context --repo tests\fixtures\synthetic_booking_repo --query "How does create_booking work?" --budget 1200 --vector-backend faiss` produces these exact sections:
1. **`=== USER QUERY ===`**: Restates `"How does create_booking work?"`.
2. **`=== REPOSITORY OVERVIEW ===`**: `repo_name: synthetic_booking_repo`, `indexed_files: 14`, `indexed_symbols: 47`.
3. **`=== REPOSITORY MAP ===`**: Personalized PageRank ranks `src/booking_service.py` (`rank=0.416`) and `src/models.py` (`rank=0.201`) highest, listing `Tests: tests/test_booking.py` separately (`include_tests_in_rank=False`).
4. **`=== AGENTS.MD ===`**: Injects target repo guidelines (`AGENTS.md` at repo root).
5. **`=== RELEVANT FILES ===` & `=== RELEVANT SYMBOLS ===`**: Includes complete AST body of `src.booking_service.BookingService.createBooking (src/booking_service.py:40-56)` (`score=0.0352, tokens=158`, `why: FTS5 BM25 match (rank #1); FAISS cosine similarity 0.8074 (rank #1)`).
6. **`=== EXCLUDED OR SUMMARIZED ===`**: Always printed (shows `none` if empty). Here, `BookingService` and `BookingController` class bodies are `[summarized]` (class skeleton deduplication, `ADR-012`), `Booking` falls back to signature (`44 tokens exceeded remaining budget`), and lower-ranked methods are `[excluded]`.
7. **`=== RETRIEVAL METADATA ===`**: `rrf_k: 60`, `reranker_enabled: False`, `seed_hits_count: 12`, `graph_expanded_count: 11`, `safety_margin: 0.15`, `raw_token_budget: 1200`, `total_token_count: 1018 / 1020`.

## 5. Design Decisions & Trade-offs

- **RRF over raw score normalization (`ADR-009`):** BM25 scores and cosine similarities live on incompatible scales; rank-based RRF fuses them without brittle calibration.
- **No mid-method truncation (`ADR-011`):** Emitting partial method bodies breaks syntax and misleads LLMs, so `ContextAssembler` either includes `[start_line..end_line]` intact or emits `signature + docstring` under `EXCLUDED OR SUMMARIZED`.
- **Clean `TESTS` edges & `IMPLEMENTS` priority (`ADR-020`):** Never expanding *from* tests as seeds and promoting `IMPLEMENTS` targets prevents mock DTO getters from crowding out `ServiceImpl` code.

## 6. Failure Modes

- **Tight token budget:** When `total_budget` is small (e.g. `1200`), `effective_budget = int(1200 * 0.85) = 1020` fills with the top symbol (`158` tokens) + repo map, pushing secondary helpers to `EXCLUDED OR SUMMARIZED`.
- **Ambiguous call targets:** Overloaded or common method names across classes remain `resolution_status="ambiguous"` and are blocked from hop-2 expansion (`graph_min_confidence=0.6`).

## 7. Try It Yourself

```powershell
.venv\Scripts\python.exe -m app.main search --repo tests\fixtures\synthetic_booking_repo --query "createBooking" --mode rrf --vector-backend faiss
.venv\Scripts\python.exe -m app.main context --repo tests\fixtures\synthetic_booking_repo --query "How does create_booking work?" --budget 1200 --vector-backend faiss
```

## 8. Where It Is Tested

- `tests/test_retrieval_rrf.py` — Keyword, semantic, structural channels, and RRF math/deduplication.
- `tests/test_graph_repo_map.py` — NetworkX dependency graph, hop/confidence filtering, PageRank repo map.
- `tests/test_context_assembly.py` — Budget enforcement, no mid-method truncation, class skeleton deduplication.
- `tests/test_bug_regressions.py` — `TESTS` edge filtering, `IMPLEMENTS` promotion, `EXCLUDED OR SUMMARIZED` rendering.

## 9. Self-Check

1. Why does `ContextAssembler` reserve a `15%` safety margin (`effective_budget = budget * 0.85`)?
2. What happens when both a class and one of its methods are retrieved in the same `ContextPackage`?
3. Why does `expand_from_seeds` refuse to expand *from* test methods as seeds?
