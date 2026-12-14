"""NetworkX dependency graph, relationship resolution, trace, and graph expansion."""

from __future__ import annotations

from pathlib import PurePosixPath

import networkx as nx

from app.models.parsing import (
    ImportRecord,
    RelationshipType,
    ResolutionStatus,
    Symbol,
    SymbolType,
)
from app.models.repository import Language
from app.models.retrieval import SearchHit
from app.storage.sqlite_store import SQLiteStore

_EDGE_WEIGHTS: dict[str, float] = {
    RelationshipType.IMPLEMENTS.value: 0.95,
    RelationshipType.INHERITS.value: 0.90,
    RelationshipType.CALLS.value: 0.88,
    RelationshipType.TESTS.value: 0.70,
    RelationshipType.CONTAINS.value: 0.70,
    RelationshipType.IMPORTS.value: 0.50,
}

_DEFAULT_PER_TYPE_CAPS: dict[str, int] = {
    RelationshipType.CALLS.value: 8,
    RelationshipType.IMPLEMENTS.value: 4,
    RelationshipType.INHERITS.value: 4,
    RelationshipType.TESTS.value: 4,
    RelationshipType.CONTAINS.value: 3,
    RelationshipType.IMPORTS.value: 2,
}

_TEST_HELPERS_TO_IGNORE = {
    "when",
    "verify",
    "verifynointeractions",
    "verifynomoreinteractions",
    "never",
    "any",
    "times",
    "doreturn",
    "dothrow",
    "donothing",
    "doanswer",
    "given",
    "willreturn",
    "then",
    "thenreturn",
    "thenanswer",
    "assertthat",
    "assertthatthrownby",
    "assertequals",
    "asserttrue",
    "assertfalse",
    "assertthrows",
    "mock",
    "spy",
}


def is_real_test_symbol(sym: Symbol, file_category: str) -> bool:
    """Return True only for actual runnable test methods/functions (never helpers)."""
    if file_category != "test":
        return False
    if sym.language == Language.JAVA:
        if sym.symbol_type != SymbolType.METHOD:
            return False
        return any(
            dec.startswith(("@Test", "@ParameterizedTest", "@RepeatedTest"))
            for dec in sym.decorators
        )
    if sym.symbol_type not in {SymbolType.FUNCTION, SymbolType.METHOD}:
        return False
    return sym.name.startswith("test_")


def _narrow_by_receiver(receiver: str, candidates: list[Symbol]) -> list[Symbol]:
    """Disambiguate ``receiver.method`` candidates using parent class/interface name."""
    if len(candidates) <= 1 or not receiver:
        return candidates
    clean = receiver.rsplit(".", 1)[-1].lower()
    if clean in {"self", "this", "super"}:
        return candidates
    exact = [
        c
        for c in candidates
        if c.parent_qualified_name
        and c.parent_qualified_name.rsplit(".", 1)[-1].lower() == clean
    ]
    if exact:
        return exact
    partial = [
        c
        for c in candidates
        if c.parent_qualified_name
        and (
            clean in c.parent_qualified_name.rsplit(".", 1)[-1].lower()
            or c.parent_qualified_name.rsplit(".", 1)[-1].lower().startswith(clean)
        )
    ]
    return partial or candidates


def _resolve_import_to_files(
    imp: ImportRecord,
    files_by_module: dict[str, str],
    symbols_by_qual: dict[str, list[Symbol]],
) -> list[str]:
    """Resolve an ImportRecord to matching indexed file paths."""
    matched: list[str] = []
    mod = imp.module_name

    if imp.is_relative:
        # Resolve relative to source file directory
        src_parts = list(PurePosixPath(imp.file_path).parts[:-1])
        candidate_mod = ".".join([*src_parts, mod]) if mod != "." else ".".join(src_parts)
        if candidate_mod in files_by_module:
            matched.append(files_by_module[candidate_mod])
        for name in imp.imported_names:
            sub_mod = f"{candidate_mod}.{name}" if candidate_mod else name
            if sub_mod in files_by_module:
                matched.append(files_by_module[sub_mod])
        return list(dict.fromkeys(matched))

    if mod in files_by_module:
        matched.append(files_by_module[mod])
    for name in imp.imported_names:
        if name == "*":
            continue
        qual = f"{mod}.{name}"
        if qual in files_by_module:
            matched.append(files_by_module[qual])
        for sym in symbols_by_qual.get(qual, []):
            matched.append(sym.file_path)

    return list(dict.fromkeys(matched))


