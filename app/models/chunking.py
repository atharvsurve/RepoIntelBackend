"""Domain models for AST-aware structural code and documentation chunks."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.models.repository import Language


class CodeChunk(BaseModel):
    """A self-contained, retrievable unit produced by the structural chunker."""

    id: str
    file_path: str
    symbol_id: str | None = None
    parent_symbol_id: str | None = None
    parent_qualified_name: str | None = None
    language: Language
    symbol_type: str
    qualified_name: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    header_text: str
    content: str
    content_hash: str
    token_count: int = Field(ge=0)

    def embedding_text(self) -> str:
        """Return header + code text used for embedding generation."""
        if self.header_text:
            return f"{self.header_text}\n{self.content}"
        return self.content
