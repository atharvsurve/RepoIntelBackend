"""Token-budgeted Context Assembly (no LLM calls, no mid-method truncation)."""

from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.context.tokens import TokenCounter
from app.graph import (
    build_dependency_graph,
    expand_from_seeds,
    generate_repo_map,
    is_real_test_symbol,
)
from app.models.context import AssembledItem, ContextPackage, ExcludedOrSummarizedItem
from app.models.parsing import RelationshipType, Symbol, SymbolType
from app.models.retrieval import SearchHit
from app.observability import active_span, get_metrics_registry
from app.retrieval import RetrievalEngine
from app.runtime import AppContext
from app.storage.fts import split_identifier
from app.storage.pipeline import resolve_db_path
from app.storage.sqlite_store import SQLiteStore


def _read_span(repo_root: Path, file_path: str, start_line: int, end_line: int) -> str:
    """Read exact 1-indexed inclusive line span from disk, preserving complete lines."""
    abs_path = repo_root / file_path
    if not abs_path.is_file():
        return ""
    lines = abs_path.read_text(encoding="utf-8", errors="replace").splitlines()
    if not lines:
        return ""
    s_idx = max(0, start_line - 1)
    e_idx = min(len(lines), max(start_line, end_line))
    return "\n".join(lines[s_idx:e_idx])


def _dedupe_candidates(hits: list[SearchHit]) -> list[SearchHit]:
    seen: set[tuple[str, str | None, int, int]] = set()
    out: list[SearchHit] = []
    for hit in hits:
        key = (hit.file_path, hit.symbol_id, hit.start_line, hit.end_line)
        if key in seen:
            continue
        seen.add(key)
        out.append(hit)
    return out


