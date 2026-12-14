"""Typed Pydantic input, output, and metadata models for read-only agent tools.

Every tool returns structured snippets anchored to ``file_path`` plus line ranges,
and errors are returned explicitly so agents can recover cleanly.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class ToolSnippet(BaseModel):
    """Single source-anchored snippet returned by any read-only repository tool."""

    file_path: str
    start_line: int = Field(default=1, ge=1)
    end_line: int = Field(default=1, ge=1)
    qualified_name: str | None = None
    symbol_type: str | None = None
    score: float = 0.0
    content: str = ""
    note: str = ""


class ToolResult(BaseModel):
    """Uniform structured result returned by ToolRunner for every tool invocation."""

    ok: bool
    tool: str
    items: list[ToolSnippet] = Field(default_factory=list)
    text: str = ""
    truncated: bool = False
    error: str | None = None
    token_count: int = Field(default=0, ge=0)


class SearchCodeInput(BaseModel):
    """Arguments for ``search_code``."""

    query: str = Field(min_length=1)
    k: int = Field(default=5, ge=1, le=20)


class GetSymbolInput(BaseModel):
    """Arguments for ``get_symbol``."""

    qualified_name: str = Field(min_length=1)


class SymbolGraphInput(BaseModel):
    """Arguments for ``find_callers``, ``find_callees``, and ``find_tests_for``."""

    symbol: str = Field(min_length=1)


class ReadLinesInput(BaseModel):
    """Arguments for ``read_lines``."""

    file: str = Field(min_length=1)
    start: int = Field(default=1, ge=1)
    end: int = Field(default=80, ge=1)


class BudgetedQueryInput(BaseModel):
    """Arguments for ``get_context``."""

    query: str = Field(min_length=1)
    budget: int = Field(default=2500, ge=200, le=12000)


class RepoMapInput(BaseModel):
    """Arguments for ``get_repo_map``."""

    budget: int = Field(default=800, ge=100, le=4000)
