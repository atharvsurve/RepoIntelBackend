# Context Assembly (`app/context/`)

Context Assembly is the final stage of RepoIntel. **No LLM is invoked**; the output is a deterministic, token-budgeted `ContextPackage`.

## Budget Allocation Strategy

1. **Safety Margin:** Reserve `token_safety_margin` (default 15%) off `context_token_budget` to account for differences across downstream LLM tokenizers.
2. **Fixed Reservations First:**
   - `AGENTS.md` (trimmed cleanly at line boundaries up to `agents_md_max_tokens`)
   - Personalized PageRank `repository_map` (up to `repo_map_token_budget`)
   - `repository_overview` and query metadata
3. **Greedy Score-per-Token Packing:** Candidate items from fused retrieval (`relevant_symbols`, `documentation`, `related_tests`) and 1–2 hop graph expansion (`dependency_information`) are ranked by `score / token_count` and packed greedily.
4. **Class Skeleton Deduplication:** When both a class/interface symbol and one or more of its child methods/constructors are retrieved, the full class body is omitted (preventing duplicate method bodies) and a compact skeleton (`signature + docstring + fields`) is placed in `excluded_or_summarized`.
5. **No Mid-Method Truncation:** Complete AST spans `[start_line..end_line]` are preserved intact. If a method exceeds remaining budget, it falls back to `signature + docstring` (marked `summarized`) or is listed under `excluded_or_summarized` (`excluded`).
