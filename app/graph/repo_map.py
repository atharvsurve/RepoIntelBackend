"""Token-budgeted repository map ranked via Personalized PageRank (no LLM)."""

from __future__ import annotations

from collections import Counter

import networkx as nx
from networkx.algorithms.link_analysis.pagerank_alg import _pagerank_python

from app.chunking.chunker import approx_tokens
from app.models.retrieval import SearchHit
from app.storage.sqlite_store import SQLiteStore


def generate_repo_map(
    store: SQLiteStore,
    graph: nx.DiGraph,
    seed_hits: list[SearchHit] | None = None,
    token_budget: int = 800,
    include_tests: bool = False,
) -> str:
    """Build a compact, PageRank-ranked architectural overview of the repository."""
    files = store.get_all_files()
    symbols = store.get_all_symbols()
    if not files:
        return "Repository is empty."

    test_files = [str(f["relative_path"]) for f in files if f["category"] == "test"]
    active_graph = graph
    if not include_tests and graph.number_of_nodes() > 0:
        non_test_nodes = [
            n
            for n, d in graph.nodes(data=True)
            if not d.get("is_test") and d.get("category") != "test"
        ]
        active_graph = graph.subgraph(non_test_nodes)

    # 1. Personalized PageRank over the active dependency graph
    personalization: dict[str, float] | None = None
    if seed_hits and active_graph.number_of_nodes() > 0:
        weights: dict[str, float] = {n: 0.01 for n in active_graph.nodes}
        for rank, hit in enumerate(seed_hits[:10], start=1):
            w = 1.0 / rank
            if hit.symbol_id and hit.symbol_id in weights:
                weights[hit.symbol_id] += w * 2.0
            fnode = f"file:{hit.file_path}"
            if fnode in weights:
                weights[fnode] += w
        total_w = sum(weights.values())
        if total_w > 0:
            personalization = {k: v / total_w for k, v in weights.items()}

    if active_graph.number_of_nodes() > 0:
        try:
            pr_scores = _pagerank_python(
                active_graph.to_undirected(),
                alpha=0.85,
                personalization=personalization,
            )
        except nx.PowerIterationFailedConvergence:
            pr_scores = {n: 1.0 / active_graph.number_of_nodes() for n in active_graph.nodes}
    else:
        pr_scores = {}

    # Aggregate file importance from file node + contained symbol nodes
    eligible_files = (
        files if include_tests else [f for f in files if str(f["category"]) != "test"]
    )
    file_scores: dict[str, float] = {}
    for f in eligible_files:
        rel = str(f["relative_path"])
        file_scores[rel] = pr_scores.get(f"file:{rel}", 0.0)
    eligible_paths = set(file_scores)
    for sym in symbols:
        if sym.file_path in eligible_paths:
            file_scores[sym.file_path] = file_scores.get(sym.file_path, 0.0) + pr_scores.get(
                sym.id, 0.0
            )

    ranked_files = sorted(
        eligible_files,
        key=lambda f: (-file_scores.get(str(f["relative_path"]), 0.0), str(f["relative_path"])),
    )

    lang_counts = Counter(str(f["language"]) for f in files)
    config_files = [str(f["relative_path"]) for f in files if f["category"] == "config"]
    entry_points = [
        str(f["relative_path"])
        for f in files
        if str(f["relative_path"]).endswith(
            ("main.py", "app.py", "cli.py", "__main__.py", "Main.java", "Application.java")
        )
    ]

    # Top internal dependencies
    dep_edges: list[tuple[str, str]] = []
    for u, v, data in active_graph.edges(data=True):
        if data.get("relationship_type") == "imports":
            uf = str(active_graph.nodes[u].get("file_path", u))
            vf = str(active_graph.nodes[v].get("file_path", v))
            if uf != vf:
                dep_edges.append((uf, vf))

    syms_by_file: dict[str, list] = {}
    for sym in symbols:
        if sym.symbol_type.value != "module":
            syms_by_file.setdefault(sym.file_path, []).append(sym)

    lines: list[str] = [
        "Languages: " + ", ".join(f"{lang} ({cnt})" for lang, cnt in lang_counts.most_common()),
    ]
    if entry_points:
        lines.append("Entry points: " + ", ".join(entry_points[:6]))
    if config_files:
        lines.append("Config files: " + ", ".join(config_files[:8]))
    if test_files and not include_tests:
        lines.append("Tests: " + ", ".join(sorted(test_files)[:8]))
    if dep_edges:
        unique_deps = sorted(
            {(u.rsplit("/", 1)[-1], v.rsplit("/", 1)[-1]) for u, v in dep_edges}
        )[:10]
        lines.append(
            "Key dependencies: " + "; ".join(f"{u} -> {v}" for u, v in unique_deps)
        )

    lines.append("Key files and symbols (PageRank):")
    used_tokens = approx_tokens("\n".join(lines))

    for f in ranked_files:
        rel = str(f["relative_path"])
        score = file_scores.get(rel, 0.0)
        file_line = f"- {rel} [{f['category']}/{f['language']}] (rank={score:.3f})"
        file_syms = sorted(
            syms_by_file.get(rel, []),
            key=lambda s: (-pr_scores.get(s.id, 0.0), s.start_line),
        )[:3]
        sym_lines = [f"    {s.signature}  (L{s.start_line}-{s.end_line})" for s in file_syms]
        block = "\n".join([file_line, *sym_lines])
        block_tokens = approx_tokens(block)
        if used_tokens + block_tokens > token_budget:
            # Try adding just the file line if symbols don't fit
            line_tokens = approx_tokens(file_line)
            if used_tokens + line_tokens <= token_budget:
                lines.append(file_line)
                used_tokens += line_tokens
            break
        lines.append(block)
        used_tokens += block_tokens

    return "\n".join(lines)
