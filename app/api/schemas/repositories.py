"""Request and response schemas for repository management and browsing."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class CreateRepositoryGitRequest(BaseModel):
    """Request body for adding a repository by HTTPS Git URL."""

    url: str = Field(min_length=8)
    ref: str | None = None
    token: str | None = None
    name: str | None = None


class ReindexRepositoryRequest(BaseModel):
    """Request body for triggering incremental or full reindex."""

    full: bool = False


class RepositoryStatsResponse(BaseModel):
    """Repository indexing statistics (non-sensitive)."""

    files: int = 0
    symbols: int = 0
    chunks: int = 0
    languages: dict[str, int] = Field(default_factory=dict)
    skipped_sensitive: int = 0


class RepositoryResponse(BaseModel):
    """Public repository representation (never contains tokens or absolute server paths)."""

    id: str
    owner_id: str
    name: str
    source_type: str
    source_url: str | None = None
    ref: str | None = None
    commit_sha: str | None = None
    status: str
    stats: RepositoryStatsResponse = Field(default_factory=RepositoryStatsResponse)
    error_message: str | None = None
    job_id: str | None = None
    created_at: str
    updated_at: str
    last_used_at: str


class FileEntryResponse(BaseModel):
    """Single indexed file metadata."""

    relative_path: str
    language: str
    category: str
    size_bytes: int
    has_syntax_errors: bool = False


class FileContentResponse(BaseModel):
    """Sandboxed file slice response."""

    path: str
    start_line: int
    end_line: int
    content: str


class RepoMapResponse(BaseModel):
    """PageRank repository map response."""

    repository_id: str
    token_budget: int
    repo_map: str


class SymbolResponse(BaseModel):
    """Parsed code symbol summary."""

    id: str
    name: str
    qualified_name: str
    symbol_type: str
    language: str
    file_path: str
    start_line: int
    end_line: int
    signature: str
    docstring: str | None = None


class SymbolRelationsResponse(BaseModel):
    """Symbol relations (callers, callees, parents, implementations, tests)."""

    symbol_id: str
    qualified_name: str
    relations: Any


class GraphNodeResponse(BaseModel):
    """Capped dependency graph node."""

    id: str
    qualified_name: str
    file_path: str
    node_type: str


class GraphEdgeResponse(BaseModel):
    """Capped dependency graph edge."""

    source: str
    target: str
    relationship_type: str
    confidence: float


class GraphResponse(BaseModel):
    """Capped dependency graph response."""

    nodes: list[GraphNodeResponse]
    edges: list[GraphEdgeResponse]
