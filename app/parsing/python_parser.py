"""Python Tree-sitter parser driven by ``queries/python.scm``."""

from __future__ import annotations

import ast
from dataclasses import dataclass

import tree_sitter
import tree_sitter_python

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

logger = get_logger("parsing.python")


@dataclass(slots=True)
class _ScopeEntry:
    start_byte: int
    end_byte: int
    symbol: Symbol


def _extract_docstring(body_node: tree_sitter.Node | None, source_bytes: bytes) -> str | None:
    """Extract leading Python docstring literal from a class/function/module block."""
    if body_node is None:
        return None
    for child in body_node.named_children:
        if child.type == "comment":
            continue
        if child.type == "expression_statement":
            first = child.named_children[0] if child.named_children else None
            if first is not None and first.type == "string":
                raw = node_text(first, source_bytes)
                try:
                    val = ast.literal_eval(raw)
                    if isinstance(val, str):
                        return val.strip()
                except (SyntaxError, ValueError):
                    return raw.strip("\"' \n\t")
        break
    return None


def _extract_parameters(params_node: tree_sitter.Node | None, source_bytes: bytes) -> list[str]:
    """Return clean parameter declarations from a Tree-sitter parameters node."""
    if params_node is None:
        return []
    params: list[str] = []
    for child in params_node.named_children:
        if child.type == "comment":
            continue
        text = " ".join(node_text(child, source_bytes).split())
        if text:
            params.append(text)
    return params


def _extract_base_names(bases_node: tree_sitter.Node | None, source_bytes: bytes) -> list[str]:
    """Extract superclass names from a class's argument_list node."""
    if bases_node is None:
        return []
    bases: list[str] = []
    for child in bases_node.named_children:
        if child.type in {"keyword_argument", "comment"}:
            continue
        text = node_text(child, source_bytes).strip()
        if text:
            bases.append(text)
    return bases


def _parse_import_node(
    stmt_node: tree_sitter.Node,
    file_path: str,
    source_bytes: bytes,
) -> list[ImportRecord]:
    """Parse ``import_statement`` or ``import_from_statement`` into ImportRecord(s)."""
    line_num = stmt_node.start_point[0] + 1
    records: list[ImportRecord] = []

    if stmt_node.type == "import_statement":
        for child in stmt_node.named_children:
            if child.type == "dotted_name":
                mod = node_text(child, source_bytes).strip()
                records.append(
                    ImportRecord(
                        file_path=file_path,
                        language=Language.PYTHON,
                        module_name=mod,
                        line_number=line_num,
                    )
                )
            elif child.type == "aliased_import":
                name_node = child.child_by_field_name("name")
                alias_node = child.child_by_field_name("alias")
                if name_node is not None:
                    records.append(
                        ImportRecord(
                            file_path=file_path,
                            language=Language.PYTHON,
                            module_name=node_text(name_node, source_bytes).strip(),
                            alias=node_text(alias_node, source_bytes).strip()
                            if alias_node is not None
                            else None,
                            line_number=line_num,
                        )
                    )
        return records

    # import_from_statement
    module_node = stmt_node.child_by_field_name("module_name")
    raw_module = node_text(module_node, source_bytes).strip() if module_node is not None else ""
    is_relative = raw_module.startswith(".")
    module_name = raw_module.lstrip(".") or "."

    imported_names: list[str] = []
    first_alias: str | None = None
    saw_wildcard = False

    for child in stmt_node.named_children:
        if child == module_node:
            continue
        if child.type == "wildcard_import":
            saw_wildcard = True
            imported_names.append("*")
        elif child.type == "dotted_name":
            imported_names.append(node_text(child, source_bytes).strip())
        elif child.type == "aliased_import":
            name_node = child.child_by_field_name("name")
            alias_node = child.child_by_field_name("alias")
            if name_node is not None:
                imported_names.append(node_text(name_node, source_bytes).strip())
            if alias_node is not None and first_alias is None:
                first_alias = node_text(alias_node, source_bytes).strip()

    if imported_names or saw_wildcard or raw_module:
        records.append(
            ImportRecord(
                file_path=file_path,
                language=Language.PYTHON,
                module_name=module_name if raw_module else ".",
                imported_names=imported_names,
                alias=first_alias if len(imported_names) == 1 else None,
                is_relative=is_relative,
                line_number=line_num,
            )
        )
    return records


