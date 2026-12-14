"""Java Tree-sitter parser driven by ``queries/java.scm``."""

from __future__ import annotations

from dataclasses import dataclass

import tree_sitter
import tree_sitter_java

from app.logging_config import get_logger
from app.models.parsing import (
    ImportRecord,
    ParseError,
    ParseResult,
    RawRelationship,
    RelationshipType,
    ResolutionStatus,
    Symbol,
    SymbolType,
)
from app.models.repository import Language
from app.parsing.base import (
    load_scm_query,
    make_symbol_id,
    module_name_from_path,
    node_text,
)

logger = get_logger("parsing.java")


@dataclass(slots=True)
class _JavaScope:
    start_byte: int
    end_byte: int
    symbol: Symbol


def _extract_annotations(decl_node: tree_sitter.Node, source_bytes: bytes) -> list[str]:
    """Extract Java annotations from a declaration's modifiers child."""
    annotations: list[str] = []
    for child in decl_node.children:
        if child.type == "modifiers":
            for mod in child.named_children:
                if mod.type in {"marker_annotation", "annotation"}:
                    annotations.append(" ".join(node_text(mod, source_bytes).split()))
    return annotations


def _extract_leading_javadoc(
    decl_node: tree_sitter.Node, source_bytes: bytes
) -> str | None:
    """Extract preceding Javadoc/block comment directly before ``decl_node`` if present."""
    prev = decl_node.prev_named_sibling
    if prev is not None and prev.type in {"block_comment", "comment"}:
        raw = node_text(prev, source_bytes).strip()
        if raw.startswith("/**"):
            cleaned_lines = [
                ln.strip().lstrip("/*").rstrip("*/").strip()
                for ln in raw.splitlines()
            ]
            joined = "\n".join(ln for ln in cleaned_lines if ln)
            return joined or None
    return None


def _extract_java_params(params_node: tree_sitter.Node | None, source_bytes: bytes) -> list[str]:
    if params_node is None:
        return []
    params: list[str] = []
    for child in params_node.named_children:
        if child.type in {"formal_parameter", "spread_parameter", "receiver_parameter"}:
            text = " ".join(node_text(child, source_bytes).split())
            if text:
                params.append(text)
    return params


def _extract_type_list(node: tree_sitter.Node | None, source_bytes: bytes) -> list[str]:
    if node is None:
        return []
    types: list[str] = []
    for child in node.named_children:
        if child.type == "type_list":
            for t in child.named_children:
                txt = node_text(t, source_bytes).strip()
                if txt:
                    types.append(txt)
        else:
            txt = node_text(child, source_bytes).strip()
            if txt:
                types.append(txt)
    return types


def _parse_java_import(
    imp_node: tree_sitter.Node, file_path: str, source_bytes: bytes
) -> ImportRecord | None:
    raw = node_text(imp_node, source_bytes).strip().rstrip(";").strip()
    if not raw.startswith("import "):
        return None
    target = raw[len("import ") :].strip()
    if target.startswith("static "):
        target = target[len("static ") :].strip()
    if target.endswith(".*"):
        mod = target[:-2]
        imported = ["*"]
    elif "." in target:
        mod, cls = target.rsplit(".", 1)
        imported = [cls]
    else:
        mod = target
        imported = []
    return ImportRecord(
        file_path=file_path,
        language=Language.JAVA,
        module_name=mod,
        imported_names=imported,
        is_relative=False,
        line_number=imp_node.start_point[0] + 1,
    )