def build_dependency_graph(store: SQLiteStore, persist_resolutions: bool = True) -> nx.DiGraph:
    """Construct a directed NetworkX graph from SQLite symbols, imports, and relationships."""
    graph = nx.DiGraph()

    files = store.get_all_files()
    symbols = store.get_all_symbols()
    imports = store.get_all_imports()
    raw_rels = store.get_all_relationships()

    files_by_path: dict[str, dict[str, object]] = {str(f["relative_path"]): f for f in files}
    files_by_module: dict[str, str] = {}
    for f in files:
        rel_path = str(f["relative_path"])
        posix = PurePosixPath(rel_path)
        parts = list(posix.parts)
        if parts:
            stem = PurePosixPath(parts[-1]).stem
            mod_parts = parts[:-1] if stem == "__init__" and len(parts) > 1 else [*parts[:-1], stem]
            files_by_module[".".join(mod_parts)] = rel_path

    # Add file nodes
    for rel_path, f in files_by_path.items():
        cat = str(f["category"])
        graph.add_node(
            f"file:{rel_path}",
            kind="file",
            file_path=rel_path,
            language=str(f["language"]),
            category=cat,
            is_test=(cat == "test"),
            qualified_name=rel_path,
            start_line=1,
            end_line=1,
        )

    # Index symbols for fast resolution
    sym_by_id: dict[str, Symbol] = {}
    symbols_by_qual: dict[str, list[Symbol]] = {}
    symbols_by_name: dict[str, list[Symbol]] = {}
    symbols_by_file: dict[str, list[Symbol]] = {}

    for sym in symbols:
        sym_by_id[sym.id] = sym
        symbols_by_qual.setdefault(sym.qualified_name, []).append(sym)
        symbols_by_name.setdefault(sym.name, []).append(sym)
        symbols_by_file.setdefault(sym.file_path, []).append(sym)

        file_cat = str(files_by_path.get(sym.file_path, {}).get("category", "source"))
        graph.add_node(
            sym.id,
            kind="symbol",
            name=sym.name,
            qualified_name=sym.qualified_name,
            symbol_type=sym.symbol_type.value,
            file_path=sym.file_path,
            category=file_cat,
            is_test=(file_cat == "test"),
            is_real_test=is_real_test_symbol(sym, file_cat),
            start_line=sym.start_line,
            end_line=sym.end_line,
            signature=sym.signature,
            language=sym.language.value,
        )

        # CONTAINS edge from parent symbol or file node
        parent_node = sym.parent_symbol_id if sym.parent_symbol_id else f"file:{sym.file_path}"
        if parent_node in graph or sym.parent_symbol_id in sym_by_id:
            graph.add_edge(
                parent_node,
                sym.id,
                relationship_type=RelationshipType.CONTAINS.value,
                confidence=1.0,
                resolution_status=ResolutionStatus.RESOLVED.value,
                label="contains",
            )

    # Ensure CONTAINS edges for symbols whose parent appeared later in list
    for sym in symbols:
        parent_node = sym.parent_symbol_id if sym.parent_symbol_id else f"file:{sym.file_path}"
        if not graph.has_edge(parent_node, sym.id) and parent_node in graph:
            graph.add_edge(
                parent_node,
                sym.id,
                relationship_type=RelationshipType.CONTAINS.value,
                confidence=1.0,
                resolution_status=ResolutionStatus.RESOLVED.value,
                label="contains",
            )

    # Imported symbol/file mapping per source file
    imported_files_by_src: dict[str, set[str]] = {}
    for imp in imports:
        target_files = _resolve_import_to_files(imp, files_by_module, symbols_by_qual)
        src_file_node = f"file:{imp.file_path}"
        for tf in target_files:
            imported_files_by_src.setdefault(imp.file_path, set()).add(tf)
            tgt_file_node = f"file:{tf}"
            if src_file_node in graph and tgt_file_node in graph:
                graph.add_edge(
                    src_file_node,
                    tgt_file_node,
                    relationship_type=RelationshipType.IMPORTS.value,
                    confidence=0.95,
                    resolution_status=ResolutionStatus.RESOLVED.value,
                    label=f"imports {imp.module_name}",
                )

    # Resolve syntactic relationships (INHERITS, IMPLEMENTS, CALLS)
    updates: list[tuple[str | None, float, str, int]] = []

    for row_id, _existing_tgt, rel in raw_rels:
        src_sym = sym_by_id.get(rel.source_symbol_id) if rel.source_symbol_id else None
        src_file = rel.source_file_path
        src_is_test = str(files_by_path.get(src_file, {}).get("category", "")) == "test"

        target_name = rel.target_name
        short_name = target_name.split(".")[-1]
        candidates: list[Symbol] = []
        confidence = rel.confidence
        status = ResolutionStatus.UNRESOLVED

        if rel.relationship_type in {RelationshipType.INHERITS, RelationshipType.IMPLEMENTS}:
            same_file_types = [
                s
                for s in symbols_by_file.get(src_file, [])
                if s.name == short_name
                and s.symbol_type in {SymbolType.CLASS, SymbolType.INTERFACE}
            ]
            if same_file_types:
                candidates = same_file_types
                confidence = 0.92
            else:
                imported = [
                    s
                    for tf in imported_files_by_src.get(src_file, set())
                    for s in symbols_by_file.get(tf, [])
                    if s.name == short_name
                    and s.symbol_type in {SymbolType.CLASS, SymbolType.INTERFACE}
                ]
                if imported:
                    candidates = imported
                    confidence = 0.88
                else:
                    global_types = [
                        s
                        for s in symbols_by_name.get(short_name, [])
                        if s.symbol_type in {SymbolType.CLASS, SymbolType.INTERFACE}
                    ]
                    candidates = global_types
                    confidence = 0.75 if len(candidates) == 1 else 0.45
        else:
            # CALLS resolution
            if target_name.startswith(("self.", "this.")) and src_sym and src_sym.parent_symbol_id:
                parent_cls = sym_by_id.get(src_sym.parent_symbol_id)
                if parent_cls:
                    # Direct method on same class
                    class_methods = [
                        s
                        for s in symbols_by_file.get(src_file, [])
                        if s.parent_symbol_id == parent_cls.id and s.name == short_name
                    ]
                    if class_methods:
                        candidates = class_methods
                        confidence = 0.85

            if not candidates and "." in target_name:
                receiver = target_name.rsplit(".", 1)[0]
                imported_syms = [
                    s
                    for tf in imported_files_by_src.get(src_file, set())
                    for s in symbols_by_file.get(tf, [])
                    if s.name == short_name
                ]
                imported_syms = _narrow_by_receiver(receiver, imported_syms)
                if imported_syms:
                    candidates = imported_syms
                    confidence = 0.85 if len(imported_syms) == 1 else 0.45
                else:
                    same_file_syms = [
                        s for s in symbols_by_file.get(src_file, []) if s.name == short_name
                    ]
                    if same_file_syms:
                        candidates = same_file_syms
                        confidence = 0.68
                    else:
                        global_syms = [
                            s
                            for s in symbols_by_name.get(short_name, [])
                            if s.symbol_type
                            in {SymbolType.METHOD, SymbolType.FUNCTION, SymbolType.CONSTRUCTOR}
                        ]
                        global_syms = _narrow_by_receiver(receiver, global_syms)
                        if len(global_syms) == 1:
                            candidates = global_syms
                            confidence = 0.65
            elif not candidates:
                # Bare function/constructor call: check same file -> imported -> global unique
                same_file_syms = [
                    s for s in symbols_by_file.get(src_file, []) if s.name == short_name
                ]
                if same_file_syms:
                    candidates = same_file_syms
                    confidence = 0.82
                else:
                    imported_syms = [
                        s
                        for tf in imported_files_by_src.get(src_file, set())
                        for s in symbols_by_file.get(tf, [])
                        if s.name == short_name
                    ]
                    if imported_syms:
                        candidates = imported_syms
                        confidence = 0.78 if len(imported_syms) == 1 else 0.48

        if len(candidates) == 1:
            status = ResolutionStatus.RESOLVED
            tgt_id: str | None = candidates[0].id
        elif len(candidates) > 1:
            status = ResolutionStatus.AMBIGUOUS
            tgt_id = candidates[0].id
            confidence = min(confidence, 0.50)
        else:
            status = ResolutionStatus.UNRESOLVED
            tgt_id = None
            confidence = min(confidence, 0.35)

        updates.append((tgt_id, round(confidence, 3), status.value, row_id))

        src_node = rel.source_symbol_id or f"file:{src_file}"
        if src_node in graph:
            for cand in candidates[:3]:
                if cand.id in graph:
                    graph.add_edge(
                        src_node,
                        cand.id,
                        relationship_type=rel.relationship_type.value,
                        confidence=round(confidence, 3),
                        resolution_status=status.value,
                        label=target_name,
                    )
                    is_real_test = bool(
                        src_is_test
                        and src_sym is not None
                        and is_real_test_symbol(src_sym, "test")
                    )
                    tgt_is_prod = (
                        str(files_by_path.get(cand.file_path, {}).get("category", "")) != "test"
                    )
                    fp_lower = cand.file_path.replace("\\", "/").lower()
                    dto_dirs = ("/dto/", "/dtos/", "/entity/", "/entities/", "/model/", "/models/")
                    is_dto_or_entity = any(seg in fp_lower for seg in dto_dirs)
                    not_helper = short_name.lower() not in _TEST_HELPERS_TO_IGNORE
                    if (
                        is_real_test
                        and rel.relationship_type == RelationshipType.CALLS
                        and tgt_is_prod
                        and not is_dto_or_entity
                        and cand.symbol_type != SymbolType.FIELD
                        and not_helper
                        and status == ResolutionStatus.RESOLVED
                    ):
                        graph.add_edge(
                            src_node,
                            cand.id,
                            relationship_type=RelationshipType.TESTS.value,
                            confidence=0.88,
                            resolution_status=status.value,
                            label=f"tests {cand.name}",
                        )

    if persist_resolutions and updates:
        with store.connect() as conn:
            conn.executemany(
                """
                UPDATE relationships
                SET target_symbol_id = ?, confidence = ?, resolution_status = ?
                WHERE id = ?
                """,
                updates,
            )

    return graph


