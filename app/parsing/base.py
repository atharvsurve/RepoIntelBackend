"""Shared parsing helpers, query loader, and stable symbol ID generation."""

from __future__ import annotations

import hashlib
from pathlib import Path, PurePosixPath
from typing import Protocol

from app.models.parsing import ParseResult, SymbolType
from app.models.repository import Language

QUERIES_DIR = Path(__file__).resolve().parent / "queries"


class LanguageParser(Protocol):
    """Protocol implemented by language-specific Tree-sitter parsers."""

    language: Language

    def parse(self, file_path: str, source_bytes: bytes) -> ParseResult:
        """Parse source bytes from ``file_path`` into symbols, imports, and relationships."""
        ...


def load_scm_query(filename: str) -> str:
    """Read a ``.scm`` Tree-sitter query file from ``app/parsing/queries``."""
    query_path = QUERIES_DIR / filename
    return query_path.read_text(encoding="utf-8")


def make_symbol_id(
    language: Language,
    file_path: str,
    symbol_type: SymbolType,
    qualified_name: str,
    signature: str,
) -> str:
    """Compute a deterministic symbol ID that disambiguates overloads via signature."""
    payload = "|".join(
        [
            language.value,
            file_path,
            symbol_type.value,
            qualified_name,
            signature,
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def module_name_from_path(file_path: str) -> str:
    """Convert a POSIX relative path into a dotted module identifier."""
    posix = PurePosixPath(file_path)
    parts = list(posix.parts)
    if not parts:
        return "module"
    last = parts[-1]
    stem = PurePosixPath(last).stem
    if stem == "__init__" and len(parts) > 1:
        parts = parts[:-1]
    else:
        parts[-1] = stem
    return ".".join(parts)


def node_text(node: object, source_bytes: bytes) -> str:
    """Decode the exact source slice spanned by a Tree-sitter Node."""
    start = getattr(node, "start_byte", 0)
    end = getattr(node, "end_byte", 0)
    return source_bytes[start:end].decode("utf-8", errors="replace")