class JavaParser:
    """Deterministic Java parser using tree-sitter-java and ``queries/java.scm``."""

    language = Language.JAVA

    def __init__(self) -> None:
        self._ts_language = tree_sitter.Language(tree_sitter_java.language())
        self._parser = tree_sitter.Parser(self._ts_language)
        self._query = tree_sitter.Query(self._ts_language, load_scm_query("java.scm"))

    def parse(self, file_path: str, source_bytes: bytes) -> ParseResult:
        """Parse Java source bytes into symbols, imports, relationships, and parse errors."""
        tree = self._parser.parse(source_bytes)
        cursor = tree_sitter.QueryCursor(self._query)
        matches = cursor.matches(tree.root_node)

        package_name: str | None = None
        import_nodes: list[tree_sitter.Node] = []
        type_defs: dict[tuple[int, int], tuple[str, dict[str, list[tree_sitter.Node]]]] = {}
        ctor_defs: dict[tuple[int, int], dict[str, list[tree_sitter.Node]]] = {}
        method_defs: dict[tuple[int, int], dict[str, list[tree_sitter.Node]]] = {}
        field_defs: list[dict[str, list[tree_sitter.Node]]] = []
        call_matches: list[dict[str, list[tree_sitter.Node]]] = []
        error_nodes: list[tree_sitter.Node] = []

        for _idx, captures in matches:
            if "package.decl" in captures:
                pnode = captures["package.decl"][0]
                raw_pkg = node_text(pnode, source_bytes).strip().rstrip(";")
                if raw_pkg.startswith("package "):
                    package_name = raw_pkg[len("package ") :].strip()
            elif "import.decl" in captures:
                import_nodes.extend(captures["import.decl"])
            elif "class.def" in captures:
                n = captures["class.def"][0]
                type_defs[(n.start_byte, n.end_byte)] = ("class", captures)
            elif "interface.def" in captures:
                n = captures["interface.def"][0]
                type_defs[(n.start_byte, n.end_byte)] = ("interface", captures)
            elif "enum.def" in captures:
                n = captures["enum.def"][0]
                type_defs[(n.start_byte, n.end_byte)] = ("enum", captures)
            elif "ctor.def" in captures:
                n = captures["ctor.def"][0]
                ctor_defs[(n.start_byte, n.end_byte)] = captures
            elif "method.def" in captures:
                n = captures["method.def"][0]
                method_defs[(n.start_byte, n.end_byte)] = captures
            elif "field.decl" in captures:
                field_defs.append(captures)
            elif "call.expr" in captures:
                call_matches.append(captures)
            elif "parse.error" in captures:
                error_nodes.extend(captures["parse.error"])

        base_qual = package_name or module_name_from_path(file_path)
        ordered_items: list[tuple[int, int, str, dict[str, list[tree_sitter.Node]]]] = []
        for (sb, eb), (kind, caps) in type_defs.items():
            ordered_items.append((sb, -eb, kind, caps))
        for (sb, eb), caps in ctor_defs.items():
            ordered_items.append((sb, -eb, "ctor", caps))
        for (sb, eb), caps in method_defs.items():
            ordered_items.append((sb, -eb, "method", caps))
        ordered_items.sort()

        symbols: list[Symbol] = []
        scopes: list[_JavaScope] = []
        relationships: list[RawRelationship] = []

        def enclosing_scope(sb: int, eb: int) -> _JavaScope | None:
            best: _JavaScope | None = None
            for sc in scopes:
                is_smaller = (
                    best is None
                    or (sc.end_byte - sc.start_byte) < (best.end_byte - best.start_byte)
                )
                if sc.start_byte <= sb and eb <= sc.end_byte and is_smaller:
                    best = sc
            return best

        def enclosing_type_scope(sb: int, eb: int) -> _JavaScope | None:
            best: _JavaScope | None = None
            for sc in scopes:
                if (
                    sc.symbol.symbol_type in {SymbolType.CLASS, SymbolType.INTERFACE}
                    and sc.start_byte <= sb
                    and eb <= sc.end_byte
                    and (
                        best is None
                        or (sc.end_byte - sc.start_byte) < (best.end_byte - best.start_byte)
                    )
                ):
                    best = sc
            return best

        for sb, neg_eb, kind, caps in ordered_items:
            eb = -neg_eb
            parent = enclosing_scope(sb, eb)
            parent_qual = parent.symbol.qualified_name if parent else base_qual
            parent_id = parent.symbol.id if parent else None

            if kind in {"class", "interface", "enum"}:
                node_key = f"{kind}.def"
                name_key = f"{kind}.name"
                dnode = caps[node_key][0]
                name = node_text(caps[name_key][0], source_bytes).strip()
                qual = f"{parent_qual}.{name}"
                sym_type = SymbolType.INTERFACE if kind == "interface" else SymbolType.CLASS

                supers = _extract_type_list(caps.get("class.super", [None])[0], source_bytes)
                ifaces = _extract_type_list(caps.get("class.interfaces", [None])[0], source_bytes)
                sig_parts = [f"{kind} {name}"]
                if supers:
                    sig_parts.append(f"extends {', '.join(supers)}")
                if ifaces:
                    sig_parts.append(f"implements {', '.join(ifaces)}")
                sig = " ".join(sig_parts)

                sym = Symbol(
                    id=make_symbol_id(Language.JAVA, file_path, sym_type, qual, sig),
                    name=name,
                    qualified_name=qual,
                    symbol_type=sym_type,
                    language=Language.JAVA,
                    file_path=file_path,
                    start_line=dnode.start_point[0] + 1,
                    end_line=dnode.end_point[0] + 1,
                    signature=sig,
                    parent_symbol_id=parent_id,
                    parent_qualified_name=parent_qual if parent else None,
                    decorators=_extract_annotations(dnode, source_bytes),
                    docstring=_extract_leading_javadoc(dnode, source_bytes),
                )
                symbols.append(sym)
                scopes.append(_JavaScope(start_byte=sb, end_byte=eb, symbol=sym))

                for sup in supers:
                    relationships.append(
                        RawRelationship(
                            source_symbol_id=sym.id,
                            source_qualified_name=sym.qualified_name,
                            source_file_path=file_path,
                            target_name=sup,
                            relationship_type=RelationshipType.INHERITS,
                            confidence=0.85,
                            resolution_status=ResolutionStatus.UNRESOLVED,
                            line_number=dnode.start_point[0] + 1,
                        )
                    )
                for iface in ifaces:
                    relationships.append(
                        RawRelationship(
                            source_symbol_id=sym.id,
                            source_qualified_name=sym.qualified_name,
                            source_file_path=file_path,
                            target_name=iface,
                            relationship_type=RelationshipType.IMPLEMENTS,
                            confidence=0.85,
                            resolution_status=ResolutionStatus.UNRESOLVED,
                            line_number=dnode.start_point[0] + 1,
                        )
                    )

            elif kind == "ctor":
                cnode = caps["ctor.def"][0]
                name = node_text(caps["ctor.name"][0], source_bytes).strip()
                params = _extract_java_params(caps.get("ctor.params", [None])[0], source_bytes)
                qual = f"{parent_qual}.{name}"
                sig = f"{name}({', '.join(params)})"
                sym = Symbol(
                    id=make_symbol_id(
                        Language.JAVA, file_path, SymbolType.CONSTRUCTOR, qual, sig
                    ),
                    name=name,
                    qualified_name=qual,
                    symbol_type=SymbolType.CONSTRUCTOR,
                    language=Language.JAVA,
                    file_path=file_path,
                    start_line=cnode.start_point[0] + 1,
                    end_line=cnode.end_point[0] + 1,
                    signature=sig,
                    parent_symbol_id=parent_id,
                    parent_qualified_name=parent_qual,
                    parameters=params,
                    decorators=_extract_annotations(cnode, source_bytes),
                    docstring=_extract_leading_javadoc(cnode, source_bytes),
                )
                symbols.append(sym)
                scopes.append(_JavaScope(start_byte=sb, end_byte=eb, symbol=sym))

            else:
                mnode = caps["method.def"][0]
                name = node_text(caps["method.name"][0], source_bytes).strip()
                ret_type = " ".join(
                    node_text(caps["method.return_type"][0], source_bytes).split()
                )
                params = _extract_java_params(caps.get("method.params", [None])[0], source_bytes)
                qual = f"{parent_qual}.{name}"
                sig = f"{ret_type} {name}({', '.join(params)})"
                sym = Symbol(
                    id=make_symbol_id(Language.JAVA, file_path, SymbolType.METHOD, qual, sig),
                    name=name,
                    qualified_name=qual,
                    symbol_type=SymbolType.METHOD,
                    language=Language.JAVA,
                    file_path=file_path,
                    start_line=mnode.start_point[0] + 1,
                    end_line=mnode.end_point[0] + 1,
                    signature=sig,
                    parent_symbol_id=parent_id,
                    parent_qualified_name=parent_qual,
                    parameters=params,
                    return_type=ret_type,
                    decorators=_extract_annotations(mnode, source_bytes),
                    docstring=_extract_leading_javadoc(mnode, source_bytes),
                )
                symbols.append(sym)
                scopes.append(_JavaScope(start_byte=sb, end_byte=eb, symbol=sym))

        # Fields
        seen_fields: set[tuple[str, str]] = set()
        for caps in field_defs:
            fnode = caps["field.decl"][0]
            cls_scope = enclosing_type_scope(fnode.start_byte, fnode.end_byte)
            if cls_scope is None:
                continue
            fname = node_text(caps["field.name"][0], source_bytes).strip()
            key = (cls_scope.symbol.qualified_name, fname)
            if key in seen_fields:
                continue
            seen_fields.add(key)
            ftype = " ".join(node_text(caps["field.type"][0], source_bytes).split())
            qual = f"{cls_scope.symbol.qualified_name}.{fname}"
            sig = f"{ftype} {fname}"
            symbols.append(
                Symbol(
                    id=make_symbol_id(Language.JAVA, file_path, SymbolType.FIELD, qual, sig),
                    name=fname,
                    qualified_name=qual,
                    symbol_type=SymbolType.FIELD,
                    language=Language.JAVA,
                    file_path=file_path,
                    start_line=fnode.start_point[0] + 1,
                    end_line=fnode.end_point[0] + 1,
                    signature=sig,
                    parent_symbol_id=cls_scope.symbol.id,
                    parent_qualified_name=cls_scope.symbol.qualified_name,
                    return_type=ftype,
                    decorators=_extract_annotations(fnode, source_bytes),
                )
            )

        # Imports
        seen_imp: set[tuple[int, int]] = set()
        imports: list[ImportRecord] = []
        for imp_node in sorted(import_nodes, key=lambda n: n.start_byte):
            span = (imp_node.start_byte, imp_node.end_byte)
            if span in seen_imp:
                continue
            seen_imp.add(span)
            parsed_imp = _parse_java_import(imp_node, file_path, source_bytes)
            if parsed_imp is not None:
                imports.append(parsed_imp)

        # Syntactic calls (skipping Mockito/stubbing wrappers such as when(...) and verify(...))
        _stub_wrappers = {
            "when",
            "verify",
            "verifyNoInteractions",
            "verifyNoMoreInteractions",
            "given",
            "doReturn",
            "doThrow",
            "doNothing",
            "doAnswer",
            "mock",
            "spy",
        }
        seen_calls: set[tuple[str, str, int]] = set()
        for caps in call_matches:
            cnode = caps["call.expr"][0]
            caller = enclosing_scope(cnode.start_byte, cnode.end_byte)
            if caller is None:
                continue
            mname = node_text(caps["call.name"][0], source_bytes).strip()
            obj_node = caps.get("call.object", [None])[0]
            obj_name = node_text(obj_node, source_bytes).strip() if obj_node else ""
            if mname in _stub_wrappers:
                continue
            if obj_name.startswith(("verify(", "when(", "given(", "mock(", "spy(")):
                continue
            # Also skip calls nested directly inside when(...), verify(...), given(...) arguments
            inside_stub = False
            parent_node = cnode.parent
            while parent_node is not None:
                if parent_node.type == "method_invocation":
                    pname_node = parent_node.child_by_field_name("name")
                    if pname_node is not None:
                        pname = node_text(pname_node, source_bytes).strip()
                        if pname in _stub_wrappers:
                            inside_stub = True
                            break
                parent_node = parent_node.parent
            if inside_stub:
                continue
            target = f"{obj_name}.{mname}" if obj_name else mname
            line_num = cnode.start_point[0] + 1
            dedup = (caller.symbol.id, target, line_num)
            if dedup in seen_calls:
                continue
            seen_calls.add(dedup)
            relationships.append(
                RawRelationship(
                    source_symbol_id=caller.symbol.id,
                    source_qualified_name=caller.symbol.qualified_name,
                    source_file_path=file_path,
                    target_name=target,
                    relationship_type=RelationshipType.CALLS,
                    confidence=0.6 if obj_name else 0.5,
                    resolution_status=ResolutionStatus.UNRESOLVED,
                    line_number=line_num,
                )
            )

        parse_errors: list[ParseError] = []
        seen_err: set[tuple[int, int]] = set()
        for err in error_nodes:
            span = (err.start_byte, err.end_byte)
            if span in seen_err:
                continue
            seen_err.add(span)
            parse_errors.append(
                ParseError(
                    line_number=err.start_point[0] + 1,
                    column=err.start_point[1],
                    message=f"Syntax error near: {node_text(err, source_bytes)[:40]!r}",
                )
            )

        has_errors = tree.root_node.has_error or bool(parse_errors)
        if has_errors:
            logger.warning(
                "Partial parse with %d syntax error(s) in %s", len(parse_errors), file_path
            )

        return ParseResult(
            file_path=file_path,
            language=Language.JAVA,
            symbols=symbols,
            imports=imports,
            relationships=relationships,
            has_syntax_errors=has_errors,
            parse_errors=parse_errors,
        )