def _interface_impl_methods(
    graph: nx.DiGraph,
    iface_method_id: str,
) -> list[str]:
    """For ``Interface.method``, find ``Impl.method`` nodes where ``Impl IMPLEMENTS Interface``."""
    mdata = graph.nodes[iface_method_id]
    method_name = str(mdata.get("name", ""))
    if not method_name or mdata.get("symbol_type") != SymbolType.METHOD.value:
        return []
    impl_methods: list[str] = []
    for iface_id in graph.predecessors(iface_method_id):
        idata = graph.nodes[iface_id]
        if idata.get("symbol_type") != SymbolType.INTERFACE.value:
            continue
        if (
            graph.edges[iface_id, iface_method_id].get("relationship_type")
            != RelationshipType.CONTAINS.value
        ):
            continue
        for impl_cls_id in graph.predecessors(iface_id):
            if (
                graph.edges[impl_cls_id, iface_id].get("relationship_type")
                != RelationshipType.IMPLEMENTS.value
            ):
                continue
            for child_id in graph.successors(impl_cls_id):
                if (
                    graph.edges[impl_cls_id, child_id].get("relationship_type")
                    == RelationshipType.CONTAINS.value
                    and str(graph.nodes[child_id].get("name", "")) == method_name
                    and graph.nodes[child_id].get("symbol_type") == SymbolType.METHOD.value
                ):
                    impl_methods.append(child_id)
    return impl_methods


