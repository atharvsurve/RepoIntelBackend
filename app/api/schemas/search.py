"""Request and response schemas for hybrid search and context assembly."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class SearchRequest(BaseModel):
    """Hybrid search request payload."""

    query: str = Field(min_length=1, max_length=4000)
    k: int = Field(default=10, ge=1, le=50)
    mode: Literal["rrf", "keyword", "semantic", "structural"] = "rrf"
    language: str | None = None
    file_prefix: str | None = None


class SearchHitResponse(BaseModel):
    """Single search hit returned by POST /repositories/{id}/search."""

    file_path: str
    start_line: int
    end_line: int
    qualified_name: str | None = None
    symbol_type: str | None = None
    score: float
    source: str
    signature: str = ""
    snippet: str = ""
    reasons: list[str] = Field(default_factory=list)


class SearchResponse(BaseModel):
    """Search result list."""

    query: str
    mode: str
    hits: list[SearchHitResponse]


class ContextRequest(BaseModel):
    """Context assembly request payload."""

    query: str = Field(min_length=1, max_length=4000)
    token_budget: int | None = Field(default=None, ge=200, le=12000)


class ContextPackageResponse(BaseModel):
    """Token-budgeted ContextPackage response."""

    query: str
    repository_map: str
    relevant_files: list[str]
    relevant_symbols: list[dict[str, Any]]
    dependency_information: list[dict[str, Any]]
    related_tests: list[dict[str, Any]]
    documentation: list[dict[str, Any]]
    excluded_or_summarized: list[dict[str, Any]]
    total_token_count: int
    retrieval_metadata: dict[str, Any]
