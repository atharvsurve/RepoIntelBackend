"""Language-agnostic domain models for parsed symbols, imports, and relationships."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field

from app.models.repository import Language


class SymbolType(StrEnum):
    """Language-agnostic symbol kinds extracted by Tree-sitter parsers."""

    MODULE = "module"
    CLASS = "class"
    INTERFACE = "interface"
    METHOD = "method"
    FUNCTION = "function"
    CONSTRUCTOR = "constructor"
    FIELD = "field"


class RelationshipType(StrEnum):
    """Directed structural or syntactic relationships between symbols/files."""

    CALLS = "calls"
    INHERITS = "inherits"
    IMPLEMENTS = "implements"
    IMPORTS = "imports"
    CONTAINS = "contains"
    TESTS = "tests"


class ResolutionStatus(StrEnum):
    """Whether a relationship target was resolved to a concrete indexed symbol."""

    RESOLVED = "resolved"
    AMBIGUOUS = "ambiguous"
    UNRESOLVED = "unresolved"
    EXTERNAL = "external"


class Symbol(BaseModel):
    """Canonical representation of an extracted code symbol."""

    id: str = Field(description="Stable deterministic ID including signature.")
    name: str
    qualified_name: str
    symbol_type: SymbolType
    language: Language
    file_path: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    signature: str
    parent_symbol_id: str | None = None
    parent_qualified_name: str | None = None
    parameters: list[str] = Field(default_factory=list)
    return_type: str | None = None
    decorators: list[str] = Field(default_factory=list)
    docstring: str | None = None


class ImportRecord(BaseModel):
    """Normalized import statement extracted from a source file."""

    file_path: str
    language: Language
    module_name: str
    imported_names: list[str] = Field(default_factory=list)
    alias: str | None = None
    is_relative: bool = False
    line_number: int = Field(ge=1)


class RawRelationship(BaseModel):
    """Syntactic relationship extracted during parsing before cross-file resolution."""

    source_symbol_id: str | None = None
    source_qualified_name: str
    source_file_path: str
    target_name: str
    relationship_type: RelationshipType
    confidence: float = Field(ge=0.0, le=1.0)
    resolution_status: ResolutionStatus = ResolutionStatus.UNRESOLVED
    line_number: int = Field(ge=1)


class ParseError(BaseModel):
    """Syntax error span reported by Tree-sitter during tolerant parsing."""

    line_number: int = Field(ge=1)
    column: int = Field(ge=0)
    message: str


class ParseResult(BaseModel):
    """Output of parsing a single source file."""

    file_path: str
    language: Language
    symbols: list[Symbol] = Field(default_factory=list)
    imports: list[ImportRecord] = Field(default_factory=list)
    relationships: list[RawRelationship] = Field(default_factory=list)
    has_syntax_errors: bool = False
    parse_errors: list[ParseError] = Field(default_factory=list)