def expand_from_seeds(
    graph: nx.DiGraph,
    seed_hits: list[SearchHit],
    max_hops: int = 2,
    max_results: int = 15,
    hop_decay: float = 0.55,
    min_confidence: float = 0.60,
    edge_weights: dict[str, float] | None = None,
    per_type_caps: dict[str, int] | None = None,
    query_terms: set[str] | None = None,
) -> list[SearchHit]:
    """Expand 1-2 hops from production seed hits with confidence/type/test/field guards."""
    if not seed_hits or graph.number_of_nodes() == 0:
        return []

    weights = edge_weights or _EDGE_WEIGHTS
    caps = per_type_caps or _DEFAULT_PER_TYPE_CAPS
    q_terms = {t.lower() for t in query_terms} if query_terms else set()

    def _is_excluded_field(ndata: dict[str, object]) -> bool:
        if ndata.get("symbol_type") != SymbolType.FIELD.value:
            return False
        name = str(ndata.get("name", "")).lower()
        return name not in q_terms

    seed_nodes: list[tuple[str, float, str]] = []
    seen_seed_nodes: set[str] = set()
    for hit in seed_hits:
        node_id = (
            hit.symbol_id
            if hit.symbol_id and hit.symbol_id in graph
            else f"file:{hit.file_path}"
        )
        if node_id not in graph or node_id in seen_seed_nodes:
            continue
        ndata = graph.nodes[node_id]
        # Never expand FROM a test file/symbol or an isolated field node
        if ndata.get("is_test") or ndata.get("category") == "test":
            continue
        if _is_excluded_field(ndata):
            continue
        seen_seed_nodes.add(node_id)
        seed_nodes.append((node_id, max(hit.score, 0.01), hit.qualified_name or hit.file_path))

    best_discovered: dict[str, tuple[float, str, SearchHit]] = {}

    def _make_hit(nid: str, score_val: float, trail: list[str]) -> SearchHit:
        ndata = graph.nodes[nid]
        if ndata.get("kind") == "symbol":
            return SearchHit(
                entry_id=nid,
                entry_type="symbol",
                file_path=str(ndata["file_path"]),
                symbol_id=nid,
                qualified_name=str(ndata.get("qualified_name", nid)),
                symbol_type=str(ndata.get("symbol_type", "")),
                signature=str(ndata.get("signature", "")),
                start_line=int(ndata.get("start_line", 1)),
                end_line=int(ndata.get("end_line", 1)),
                score=round(score_val, 6),
                source="graph",
                snippet=str(ndata.get("signature", "")),
                reasons=trail,
                per_source_scores={"graph": round(score_val, 6)},
            )
        return SearchHit(
            entry_id=nid,
            entry_type="file",
            file_path=str(ndata["file_path"]),
            symbol_id=None,
            qualified_name=str(ndata["file_path"]),
            symbol_type="file",
            signature=str(ndata.get("language", "")),
            start_line=1,
            end_line=1,
            score=round(score_val, 6),
            source="graph",
            snippet="",
            reasons=trail,
            per_source_scores={"graph": round(score_val, 6)},
        )

    for start_node, seed_score, seed_label in seed_nodes:
        frontier: list[tuple[str, int, float, list[str]]] = [(start_node, 0, seed_score, [])]
        visited_at_depth: dict[str, int] = {start_node: 0}

        while frontier:
            cur_node, depth, cur_score, trail = frontier.pop(0)
            if depth >= max_hops:
                continue
            next_depth = depth + 1

            neighbors: list[tuple[str, str, dict[str, object]]] = []
            for nbr in graph.successors(cur_node):
                neighbors.append((nbr, "outgoing", dict(graph.edges[cur_node, nbr])))
            for nbr in graph.predecessors(cur_node):
                neighbors.append((nbr, "incoming", dict(graph.edges[nbr, cur_node])))

            for nbr, direction, edata in neighbors:
                if nbr in seen_seed_nodes:
                    continue
                rel_type = str(edata.get("relationship_type", "calls"))
                if rel_type == RelationshipType.CONTAINS.value and direction == "incoming":
                    continue
                conf = float(edata.get("confidence", 0.5))
                res_status = str(edata.get("resolution_status", "unresolved"))

                # Drop low-confidence/unresolved edges at hop >= 2 (incl. ambiguous hop 2)
                if next_depth >= 2 and (
                    res_status != ResolutionStatus.RESOLVED.value or conf < min_confidence
                ):
                    continue
                if res_status == ResolutionStatus.UNRESOLVED.value or conf < (min_confidence * 0.8):
                    continue

                ndata = graph.nodes[nbr]
                if _is_excluded_field(ndata):
                    continue
                # Skip test helpers inside test files; only real @Test / test_* methods qualify
                if ndata.get("is_test") and ndata.get("kind") == "symbol" and not ndata.get(
                    "is_real_test"
                ):
                    continue

                edge_weight = weights.get(rel_type, 0.6)
                decayed = cur_score * hop_decay * edge_weight * conf
                step_desc = (
                    f"{next_depth}-hop {direction} {rel_type} "
                    f"(conf={conf:.2f}, {res_status}) from {seed_label}"
                )
                new_trail = [*trail, step_desc]
                hit = _make_hit(nbr, decayed, new_trail)
                existing = best_discovered.get(nbr)
                if existing is None or decayed > existing[0]:
                    best_discovered[nbr] = (decayed, rel_type, hit)

                # Never traverse FROM a test node into its other mocks/helpers
                can_expand_further = (
                    res_status == ResolutionStatus.RESOLVED.value
                    and conf >= min_confidence
                    and not ndata.get("is_test")
                    and ndata.get("symbol_type") != SymbolType.FIELD.value
                )
                if can_expand_further:
                    prev_depth = visited_at_depth.get(nbr)
                    if prev_depth is None or next_depth < prev_depth:
                        visited_at_depth[nbr] = next_depth
                        frontier.append((nbr, next_depth, decayed, new_trail))

                # Bridge Interface.method -> ConcreteImpl.method via IMPLEMENTS
                if rel_type == RelationshipType.CALLS.value and direction == "outgoing":
                    for impl_id in _interface_impl_methods(graph, nbr):
                        impl_score = cur_score * hop_decay * weights.get(
                            RelationshipType.IMPLEMENTS.value, 0.95
                        )
                        qname = ndata.get("qualified_name", nbr)
                        impl_trail = [
                            *new_trail,
                            f"{next_depth}-hop implements (conf=0.95, resolved) via {qname}",
                        ]
                        impl_hit = _make_hit(impl_id, impl_score, impl_trail)
                        ex_impl = best_discovered.get(impl_id)
                        if ex_impl is None or impl_score > ex_impl[0]:
                            best_discovered[impl_id] = (
                                impl_score,
                                RelationshipType.IMPLEMENTS.value,
                                impl_hit,
                            )
                        prev_d = visited_at_depth.get(impl_id)
                        if prev_d is None or next_depth < prev_d:
                            visited_at_depth[impl_id] = next_depth
                            frontier.append((impl_id, next_depth, impl_score, impl_trail))

    ranked_pairs = sorted(
        best_discovered.values(),
        key=lambda t: (-t[0], t[2].file_path, t[2].start_line),
    )
    selected: list[SearchHit] = []
    type_counts: dict[str, int] = {}
    for _sc, rel_type, hit in ranked_pairs:
        cap = caps.get(rel_type, max_results)
        if type_counts.get(rel_type, 0) >= cap:
            continue
        type_counts[rel_type] = type_counts.get(rel_type, 0) + 1
        selected.append(hit)
        if len(selected) >= max_results:
            break
    return selected


