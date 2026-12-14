"""AST-aware structural chunker for code, documentation, and configuration files."""

from __future__ import annotations

import hashlib
import re

from app.models.chunking import CodeChunk
from app.models.parsing import ParseResult, Symbol, SymbolType
from app.models.repository import Language

_TRIVIAL_ACCESSOR_NAME = re.compile(
    r"^(?:get|set|is|has)(?:_[a-z0-9_]+|[A-Z][A-Za-z0-9]*)$"
)
_TRIVIAL_BODY_PATTERN = re.compile(
    r"^(?:return\s+(?:self\.|this\.)?[A-Za-z_][A-Za-z0-9_]*;?|"
    r"(?:self|this)\.[A-Za-z_][A-Za-z0-9_]*\s*=\s*[A-Za-z_][A-Za-z0-9_]*;?)$"
)
_MD_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")


def approx_tokens(text: str) -> int:
    """Fast deterministic token estimator (~4 chars per token) for chunk sizing."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def _hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _make_chunk(
    *,
    file_path: str,
    language: Language,
    symbol_id: str | None,
    parent_symbol_id: str | None,
    parent_qualified_name: str | None,
    symbol_type: str,
    qualified_name: str,
    start_line: int,
    end_line: int,
    header_text: str,
    content: str,
) -> CodeChunk:
    payload = f"{header_text}\n{content}" if header_text else content
    content_hash = _hash_text(payload)
    id_seed = f"{file_path}|{symbol_id or qualified_name}|{start_line}|{end_line}|{content_hash}"
    chunk_id = hashlib.sha256(id_seed.encode("utf-8")).hexdigest()[:24]
    return CodeChunk(
        id=chunk_id,
        file_path=file_path,
        symbol_id=symbol_id,
        parent_symbol_id=parent_symbol_id,
        parent_qualified_name=parent_qualified_name,
        language=language,
        symbol_type=symbol_type,
        qualified_name=qualified_name,
        start_line=start_line,
        end_line=end_line,
        header_text=header_text,
        content=content,
        content_hash=content_hash,
        token_count=approx_tokens(payload),
    )


def _format_header(
    file_path: str,
    qualified_name: str,
    signature: str | None = None,
    docstring: str | None = None,
    extra: str | None = None,
) -> str:
    parts = [f"# file: {file_path}", f"# symbol: {qualified_name}"]
    if signature:
        parts.append(f"# signature: {signature}")
    if docstring:
        first_line = docstring.splitlines()[0].strip()
        if first_line:
            parts.append(f"# doc: {first_line}")
    if extra:
        parts.append(f"# {extra}")
    return "\n".join(parts)


def _is_trivial_accessor(sym: Symbol, lines: list[str]) -> bool:
    """Detect simple 1-3 line getter/setter methods to avoid noisy standalone chunks."""
    if sym.symbol_type != SymbolType.METHOD:
        return False
    if not _TRIVIAL_ACCESSOR_NAME.match(sym.name):
        return False
    body_lines = [
        ln.strip()
        for ln in lines[sym.start_line - 1 : sym.end_line]
        if ln.strip() and not ln.strip().startswith(("@", "//", "#"))
    ]
    # Remove signature line and closing brace if present
    inner = [
        ln for ln in body_lines[1:] if ln not in {"{", "}"}
    ]
    if len(inner) != 1:
        return False
    return bool(_TRIVIAL_BODY_PATTERN.match(inner[0]))


def _split_lines_structurally(
    lines_slice: list[str],
    base_start_line: int,
    max_tokens: int,
) -> list[tuple[int, int, str]]:
    """Split an oversized block at blank lines or line boundaries without mid-line cuts."""
    if not lines_slice:
        return []
    blocks: list[tuple[int, int, str]] = []
    cur_lines: list[str] = []
    cur_start = base_start_line
    cur_tokens = 0

    for offset, line in enumerate(lines_slice):
        line_num = base_start_line + offset
        line_tokens = approx_tokens(line + "\n")
        is_blank = not line.strip()

        if cur_lines and cur_tokens + line_tokens > max_tokens and (
            is_blank or cur_tokens >= int(max_tokens * 0.75)
        ):
            blocks.append((cur_start, line_num - 1, "\n".join(cur_lines)))
            cur_lines = []
            cur_start = line_num
            cur_tokens = 0

        cur_lines.append(line)
        cur_tokens += line_tokens

    if cur_lines:
        blocks.append((cur_start, base_start_line + len(lines_slice) - 1, "\n".join(cur_lines)))
    return blocks


class StructuralChunker:
    """Builds AST-aware chunks for parsed source files and structured text files."""

    def __init__(self, max_chunk_tokens: int = 500) -> None:
        self.max_chunk_tokens = max_chunk_tokens

    def chunk(
        self, file_path: str, language: Language, source_text: str, parsed: ParseResult
    ) -> list[CodeChunk]:
        """Produce structural chunks for ``file_path``."""
        if not source_text.strip():
            return []

        if language == Language.MARKDOWN:
            return self._chunk_markdown(file_path, language, source_text)
        if language == Language.SQL:
            return self._chunk_sql(file_path, language, source_text)
        if language == Language.YAML:
            return self._chunk_yaml(file_path, language, source_text)
        if language in {Language.JSON, Language.XML, Language.OTHER}:
            return self._chunk_block_text(file_path, language, source_text)

        if not parsed.symbols:
            return self._chunk_block_text(file_path, language, source_text)

        return self._chunk_parsed_code(file_path, language, source_text, parsed)

    def _chunk_parsed_code(
        self,
        file_path: str,
        language: Language,
        source_text: str,
        parsed: ParseResult,
    ) -> list[CodeChunk]:
        lines = source_text.splitlines()
        chunks: list[CodeChunk] = []

        # Index children by parent_symbol_id for skeleton construction
        children_by_parent: dict[str, list[Symbol]] = {}
        for sym in parsed.symbols:
            if sym.parent_symbol_id:
                children_by_parent.setdefault(sym.parent_symbol_id, []).append(sym)

        covered_lines: set[int] = set()

        for sym in parsed.symbols:
            if sym.symbol_type == SymbolType.MODULE:
                continue

            if sym.symbol_type in {SymbolType.CLASS, SymbolType.INTERFACE}:
                covered_lines.update(range(sym.start_line, sym.end_line + 1))
                skeleton_lines = [sym.signature]
                if sym.docstring:
                    skeleton_lines.append(f'    """{sym.docstring}"""')
                for child in children_by_parent.get(sym.id, []):
                    if child.symbol_type == SymbolType.FIELD:
                        skeleton_lines.append(f"    {child.signature}")
                for child in children_by_parent.get(sym.id, []):
                    if child.symbol_type in {
                        SymbolType.METHOD,
                        SymbolType.CONSTRUCTOR,
                    }:
                        skeleton_lines.append(f"    {child.signature}")

                header = _format_header(
                    file_path,
                    sym.qualified_name,
                    signature=sym.signature,
                    docstring=sym.docstring,
                    extra="kind: class_skeleton",
                )
                chunks.append(
                    _make_chunk(
                        file_path=file_path,
                        language=language,
                        symbol_id=sym.id,
                        parent_symbol_id=sym.parent_symbol_id,
                        parent_qualified_name=sym.parent_qualified_name,
                        symbol_type=sym.symbol_type.value,
                        qualified_name=sym.qualified_name,
                        start_line=sym.start_line,
                        end_line=sym.end_line,
                        header_text=header,
                        content="\n".join(skeleton_lines),
                    )
                )
                continue

            if sym.symbol_type in {
                SymbolType.FUNCTION,
                SymbolType.METHOD,
                SymbolType.CONSTRUCTOR,
            }:
                covered_lines.update(range(sym.start_line, sym.end_line + 1))
                if _is_trivial_accessor(sym, lines):
                    continue

                body_slice = lines[sym.start_line - 1 : sym.end_line]
                body_text = "\n".join(body_slice)
                header = _format_header(
                    file_path,
                    sym.qualified_name,
                    signature=sym.signature,
                    docstring=sym.docstring,
                )

                if approx_tokens(f"{header}\n{body_text}") <= self.max_chunk_tokens:
                    chunks.append(
                        _make_chunk(
                            file_path=file_path,
                            language=language,
                            symbol_id=sym.id,
                            parent_symbol_id=sym.parent_symbol_id,
                            parent_qualified_name=sym.parent_qualified_name,
                            symbol_type=sym.symbol_type.value,
                            qualified_name=sym.qualified_name,
                            start_line=sym.start_line,
                            end_line=sym.end_line,
                            header_text=header,
                            content=body_text,
                        )
                    )
                else:
                    parts = _split_lines_structurally(
                        body_slice, sym.start_line, self.max_chunk_tokens
                    )
                    total = len(parts)
                    for idx, (s_ln, e_ln, part_text) in enumerate(parts, start=1):
                        part_header = _format_header(
                            file_path,
                            sym.qualified_name,
                            signature=sym.signature,
                            docstring=sym.docstring,
                            extra=f"part {idx}/{total}",
                        )
                        chunks.append(
                            _make_chunk(
                                file_path=file_path,
                                language=language,
                                symbol_id=sym.id,
                                parent_symbol_id=sym.parent_symbol_id,
                                parent_qualified_name=sym.parent_qualified_name,
                                symbol_type=sym.symbol_type.value,
                                qualified_name=sym.qualified_name,
                                start_line=s_ln,
                                end_line=e_ln,
                                header_text=part_header,
                                content=part_text,
                            )
                        )

        # Python module-level statements outside classes/functions
        mod_sym = next((s for s in parsed.symbols if s.symbol_type == SymbolType.MODULE), None)
        module_lines: list[tuple[int, str]] = []
        if language == Language.PYTHON:
            for idx, line in enumerate(lines, start=1):
                if idx in covered_lines:
                    continue
                stripped = line.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                if stripped.startswith(("import ", "from ")):
                    continue
                module_lines.append((idx, line))

        if module_lines:
            mod_start = module_lines[0][0]
            mod_end = module_lines[-1][0]
            mod_content = "\n".join(ln for _, ln in module_lines)
            mod_qual = mod_sym.qualified_name if mod_sym else file_path
            mod_header = _format_header(
                file_path,
                mod_qual,
                signature=mod_sym.signature if mod_sym else None,
                docstring=mod_sym.docstring if mod_sym else None,
                extra="kind: module_top_level",
            )
            chunks.append(
                _make_chunk(
                    file_path=file_path,
                    language=language,
                    symbol_id=mod_sym.id if mod_sym else None,
                    parent_symbol_id=None,
                    parent_qualified_name=None,
                    symbol_type=SymbolType.MODULE.value,
                    qualified_name=mod_qual,
                    start_line=mod_start,
                    end_line=mod_end,
                    header_text=mod_header,
                    content=mod_content,
                )
            )

        return chunks

    def _chunk_markdown(
        self, file_path: str, language: Language, source_text: str
    ) -> list[CodeChunk]:
        lines = source_text.splitlines()
        sections: list[tuple[str, int, int, list[str]]] = []
        heading_stack: list[tuple[int, str]] = []
        cur_title = file_path
        cur_start = 1
        cur_lines: list[str] = []

        for idx, line in enumerate(lines, start=1):
            match = _MD_HEADING.match(line)
            if match:
                if cur_lines and any(ln.strip() for ln in cur_lines):
                    sections.append((cur_title, cur_start, idx - 1, cur_lines))
                level = len(match.group(1))
                title = match.group(2).strip()
                while heading_stack and heading_stack[-1][0] >= level:
                    heading_stack.pop()
                heading_stack.append((level, title))
                cur_title = " > ".join(t for _, t in heading_stack)
                cur_start = idx
                cur_lines = [line]
            else:
                cur_lines.append(line)

        if cur_lines and any(ln.strip() for ln in cur_lines):
            sections.append((cur_title, cur_start, len(lines), cur_lines))

        chunks: list[CodeChunk] = []
        for title, s_ln, _e_ln, sec_lines in sections:
            for ps, pe, part_text in _split_lines_structurally(
                sec_lines, s_ln, self.max_chunk_tokens
            ):
                qual = f"{file_path}#{title}"
                header = _format_header(file_path, qual, extra=f"section: {title}")
                chunks.append(
                    _make_chunk(
                        file_path=file_path,
                        language=language,
                        symbol_id=None,
                        parent_symbol_id=None,
                        parent_qualified_name=file_path,
                        symbol_type="docs_section",
                        qualified_name=qual,
                        start_line=ps,
                        end_line=pe,
                        header_text=header,
                        content=part_text,
                    )
                )
        return chunks

    def _chunk_sql(self, file_path: str, language: Language, source_text: str) -> list[CodeChunk]:
        lines = source_text.splitlines()
        chunks: list[CodeChunk] = []
        cur_lines: list[str] = []
        cur_start = 1
        stmt_idx = 0

        for idx, line in enumerate(lines, start=1):
            cur_lines.append(line)
            if line.strip().endswith(";"):
                stmt_idx += 1
                body = "\n".join(cur_lines).strip()
                if body:
                    qual = f"{file_path}#stmt_{stmt_idx}"
                    header = _format_header(file_path, qual, extra="kind: sql_statement")
                    chunks.append(
                        _make_chunk(
                            file_path=file_path,
                            language=language,
                            symbol_id=None,
                            parent_symbol_id=None,
                            parent_qualified_name=file_path,
                            symbol_type="sql_statement",
                            qualified_name=qual,
                            start_line=cur_start,
                            end_line=idx,
                            header_text=header,
                            content=body,
                        )
                    )
                cur_lines = []
                cur_start = idx + 1

        if cur_lines and any(ln.strip() for ln in cur_lines):
            stmt_idx += 1
            qual = f"{file_path}#stmt_{stmt_idx}"
            header = _format_header(file_path, qual, extra="kind: sql_statement")
            chunks.append(
                _make_chunk(
                    file_path=file_path,
                    language=language,
                    symbol_id=None,
                    parent_symbol_id=None,
                    parent_qualified_name=file_path,
                    symbol_type="sql_statement",
                    qualified_name=qual,
                    start_line=cur_start,
                    end_line=len(lines),
                    header_text=header,
                    content="\n".join(cur_lines).strip(),
                )
            )
        return chunks

    def _chunk_yaml(self, file_path: str, language: Language, source_text: str) -> list[CodeChunk]:
        lines = source_text.splitlines()
        blocks: list[tuple[str, int, int, list[str]]] = []
        cur_key = "root"
        cur_start = 1
        cur_lines: list[str] = []

        for idx, line in enumerate(lines, start=1):
            if (
                line
                and not line[0].isspace()
                and not line.lstrip().startswith(("#", "---"))
                and ":" in line
            ):
                if cur_lines and any(ln.strip() for ln in cur_lines):
                    blocks.append((cur_key, cur_start, idx - 1, cur_lines))
                cur_key = line.split(":", 1)[0].strip()
                cur_start = idx
                cur_lines = [line]
            else:
                cur_lines.append(line)

        if cur_lines and any(ln.strip() for ln in cur_lines):
            blocks.append((cur_key, cur_start, len(lines), cur_lines))

        chunks: list[CodeChunk] = []
        for key, s_ln, _e_ln, blk_lines in blocks:
            for ps, pe, part_text in _split_lines_structurally(
                blk_lines, s_ln, self.max_chunk_tokens
            ):
                qual = f"{file_path}#{key}"
                header = _format_header(file_path, qual, extra=f"config_section: {key}")
                chunks.append(
                    _make_chunk(
                        file_path=file_path,
                        language=language,
                        symbol_id=None,
                        parent_symbol_id=None,
                        parent_qualified_name=file_path,
                        symbol_type="config_section",
                        qualified_name=qual,
                        start_line=ps,
                        end_line=pe,
                        header_text=header,
                        content=part_text,
                    )
                )
        return chunks

    def _chunk_block_text(
        self, file_path: str, language: Language, source_text: str
    ) -> list[CodeChunk]:
        lines = source_text.splitlines()
        parts = _split_lines_structurally(lines, 1, self.max_chunk_tokens)
        chunks: list[CodeChunk] = []
        for idx, (ps, pe, part_text) in enumerate(parts, start=1):
            qual = file_path if len(parts) == 1 else f"{file_path}#part_{idx}"
            header = _format_header(file_path, qual)
            chunks.append(
                _make_chunk(
                    file_path=file_path,
                    language=language,
                    symbol_id=None,
                    parent_symbol_id=None,
                    parent_qualified_name=file_path,
                    symbol_type="file_block",
                    qualified_name=qual,
                    start_line=ps,
                    end_line=pe,
                    header_text=header,
                    content=part_text,
                )
            )
        return chunks


def chunk_file(
    file_path: str,
    language: Language,
    source_text: str,
    parsed: ParseResult,
    max_chunk_tokens: int = 500,
) -> list[CodeChunk]:
    """Convenience wrapper for StructuralChunker.chunk."""
    return StructuralChunker(max_chunk_tokens=max_chunk_tokens).chunk(
        file_path, language, source_text, parsed
    )
