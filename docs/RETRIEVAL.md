# Retrieval, Fusion & Graph Expansion (`app/retrieval/`, `app/graph/`)

## 1. Independent Retrieval Channels

1. **Keyword (`SQLiteStore.search_fts`):** BM25 over SQLite FTS5 (`fts_entries`), indexing both raw identifiers and split `camelCase`/`snake_case` tokens.
2. **Semantic (`FaissVectorStore.search`):** Cosine similarity (`IndexFlatIP` over L2-normalized vectors in `IndexIDMap2`) against header+code chunks.
3. **Structural (`StructuralRetriever`):** Extracts file paths, dotted qualified symbols, `camelCase`, `PascalCase`, and `snake_case` identifiers from the query and matches them directly against SQLite `files` and `symbols`.

## 2. Reciprocal Rank Fusion (`reciprocal_rank_fusion`)

Results from the active channels are deduplicated by `(file_path, symbol_id)` (or `(file_path, start_line, end_line)`) and combined via:

$$\text{RRF}(d) = \sum_{s} \frac{w_s}{k + \text{rank}_s(d)}$$

Default $k = 60$. Each fused `SearchHit` retains `per_source_ranks`, `per_source_scores`, and explicit `reasons` explaining why it was selected.

## 3. Optional Reranker (`enable_reranker`)

`FastEmbedCrossEncoderReranker` is kept behind `Settings.enable_reranker` (disabled by default) and should only be enabled when benchmark evaluation shows a Recall/MRR improvement on the target codebase.

## 4. Downstream Dependency Graph Expansion (`app/graph/`)

Graph retrieval does **not** compete as a peer in RRF because natural-language queries lack graph seed nodes. Instead:
1. Top-N fused RRF hits act as seeds into the NetworkX dependency graph.
2. `expand_from_seeds` traverses outgoing (`callees`, `parents`, `imports`) and incoming (`callers`, `implementations`/`subclasses`, `tests`) edges up to `graph_max_hops` (default 2).
3. Scores decay per hop via `seed_score * (0.55 ** hop) * edge_type_weight * confidence`, recording the full hop path in `SearchHit.reasons`.

## 5. Personalized PageRank Repository Map (`generate_repo_map`)

When query seeds exist, PageRank runs with personalization weights concentrated on the top seed symbols and files; otherwise uniform PageRank is used. Files and top symbols are formatted within `repo_map_token_budget`.