def trace_symbol(
    graph: nx.DiGraph,
    store: SQLiteStore,
    symbol_query: str,
) -> dict[str, object]:
    """Return callers, callees, parents, implementations, imports, and tests for a symbol."""
    matches = store.get_symbols_by_query(symbol_query)
    if not matches:
        return {"query": symbol_query, "matches": []}

    traced: list[dict[str, object]] = []
    for sym in matches[:5]:
        entry: dict[str, object] = {
            "symbol": {
                "id": sym.id,
                "qualified_name": sym.qualified_name,
                "symbol_type": sym.symbol_type.value,
                "file_path": sym.file_path,
                "lines": f"{sym.start_line}-{sym.end_line}",
                "signature": sym.signature,
            },
            "callers": [],
            "callees": [],
            "parents": [],
            "implementations_or_subclasses": [],
            "tests": [],
            "file_imports": [],
        }
        if sym.id in graph:
            for pred in graph.predecessors(sym.id):
                edata = graph.edges[pred, sym.id]
                pdata = graph.nodes[pred]
                info = {
                    "qualified_name": pdata.get("qualified_name", pred),
                    "file_path": pdata.get("file_path", ""),
                    "confidence": edata.get("confidence", 0.0),
                    "resolution_status": edata.get("resolution_status", "unresolved"),
                }
                rtype = edata.get("relationship_type")
                if rtype == RelationshipType.CALLS.value:
                    entry["callers"].append(info)  # type: ignore[attr-defined]
                elif rtype in {RelationshipType.INHERITS.value, RelationshipType.IMPLEMENTS.value}:
                    entry["implementations_or_subclasses"].append(info)  # type: ignore[attr-defined]
                elif rtype == RelationshipType.TESTS.value:
                    entry["tests"].append(info)  # type: ignore[attr-defined]

            for succ in graph.successors(sym.id):
                edata = graph.edges[sym.id, succ]
                sdata = graph.nodes[succ]
                info = {
                    "qualified_name": sdata.get("qualified_name", succ),
                    "file_path": sdata.get("file_path", ""),
                    "confidence": edata.get("confidence", 0.0),
                    "resolution_status": edata.get("resolution_status", "unresolved"),
                }
                rtype = edata.get("relationship_type")
                if rtype == RelationshipType.CALLS.value:
                    entry["callees"].append(info)  # type: ignore[attr-defined]
                elif rtype in {RelationshipType.INHERITS.value, RelationshipType.IMPLEMENTS.value}:
                    entry["parents"].append(info)  # type: ignore[attr-defined]

        file_node = f"file:{sym.file_path}"
        if file_node in graph:
            for succ in graph.successors(file_node):
                edata = graph.edges[file_node, succ]
                if edata.get("relationship_type") == RelationshipType.IMPORTS.value:
                    entry["file_imports"].append(graph.nodes[succ].get("file_path", succ))  # type: ignore[attr-defined]
            for pred in graph.predecessors(file_node):
                edata = graph.edges[pred, file_node]
                if edata.get("relationship_type") == RelationshipType.TESTS.value:
                    entry["tests"].append(  # type: ignore[attr-defined]
                        {
                            "qualified_name": graph.nodes[pred].get("file_path", pred),
                            "file_path": graph.nodes[pred].get("file_path", ""),
                            "confidence": edata.get("confidence", 0.0),
                            "resolution_status": edata.get("resolution_status", "resolved"),
                        }
                    )

        traced.append(entry)

    return {"query": symbol_query, "matches": traced}