class ContextAssembler:
    """Assembles a token-budgeted ContextPackage from retrieval + graph expansion + repo map."""

    def __init__(
        self,
        settings: Settings | None = None,
        app_context: AppContext | None = None,
    ) -> None:
        self.settings = settings or Settings()
        self.app_context = app_context or AppContext(self.settings)
        self.counter = TokenCounter(self.settings.tiktoken_encoding)

    def assemble(
        self,
        repo_root: Path | str,
        query: str,
        *,
        total_budget: int | None = None,
        seed_limit: int = 12,
    ) -> ContextPackage:
        """Retrieve, expand via graph, prioritize core call chains, and pack within budget."""
        root = Path(repo_root).resolve()
        cfg = self.settings
        budget = total_budget if total_budget is not None else cfg.context_token_budget
        effective_budget = max(100, int(budget * (1.0 - cfg.token_safety_margin)))

        store = SQLiteStore(resolve_db_path(root, cfg))
        stats = store.get_stats()
        files_meta = {str(f["relative_path"]): f for f in store.get_all_files()}
        symbols_by_id = {s.id: s for s in store.get_all_symbols()}
        query_terms = {t.lower() for t in split_identifier(query).split() if len(t) > 1} | {
            t.lower() for t in query.split() if len(t) > 1
        }

        engine = RetrievalEngine.from_repo(root, cfg, app_context=self.app_context)
        with active_span(
            "context:assemble",
            "context",
            operation="context_assemble",
            context_token_budget=effective_budget,
            seed_limit=seed_limit,
        ):
            fused_hits = engine.search(query, limit=seed_limit)

            graph = build_dependency_graph(store, persist_resolutions=False)
            with active_span(
                "retrieval:graph_expansion",
                "retrieval",
                operation="graph_expansion",
                graph_expansion_depth=cfg.graph_max_hops,
                min_confidence=cfg.graph_min_confidence,
                candidates_retrieved=len(fused_hits[:6]),
            ) as g_attrs:
                graph_hits = expand_from_seeds(
                    graph,
                    fused_hits[:6],
                    max_hops=cfg.graph_max_hops,
                    max_results=20,
                    min_confidence=cfg.graph_min_confidence,
                    edge_weights=cfg.graph_edge_weights,
                    per_type_caps=cfg.graph_per_type_caps,
                    query_terms=query_terms,
                )
                g_attrs["candidates_retained"] = len(graph_hits)

        # Promote Interface.method -> ConcreteImpl.method via IMPLEMENTS edges
        promoted_impls: list[SearchHit] = []
        impl_to_iface: dict[str, str] = {}
        iface_ids_seen = {h.symbol_id for h in [*fused_hits, *graph_hits] if h.symbol_id}
        for hit in [*fused_hits, *graph_hits]:
            if not hit.symbol_id or hit.symbol_id not in symbols_by_id:
                continue
            sym = symbols_by_id[hit.symbol_id]
            parent = symbols_by_id.get(sym.parent_symbol_id or "")
            if (
                parent is None
                or parent.symbol_type != SymbolType.INTERFACE
                or parent.id not in graph
            ):
                continue
            for pred in graph.predecessors(parent.id):
                edata = graph.edges[pred, parent.id]
                if edata.get("relationship_type") != RelationshipType.IMPLEMENTS.value:
                    continue
                for impl_child in graph.successors(pred):
                    impl_sym = symbols_by_id.get(impl_child)
                    if (
                        impl_sym is not None
                        and impl_sym.name == sym.name
                        and impl_sym.symbol_type == SymbolType.METHOD
                    ):
                        impl_to_iface[impl_sym.id] = sym.id
                        if impl_sym.id not in iface_ids_seen:
                            iface_ids_seen.add(impl_sym.id)
                            promoted_impls.append(
                                SearchHit(
                                    entry_id=impl_sym.id,
                                    entry_type="symbol",
                                    file_path=impl_sym.file_path,
                                    symbol_id=impl_sym.id,
                                    qualified_name=impl_sym.qualified_name,
                                    symbol_type=impl_sym.symbol_type.value,
                                    signature=impl_sym.signature,
                                    start_line=impl_sym.start_line,
                                    end_line=impl_sym.end_line,
                                    score=round(max(hit.score * 0.98, 0.02), 6),
                                    source="graph",
                                    snippet=impl_sym.signature,
                                    reasons=[
                                        "1-hop implements (conf=0.95, resolved) for "
                                        + sym.qualified_name
                                    ],
                                    per_source_scores={"graph": round(hit.score * 0.98, 6)},
                                )
                            )

        # 1. Fixed budget reservations: AGENTS.md and Repository Map first
        agents_text: str | None = None
        agents_tokens = 0
        agents_path = root / "AGENTS.md"
        if agents_path.is_file() and cfg.agents_md_max_tokens > 0:
            raw_agents = agents_path.read_text(encoding="utf-8", errors="replace").strip()
            agents_text = self.counter.truncate_to_tokens(raw_agents, cfg.agents_md_max_tokens)
            agents_tokens = self.counter.count(agents_text)

        rem_for_map = max(100, effective_budget - agents_tokens - 100)
        map_budget = min(cfg.repo_map_token_budget, rem_for_map)
        with active_span(
            "retrieval:repo_map_pagerank",
            "retrieval",
            operation="repo_map_pagerank",
            repo_map_budget=map_budget,
        ) as map_attrs:
            repo_map = generate_repo_map(
                store,
                graph,
                seed_hits=fused_hits,
                token_budget=map_budget,
                include_tests=cfg.include_tests_in_rank,
            )
            map_tokens = self.counter.count(repo_map)
            map_attrs["estimated_context_tokens"] = map_tokens

        overview: dict[str, object] = {
            "repo_name": stats.get("repo_name") or root.name,
            "root_path": str(root),
            "git_branch": stats.get("git_branch"),
            "git_commit": stats.get("git_commit"),
            "indexed_files": stats.get("files", 0),
            "indexed_symbols": stats.get("symbols", 0),
        }
        overview_tokens = self.counter.count(
            "\n".join(f"{k}: {v}" for k, v in overview.items())
        )
        query_tokens = self.counter.count(query)

        used_tokens = query_tokens + overview_tokens + map_tokens + agents_tokens
        remaining_budget = max(0, effective_budget - used_tokens)

        # 2. Prepare deduplicated candidates across retrieval + graph expansion + impl promotions
        all_candidates = _dedupe_candidates([*fused_hits, *promoted_impls, *graph_hits])

        # Identify classes whose child methods are already in candidates so we avoid
        # emitting full class bodies that repeat already-included methods.
        classes_with_child_methods: set[str] = set()
        method_spans_by_file: dict[str, list[tuple[int, int]]] = {}
        fields_by_parent: dict[str, list[Symbol]] = {}
        for sym in symbols_by_id.values():
            if sym.symbol_type == SymbolType.FIELD and sym.parent_symbol_id:
                fields_by_parent.setdefault(sym.parent_symbol_id, []).append(sym)

        for hit in all_candidates:
            sym = symbols_by_id.get(hit.symbol_id) if hit.symbol_id else None
            if sym is not None and sym.symbol_type in {
                SymbolType.METHOD,
                SymbolType.CONSTRUCTOR,
                SymbolType.FUNCTION,
            }:
                if sym.parent_symbol_id:
                    classes_with_child_methods.add(sym.parent_symbol_id)
                method_spans_by_file.setdefault(hit.file_path, []).append(
                    (hit.start_line, hit.end_line)
                )

        # Assign strict priority & bucket: (1) fused seeds, (2) resolved core-chain & impls,
        # (3) real test methods, (4) everything else. Exclude standalone fields & test helpers.
        superseded_ifaces = set(impl_to_iface.values())
        prepared: list[tuple[int, float, int, SearchHit, str, int, str, str]] = []
        omitted_class_hits: list[SearchHit] = []
        for hit in all_candidates:
            sym = symbols_by_id.get(hit.symbol_id) if hit.symbol_id else None
            file_cat = str(files_meta.get(hit.file_path, {}).get("category", "source"))

            # Drop standalone field symbols unless query explicitly names that field
            if (
                sym is not None
                and sym.symbol_type == SymbolType.FIELD
                and sym.name.lower() not in query_terms
            ):
                continue

            # Test files: keep ONLY real @Test / test_* methods; drop helpers/fixtures
            if file_cat == "test" and (
                sym is None or not is_real_test_symbol(sym, file_cat)
            ):
                continue

            # Drop bare interface method signature if its concrete implementation is promoted
            if hit.symbol_id and hit.symbol_id in superseded_ifaces:
                continue

            is_class_like = (
                sym is not None
                and sym.symbol_type in {SymbolType.CLASS, SymbolType.INTERFACE}
            ) or hit.symbol_type in {"class", "interface"}
            if is_class_like:
                has_child = bool(hit.symbol_id and hit.symbol_id in classes_with_child_methods)
                if not has_child:
                    has_child = any(
                        hit.start_line <= ms and me <= hit.end_line
                        for ms, me in method_spans_by_file.get(hit.file_path, [])
                    )
                if has_child:
                    omitted_class_hits.append(hit)
                    continue

            content = _read_span(root, hit.file_path, hit.start_line, hit.end_line)
            if not content and hit.snippet:
                content = hit.snippet
            if not content:
                continue
            tok = self.counter.count(content)

            if file_cat == "test":
                priority, bucket = 3, "related_tests"
            elif file_cat == "docs":
                priority, bucket = 4, "documentation"
            elif hit.source != "graph":
                priority, bucket = 1, "relevant_symbols"
            else:
                reason_str = " ".join(hit.reasons).lower()
                is_core_hop1 = (
                    "1-hop" in reason_str
                    and ("calls" in reason_str or "implements" in reason_str)
                    and "ambiguous" not in reason_str
                )
                if is_core_hop1 or (hit.symbol_id in impl_to_iface):
                    priority, bucket = 2, "relevant_symbols"
                else:
                    priority, bucket = 4, "dependency_info"

            prepared.append(
                (priority, -hit.score, tok, hit, content, tok, file_cat, bucket)
            )

        # Sort by strict assembly priority tier, then highest score, then compact fit
        prepared.sort(key=lambda item: (item[0], item[1], item[2], item[3].file_path))

        relevant_files_set: list[str] = []
        relevant_symbols: list[AssembledItem] = []
        dependency_info: list[AssembledItem] = []
        related_tests: list[AssembledItem] = []
        documentation: list[AssembledItem] = []
        excluded_or_summarized: list[ExcludedOrSummarizedItem] = []

        for hit in omitted_class_hits:
            sym = symbols_by_id.get(hit.symbol_id) if hit.symbol_id else None
            skel_parts: list[str] = []
            if sym is not None:
                skel_parts.append(sym.signature)
                if sym.docstring:
                    skel_parts.append(f'"""{sym.docstring.splitlines()[0]}"""')
                for fld in fields_by_parent.get(sym.id, [])[:8]:
                    skel_parts.append(f"field {fld.signature}")
            elif hit.signature:
                skel_parts.append(hit.signature)
            skel_text = " | ".join(skel_parts)
            skel_tokens = self.counter.count(skel_text) if skel_text else 0
            if skel_text and skel_tokens <= remaining_budget:
                remaining_budget -= skel_tokens
                used_tokens += skel_tokens
                excluded_or_summarized.append(
                    ExcludedOrSummarizedItem(
                        file_path=hit.file_path,
                        qualified_name=hit.qualified_name,
                        start_line=hit.start_line,
                        end_line=hit.end_line,
                        status="summarized",
                        reason="Omitted full class body because child methods are included",
                        summary=skel_text,
                        token_count=skel_tokens,
                    )
                )
            else:
                excluded_or_summarized.append(
                    ExcludedOrSummarizedItem(
                        file_path=hit.file_path,
                        qualified_name=hit.qualified_name,
                        start_line=hit.start_line,
                        end_line=hit.end_line,
                        status="excluded",
                        reason="Omitted full class body because child methods are included",
                        summary="",
                        token_count=0,
                    )
                )

        for _prio, _neg_score, _t, hit, content, tok, _file_cat, bucket in prepared:
            if bucket == "related_tests" and len(related_tests) >= cfg.max_related_tests:
                continue
            if tok <= remaining_budget:
                remaining_budget -= tok
                used_tokens += tok
                if hit.file_path not in relevant_files_set:
                    relevant_files_set.append(hit.file_path)

                item = AssembledItem(
                    file_path=hit.file_path,
                    qualified_name=hit.qualified_name,
                    symbol_type=hit.symbol_type,
                    start_line=hit.start_line,
                    end_line=hit.end_line,
                    score=hit.score,
                    source=hit.source,
                    token_count=tok,
                    reasons=hit.reasons,
                    content=content,
                )
                if bucket == "related_tests":
                    related_tests.append(item)
                elif bucket == "documentation":
                    documentation.append(item)
                elif bucket == "dependency_info":
                    dependency_info.append(item)
                else:
                    relevant_symbols.append(item)
            else:
                # Never truncate mid-method: fall back to signature + docstring if available
                sym = symbols_by_id.get(hit.symbol_id) if hit.symbol_id else None
                summary_parts: list[str] = []
                if sym is not None:
                    summary_parts.append(sym.signature)
                    if sym.docstring:
                        summary_parts.append(f'"""{sym.docstring.splitlines()[0]}"""')
                elif hit.signature:
                    summary_parts.append(hit.signature)

                summary_text = " | ".join(summary_parts)
                summary_tokens = self.counter.count(summary_text) if summary_text else 0

                if summary_text and summary_tokens <= remaining_budget:
                    remaining_budget -= summary_tokens
                    used_tokens += summary_tokens
                    excluded_or_summarized.append(
                        ExcludedOrSummarizedItem(
                            file_path=hit.file_path,
                            qualified_name=hit.qualified_name,
                            start_line=hit.start_line,
                            end_line=hit.end_line,
                            status="summarized",
                            reason=(
                                f"Full body ({tok} tokens) exceeded remaining budget; "
                                "kept signature + docstring"
                            ),
                            summary=summary_text,
                            token_count=summary_tokens,
                        )
                    )
                else:
                    excluded_or_summarized.append(
                        ExcludedOrSummarizedItem(
                            file_path=hit.file_path,
                            qualified_name=hit.qualified_name,
                            start_line=hit.start_line,
                            end_line=hit.end_line,
                            status="excluded",
                            reason=f"Exceeded remaining budget ({tok} tokens needed)",
                            summary="",
                            token_count=0,
                        )
                    )

        retrieval_metadata: dict[str, object] = {
            "rrf_k": cfg.rrf_k,
            "reranker_enabled": cfg.enable_reranker,
            "seed_hits_count": len(fused_hits),
            "graph_expanded_count": len(graph_hits),
            "token_estimator": "fallback" if self.counter.using_fallback else cfg.tiktoken_encoding,
            "safety_margin": cfg.token_safety_margin,
            "raw_token_budget": budget,
        }

        final_ev_count = len(relevant_symbols) + len(dependency_info) + len(related_tests)
        with active_span(
            "context:evidence_pack",
            "context",
            operation="evidence_pack",
            context_token_budget=effective_budget,
            estimated_context_tokens=used_tokens,
            final_evidence_count=final_ev_count,
            excluded_count=len(excluded_or_summarized),
        ):
            get_metrics_registry().retrieval_final_evidence.observe(final_ev_count)

        return ContextPackage(
            user_query=query,
            repository_overview=overview,
            repository_map=repo_map,
            agents_md=agents_text,
            relevant_files=relevant_files_set,
            relevant_symbols=relevant_symbols,
            dependency_information=dependency_info,
            related_tests=related_tests,
            documentation=documentation,
            excluded_or_summarized=excluded_or_summarized,
            retrieval_metadata=retrieval_metadata,
            total_token_count=used_tokens,
            effective_token_budget=effective_budget,
        )
