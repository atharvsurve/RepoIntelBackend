"""Language parser registry and dispatch."""

from __future__ import annotations

from app.models.parsing import ParseResult
from app.models.repository import Language
from app.parsing.base import LanguageParser
from app.parsing.java_parser import JavaParser
from app.parsing.python_parser import PythonParser


class ParserRegistry:
    """Maintains Tree-sitter parsers keyed by Language."""

    def __init__(self) -> None:
        self._parsers: dict[Language, LanguageParser] = {
            Language.PYTHON: PythonParser(),
            Language.JAVA: JavaParser(),
        }

    def register(self, parser: LanguageParser) -> None:
        """Register or replace a language parser."""
        self._parsers[parser.language] = parser

    def supports(self, language: Language) -> bool:
        """Return True if a Tree-sitter parser is registered for ``language``."""
        return language in self._parsers

    def parse(self, file_path: str, language: Language, content: bytes | str) -> ParseResult:
        """Parse ``content`` for ``file_path``; returns an empty ParseResult if unsupported."""
        parser = self._parsers.get(language)
        if parser is None:
            return ParseResult(file_path=file_path, language=language)
        raw_bytes = content.encode("utf-8") if isinstance(content, str) else content
        return parser.parse(file_path, raw_bytes)


_DEFAULT_REGISTRY = ParserRegistry()


def parse_file(file_path: str, language: Language, content: bytes | str) -> ParseResult:
    """Parse source code using the default ParserRegistry."""
    return _DEFAULT_REGISTRY.parse(file_path, language, content)
