"""Tree-sitter based source code parsing and symbol extraction."""

from app.parsing.dispatcher import ParserRegistry, parse_file

__all__ = ["ParserRegistry", "parse_file"]
