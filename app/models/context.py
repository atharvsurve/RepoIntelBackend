"""Domain models for token-budgeted Context Assembly output."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class AssembledItem(BaseModel):
    """A complete code/doc/test item included in the assembled context package."""

    file_path: str
    qualified_name: str | None = None
    symbol_type: str | None = None
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    score: float
    source: str
    token_count: int = Field(ge=0)
    reasons: list[str] = Field(default_factory=list)
    content: str


class ExcludedOrSummarizedItem(BaseModel):
    """Explicit record of an item that did not fit in full under the token budget."""

    file_path: str
    qualified_name: str | None = None
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    status: Literal["summarized", "excluded"]
    reason: str
    summary: str = ""
    token_count: int = Field(default=0, ge=0)


class ContextPackage(BaseModel):
    """Final token-budgeted context package ready for downstream consumption (no LLM called)."""

    user_query: str
    repository_overview: dict[str, object]
    repository_map: str
    agents_md: str | None = None
    relevant_files: list[str] = Field(default_factory=list)
    relevant_symbols: list[AssembledItem] = Field(default_factory=list)
    dependency_information: list[AssembledItem] = Field(default_factory=list)
    related_tests: list[AssembledItem] = Field(default_factory=list)
    documentation: list[AssembledItem] = Field(default_factory=list)
    excluded_or_summarized: list[ExcludedOrSummarizedItem] = Field(default_factory=list)
    retrieval_metadata: dict[str, object] = Field(default_factory=dict)
    total_token_count: int = Field(ge=0)
    effective_token_budget: int = Field(ge=0)

    def render_text(self) -> str:
        """Render the context package into a structured plain-text prompt bundle."""
        sections: list[str] = [
            f"=== USER QUERY ===\n{self.user_query}",
            "=== REPOSITORY OVERVIEW ===\n"
            + "\n".join(f"{k}: {v}" for k, v in self.repository_overview.items()),
            f"=== REPOSITORY MAP ===\n{self.repository_map}",
        ]
        if self.agents_md:
            sections.append(f"=== AGENTS.MD ===\n{self.agents_md}")

        if self.relevant_files:
            files_list = "\n".join(f"- {f}" for f in self.relevant_files)
            sections.append(f"=== RELEVANT FILES ===\n{files_list}")

        def _fmt_items(title: str, items: list[AssembledItem]) -> None:
            if not items:
                return
            blocks = [f"=== {title} ==="]
            for it in items:
                loc = f"{it.file_path}:{it.start_line}-{it.end_line}"
                why = "; ".join(it.reasons[:2]) if it.reasons else it.source
                blocks.append(
                    f"--- {it.qualified_name or it.file_path} ({loc}) "
                    f"[{it.source}, score={it.score:.4f}, tokens={it.token_count}] "
                    f"why: {why} ---\n{it.content}"
                )
            sections.append("\n".join(blocks))

        _fmt_items("RELEVANT SYMBOLS", self.relevant_symbols)
        _fmt_items("DEPENDENCY INFORMATION", self.dependency_information)
        _fmt_items("RELATED TESTS", self.related_tests)
        _fmt_items("DOCUMENTATION", self.documentation)

        ex_lines = ["=== EXCLUDED OR SUMMARIZED ==="]
        if self.excluded_or_summarized:
            for ex in self.excluded_or_summarized:
                loc = f"{ex.file_path}:{ex.start_line}-{ex.end_line}"
                line = f"- [{ex.status}] {ex.qualified_name or ex.file_path} ({loc}): {ex.reason}"
                if ex.summary:
                    line += f"\n  summary: {ex.summary}"
                ex_lines.append(line)
        else:
            ex_lines.append("none")
        sections.append("\n".join(ex_lines))

        sections.append(
            "=== RETRIEVAL METADATA ===\n"
            + "\n".join(f"{k}: {v}" for k, v in self.retrieval_metadata.items())
            + f"\ntotal_token_count: {self.total_token_count} / {self.effective_token_budget}"
        )
        return "\n\n".join(sections)
