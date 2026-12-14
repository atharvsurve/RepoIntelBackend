"""Domain models for search hits, fused retrieval results, and explanations."""

from __future__ import annotations

from pydantic import BaseModel, Field


class SearchHit(BaseModel):
    """Single retrieval hit from keyword, semantic, structural, or graph search."""

    entry_id: str
    entry_type: str = Field(description="'symbol', 'chunk', or 'file'")
    file_path: str
    symbol_id: str | None = None
    qualified_name: str | None = None
    symbol_type: str | None = None
    signature: str | None = None
    start_line: int = Field(default=1, ge=1)
    end_line: int = Field(default=1, ge=1)
    score: float
    source: str = Field(
        description="Retrieval source: 'keyword', 'semantic', 'structural', 'graph'."
    )
    snippet: str = ""
    reasons: list[str] = Field(default_factory=list)
    per_source_ranks: dict[str, int] = Field(default_factory=dict)
    per_source_scores: dict[str, float] = Field(default_factory=dict)