class PythonParser:
    """Deterministic Python parser using tree-sitter-python and ``queries/python.scm``."""

    language = Language.PYTHON

    def __init__(self) -> None:
        self._ts_language = tree_sitter.Language(tree_sitter_python.language())
        self._parser = tree_sitter.Parser(self._ts_language)
        self._query = tree_sitter.Query(self._ts_language, load_scm_query("python.scm"))

    def parse(self, file_path: str, source_bytes: bytes) -> ParseResult:
        """Parse Python source bytes into symbols, imports, calls, and parse errors."""
        tree = self._parser.parse(source_bytes)
        cursor = tree_sitter.QueryCursor(self._query)
        matches = cursor.matches(tree.root_node)

        module_qual = module_name_from_path(file_path)
        lines_count = max(1, len(source_bytes.decode("utf-8", errors="replace").splitlines()))
        module_sig = f"module {module_qual}"
        module_symbol = Symbol(
            id=make_symbol_id(
                Language.PYTHON, file_path, SymbolType.MODULE, module_qual, module_sig
            ),
            name=module_qual.split(".")[-1],
            qualified_name=module_qual,
            symbol_type=SymbolType.MODULE,
            language=Language.PYTHON,
            file_path=file_path,
            start_line=1,
            end_line=lines_count,
            signature=module_sig,
            docstring=_extract_docstring(tree.root_node, source_bytes),
        )

        # Collect decorator spans keyed by decorated target node (start_byte, end_byte)
        decorators_by_target: dict[tuple[int, int], tuple[int, list[str]]] = {}
        class_nodes: dict[tuple[int, int], dict[str, list[tree_sitter.Node]]] = {}
        func_nodes: dict[tuple[int, int], dict[str, list[tree_sitter.Node]]] = {}
        import_nodes: list[tree_sitter.Node] = []
        class_field_matches: list[dict[str, list[tree_sitter.Node]]] = []
        self_field_matches: list[dict[str, list[tree_sitter.Node]]] = []
        call_matches: list[dict[str, list[tree_sitter.Node]]] = []
        error_nodes: list[tree_sitter.Node] = []

        for _pattern_idx, captures in matches:
            if "decorator.def" in captures and "decorator.target" in captures:
                target = captures["decorator.target"][0]
                key = (target.start_byte, target.end_byte)
                dec_items = [
                    node_text(d, source_bytes).strip() for d in captures.get("decorator.item", [])
                ]
                dec_start = captures["decorator.def"][0].start_point[0] + 1
                existing = decorators_by_target.get(key)
                if existing is None:
                    decorators_by_target[key] = (dec_start, dec_items)
                else:
                    decorators_by_target[key] = (
                        min(existing[0], dec_start),
                        existing[1] + dec_items,
                    )
            elif "class.def" in captures:
                cnode = captures["class.def"][0]
                class_nodes[(cnode.start_byte, cnode.end_byte)] = captures
            elif "func.def" in captures:
                fnode = captures["func.def"][0]
                func_nodes[(fnode.start_byte, fnode.end_byte)] = captures
            elif "import.stmt" in captures:
                import_nodes.extend(captures["import.stmt"])
            elif "import_from.stmt" in captures:
                import_nodes.extend(captures["import_from.stmt"])
            elif "class_field.name" in captures:
                class_field_matches.append(captures)
            elif "self_field.name" in captures:
                self_field_matches.append(captures)
            elif "call.expr" in captures:
                call_matches.append(captures)
            elif "parse.error" in captures:
                error_nodes.extend(captures["parse.error"])

        # Order classes and functions by source position so parents precede children
        definitions: list[tuple[int, int, str, dict[str, list[tree_sitter.Node]]]] = []
        for (sb, eb), caps in class_nodes.items():
            definitions.append((sb, -eb, "class", caps))
        for (sb, eb), caps in func_nodes.items():
            definitions.append((sb, -eb, "func", caps))
        definitions.sort()

        symbols: list[Symbol] = [module_symbol]
        scopes: list[_ScopeEntry] = []
        relationships: list[RawRelationship] = []

        def enclosing_scope(start_byte: int, end_byte: int) -> _ScopeEntry | None:
            best: _ScopeEntry | None = None
            for scope in scopes:
                fits = scope.start_byte <= start_byte and end_byte <= scope.end_byte
                if fits and (
                    best is None
                    or (scope.end_byte - scope.start_byte) < (best.end_byte - best.start_byte)
                ):
                    best = scope
            return best

        def enclosing_class_scope(start_byte: int, end_byte: int) -> _ScopeEntry | None:
            best: _ScopeEntry | None = None
            for scope in scopes:
                fits = (
                    scope.symbol.symbol_type == SymbolType.CLASS
                    and scope.start_byte <= start_byte
                    and end_byte <= scope.end_byte
                )
                if fits and (
                    best is None
                    or (scope.end_byte - scope.start_byte) < (best.end_byte - best.start_byte)
                ):
                    best = scope
            return best

        for sb, neg_eb, kind, caps in definitions:
            eb = -neg_eb
            parent = enclosing_scope(sb, eb)
            parent_qual = parent.symbol.qualified_name if parent else module_qual
            parent_id = parent.symbol.id if parent else module_symbol.id

            if kind == "class":
                cnode = caps["class.def"][0]
                name = node_text(caps["class.name"][0], source_bytes).strip()
                bases_node = caps.get("class.bases", [None])[0]
                body_node = caps.get("class.body", [None])[0]
                bases = _extract_base_names(bases_node, source_bytes)
                qual = f"{parent_qual}.{name}"
                sig = f"class {name}({', '.join(bases)})" if bases else f"class {name}"
                dec_info = decorators_by_target.get((sb, eb))
                start_line = dec_info[0] if dec_info else cnode.start_point[0] + 1
                end_line = cnode.end_point[0] + 1
                sym = Symbol(
                    id=make_symbol_id(Language.PYTHON, file_path, SymbolType.CLASS, qual, sig),
                    name=name,
                    qualified_name=qual,
                    symbol_type=SymbolType.CLASS,
                    language=Language.PYTHON,
                    file_path=file_path,
                    start_line=start_line,
                    end_line=end_line,
                    signature=sig,
                    parent_symbol_id=parent_id,
                    parent_qualified_name=parent_qual,
                    decorators=dec_info[1] if dec_info else [],
                    docstring=_extract_docstring(body_node, source_bytes),
                )
                symbols.append(sym)
                scopes.append(_ScopeEntry(start_byte=sb, end_byte=eb, symbol=sym))

                for base in bases:
                    relationships.append(
                        RawRelationship(
                            source_symbol_id=sym.id,
                            source_qualified_name=sym.qualified_name,
                            source_file_path=file_path,
                            target_name=base,
                            relationship_type=RelationshipType.INHERITS,
                            confidence=0.85,
                            resolution_status=ResolutionStatus.UNRESOLVED,
                            line_number=cnode.start_point[0] + 1,
                        )
                    )
            else:
                fnode = caps["func.def"][0]
                name = node_text(caps["func.name"][0], source_bytes).strip()
                params_node = caps.get("func.params", [None])[0]
                ret_node = caps.get("func.return_type", [None])[0]
                body_node = caps.get("func.body", [None])[0]
                params = _extract_parameters(params_node, source_bytes)
                ret_type = node_text(ret_node, source_bytes).strip() if ret_node else None

                is_async = any(child.type == "async" for child in fnode.children)
                prefix = "async def" if is_async else "def"
                sig = f"{prefix} {name}({', '.join(params)})"
                if ret_type:
                    sig = f"{sig} -> {ret_type}"

                is_method = parent is not None and parent.symbol.symbol_type == SymbolType.CLASS
                sym_type = SymbolType.METHOD if is_method else SymbolType.FUNCTION
                qual = f"{parent_qual}.{name}"
                dec_info = decorators_by_target.get((sb, eb))
                start_line = dec_info[0] if dec_info else fnode.start_point[0] + 1
                end_line = fnode.end_point[0] + 1
                sym = Symbol(
                    id=make_symbol_id(Language.PYTHON, file_path, sym_type, qual, sig),
                    name=name,
                    qualified_name=qual,
                    symbol_type=sym_type,
                    language=Language.PYTHON,
                    file_path=file_path,
                    start_line=start_line,
                    end_line=end_line,
                    signature=sig,
                    parent_symbol_id=parent_id,
                    parent_qualified_name=parent_qual,
                    parameters=params,
                    return_type=ret_type,
                    decorators=dec_info[1] if dec_info else [],
                    docstring=_extract_docstring(body_node, source_bytes),
                )
                symbols.append(sym)
                scopes.append(_ScopeEntry(start_byte=sb, end_byte=eb, symbol=sym))

        # Extract class & instance fields (deduplicated per class + field name)
        seen_fields: set[tuple[str, str]] = set()
        for caps in class_field_matches:
            fname_node = caps["class_field.name"][0]
            assign_node = caps["class_field.assign"][0]
            cls_scope = enclosing_class_scope(assign_node.start_byte, assign_node.end_byte)
            if cls_scope is None:
                continue
            field_name = node_text(fname_node, source_bytes).strip()
            key = (cls_scope.symbol.qualified_name, field_name)
            if key in seen_fields:
                continue
            seen_fields.add(key)
            type_node = caps.get("class_field.type", [None])[0]
            field_type = node_text(type_node, source_bytes).strip() if type_node else None
            qual = f"{cls_scope.symbol.qualified_name}.{field_name}"
            sig = f"{field_name}: {field_type}" if field_type else field_name
            symbols.append(
                Symbol(
                    id=make_symbol_id(Language.PYTHON, file_path, SymbolType.FIELD, qual, sig),
                    name=field_name,
                    qualified_name=qual,
                    symbol_type=SymbolType.FIELD,
                    language=Language.PYTHON,
                    file_path=file_path,
                    start_line=assign_node.start_point[0] + 1,
                    end_line=assign_node.end_point[0] + 1,
                    signature=sig,
                    parent_symbol_id=cls_scope.symbol.id,
                    parent_qualified_name=cls_scope.symbol.qualified_name,
                    return_type=field_type,
                )
            )

        for caps in self_field_matches:
            obj_name = node_text(caps["self_field.obj"][0], source_bytes).strip()
            if obj_name != "self":
                continue
            assign_node = caps["self_field.assign"][0]
            cls_scope = enclosing_class_scope(assign_node.start_byte, assign_node.end_byte)
            if cls_scope is None:
                continue
            field_name = node_text(caps["self_field.name"][0], source_bytes).strip()
            key = (cls_scope.symbol.qualified_name, field_name)
            if key in seen_fields:
                continue
            seen_fields.add(key)
            type_node = caps.get("self_field.type", [None])[0]
            field_type = node_text(type_node, source_bytes).strip() if type_node else None
            qual = f"{cls_scope.symbol.qualified_name}.{field_name}"
            sig = f"self.{field_name}: {field_type}" if field_type else f"self.{field_name}"
            symbols.append(
                Symbol(
                    id=make_symbol_id(Language.PYTHON, file_path, SymbolType.FIELD, qual, sig),
                    name=field_name,
                    qualified_name=qual,
                    symbol_type=SymbolType.FIELD,
                    language=Language.PYTHON,
                    file_path=file_path,
                    start_line=assign_node.start_point[0] + 1,
                    end_line=assign_node.end_point[0] + 1,
                    signature=sig,
                    parent_symbol_id=cls_scope.symbol.id,
                    parent_qualified_name=cls_scope.symbol.qualified_name,
                    return_type=field_type,
                )
            )

        # Imports (deduplicate by byte span)
        seen_import_spans: set[tuple[int, int]] = set()
        imports: list[ImportRecord] = []
        for imp_node in sorted(import_nodes, key=lambda n: n.start_byte):
            span = (imp_node.start_byte, imp_node.end_byte)
            if span in seen_import_spans:
                continue
            seen_import_spans.add(span)
            imports.extend(_parse_import_node(imp_node, file_path, source_bytes))

        # Syntactic calls (confidence < 1.0, always marked unresolved until Step 9 resolution)
        seen_calls: set[tuple[str, str, int]] = set()
        for caps in call_matches:
            call_node = caps["call.expr"][0]
            target_node = caps["call.target"][0]
            target_text = " ".join(node_text(target_node, source_bytes).split())
            if not target_text:
                continue
            caller = enclosing_scope(call_node.start_byte, call_node.end_byte)
            caller_sym = caller.symbol if caller else module_symbol
            line_num = call_node.start_point[0] + 1
            dedup_key = (caller_sym.id, target_text, line_num)
            if dedup_key in seen_calls:
                continue
            seen_calls.add(dedup_key)
            confidence = 0.6 if "." in target_text else 0.5
            relationships.append(
                RawRelationship(
                    source_symbol_id=caller_sym.id,
                    source_qualified_name=caller_sym.qualified_name,
                    source_file_path=file_path,
                    target_name=target_text,
                    relationship_type=RelationshipType.CALLS,
                    confidence=confidence,
                    resolution_status=ResolutionStatus.UNRESOLVED,
                    line_number=line_num,
                )
            )

        # Syntax errors (deduplicated by byte span)
        parse_errors: list[ParseError] = []
        seen_err_spans: set[tuple[int, int]] = set()
        for err_node in error_nodes:
            span = (err_node.start_byte, err_node.end_byte)
            if span in seen_err_spans:
                continue
            seen_err_spans.add(span)
            parse_errors.append(
                ParseError(
                    line_number=err_node.start_point[0] + 1,
                    column=err_node.start_point[1],
                    message=f"Syntax error near: {node_text(err_node, source_bytes)[:40]!r}",
                )
            )

        has_syntax_errors = tree.root_node.has_error or bool(parse_errors)
        if has_syntax_errors:
            logger.warning(
                "Partial parse with %d syntax error(s) in %s", len(parse_errors), file_path
            )

        return ParseResult(
            file_path=file_path,
            language=Language.PYTHON,
            symbols=symbols,
            imports=imports,
            relationships=relationships,
            has_syntax_errors=has_syntax_errors,
            parse_errors=parse_errors,
        )
