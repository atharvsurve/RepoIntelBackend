"""Read-only repository tools wrapping the Phase 1 engine cleanly.

Each tool validates typed Pydantic arguments, delegates to the existing engine
(RetrievalEngine, SQLiteStore, DependencyGraph, ContextAssembler), and returns
file- and line-anchored ToolSnippets. Extensible for future approval-gated writes.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from app.config import Settings
from app.context import ContextAssembler
from app.graph import build_dependency_graph, generate_repo_map, trace_symbol
from app.retrieval import RetrievalEngine
from app.runtime import AppContext
from app.storage.pipeline import resolve_db_path
from app.storage.sqlite_store import SQLiteStore
from app.tools.models import (
    BudgetedQueryInput,
    GetSymbolInput,
    ReadLinesInput,
    RepoMapInput,
    SearchCodeInput,
    SymbolGraphInput,
    ToolSnippet,
)
from app.tools.sandbox import safe_read_lines


@dataclass(frozen=True)
class ToolSpec:
    """Declarative specification for a tool registered in ToolRunner."""

    name: str
    description: str
    input_model: type[BaseModel]
    handler: Callable[[Any], list[ToolSnippet] | str]
    is_read_only: bool = True
    requires_approval: bool = False


class RepoTools:
    """Collection of read-only repository tools bound to one indexed repository."""

    def __init__(
        self,
        repo_root: Path | str,
        settings: Settings | None = None,
        app_context: AppContext | None = None,
    ) -> None:
        self.repo_root = Path(repo_root).resolve()
        self.settings = settings or Settings()
        self.app_context = app_context or AppContext(self.settings)
        self.store = SQLiteStore(resolve_db_path(self.repo_root, self.settings))
        self.engine = RetrievalEngine.from_repo(
            self.repo_root, self.settings, app_context=self.app_context
        )
        self._graph: object | None = None

    def _get_graph(self):
        if self._graph is None:
            self._graph = build_dependency_graph(self.store, persist_resolutions=False)
        return self._graph

    def search_code(self, args: SearchCodeInput) -> list[ToolSnippet]:
        """Search indexed code and docs using RRF hybrid retrieval."""
        hits = self.engine.search(args.query, limit=args.k)
        snippets: list[ToolSnippet] = []
        for h in hits:
            rel, s, e, content = safe_read_lines(
                self.repo_root, h.file_path, h.start_line, h.end_line
            )
            snippets.append(
                ToolSnippet(
                    file_path=rel,
                    start_line=s,
                    end_line=e,
                    qualified_name=h.qualified_name,
                    symbol_type=h.symbol_type,
                    score=h.score,
                    content=content or h.snippet,
                    note="; ".join(h.reasons[:2]),
                )
            )
        return snippets

    def get_symbol(self, args: GetSymbolInput) -> list[ToolSnippet]:
        """Look up matching symbols and return their exact AST line spans."""
        matches = self.store.get_symbols_by_query(args.qualified_name)[:5]
        out: list[ToolSnippet] = []
        for sym in matches:
            rel, s, e, content = safe_read_lines(
                self.repo_root, sym.file_path, sym.start_line, sym.end_line
            )
            out.append(
                ToolSnippet(
                    file_path=rel,
                    start_line=s,
                    end_line=e,
                    qualified_name=sym.qualified_name,
                    symbol_type=sym.symbol_type.value,
                    score=1.0,
                    content=content,
                    note=sym.signature,
                )
            )
        return out

    def _trace_relation(self, symbol: str, field: str) -> list[ToolSnippet]:
        graph = self._get_graph()
        traced = trace_symbol(graph, self.store, symbol)
        matches = traced.get("matches", [])
        if not isinstance(matches, list) or not matches:
            return []

        snippets: list[ToolSnippet] = []
        seen: set[tuple[str, str]] = set()
        for entry in matches[:2]:
            rel_items = entry.get(field, []) if isinstance(entry, dict) else []
            for info in rel_items:
                qual = str(info.get("qualified_name", ""))
                fpath = str(info.get("file_path", ""))
                if not fpath or (fpath, qual) in seen:
                    continue
                seen.add((fpath, qual))
                conf = info.get("confidence", 0.0)
                status = info.get("resolution_status", "resolved")
                syms = self.store.get_symbols_by_query(qual) if qual else []
                s_line, e_line = (syms[0].start_line, syms[0].end_line) if syms else (1, 40)
                rel, s, e, content = safe_read_lines(self.repo_root, fpath, s_line, e_line)
                snippets.append(
                    ToolSnippet(
                        file_path=rel,
                        start_line=s,
                        end_line=e,
                        qualified_name=qual or rel,
                        score=float(conf),
                        content=content,
                        note=f"{field} (conf={conf}, {status})",
                    )
                )
        return snippets

    def find_callers(self, args: SymbolGraphInput) -> list[ToolSnippet]:
        """Find callers of ``args.symbol`` with confidence and resolution status."""
        return self._trace_relation(args.symbol, "callers")

    def find_callees(self, args: SymbolGraphInput) -> list[ToolSnippet]:
        """Find callees invoked by ``args.symbol`` with confidence and resolution status."""
        return self._trace_relation(args.symbol, "callees")

    def find_tests_for(self, args: SymbolGraphInput) -> list[ToolSnippet]:
        """Find related test functions or test files exercising ``args.symbol``."""
        return self._trace_relation(args.symbol, "tests")

    def read_lines(self, args: ReadLinesInput) -> list[ToolSnippet]:
        """Read an explicit 1-indexed inclusive line range from a sandboxed repository file."""
        rel, s, e, content = safe_read_lines(self.repo_root, args.file, args.start, args.end)
        return [
            ToolSnippet(
                file_path=rel,
                start_line=s,
                end_line=e,
                qualified_name=rel,
                symbol_type="file_slice",
                score=1.0,
                content=content,
            )
        ]

    def get_repo_map(self, args: RepoMapInput) -> str:
        """Generate a PageRank-ordered overview map within ``args.budget`` tokens."""
        return generate_repo_map(
            self.store,
            self._get_graph(),
            token_budget=args.budget,
            include_tests=self.settings.include_tests_in_rank,
        )

    def get_context(self, args: BudgetedQueryInput) -> list[ToolSnippet]:
        """Assemble a token-budgeted context package and return its source items."""
        assembler = ContextAssembler(self.settings, app_context=self.app_context)
        pkg = assembler.assemble(self.repo_root, args.query, total_budget=args.budget)
        snippets: list[ToolSnippet] = []
        for item in [
            *pkg.relevant_symbols,
            *pkg.dependency_information,
            *pkg.related_tests,
            *pkg.documentation,
        ]:
            snippets.append(
                ToolSnippet(
                    file_path=item.file_path,
                    start_line=item.start_line,
                    end_line=item.end_line,
                    qualified_name=item.qualified_name,
                    symbol_type=item.symbol_type,
                    score=item.score,
                    content=item.content,
                    note="; ".join(item.reasons[:2]),
                )
            )
        return snippets

    def specs(self) -> dict[str, ToolSpec]:
        """Return all registered read-only ToolSpecs keyed by tool name."""
        items = [
            ToolSpec(
                "search_code",
                "Hybrid search across code, symbols, and docs.",
                SearchCodeInput,
                self.search_code,
            ),
            ToolSpec(
                "get_symbol",
                "Fetch exact source lines for a symbol name or qualified name.",
                GetSymbolInput,
                self.get_symbol,
            ),
            ToolSpec(
                "find_callers",
                "Find symbols calling the target symbol.",
                SymbolGraphInput,
                self.find_callers,
            ),
            ToolSpec(
                "find_callees",
                "Find symbols called by the target symbol.",
                SymbolGraphInput,
                self.find_callees,
            ),
            ToolSpec(
                "read_lines",
                "Read specific line numbers from a repository file.",
                ReadLinesInput,
                self.read_lines,
            ),
            ToolSpec(
                "find_tests_for",
                "Find tests linked to the target symbol.",
                SymbolGraphInput,
                self.find_tests_for,
            ),
            ToolSpec(
                "get_repo_map",
                "Return PageRank repository overview map.",
                RepoMapInput,
                self.get_repo_map,
            ),
            ToolSpec(
                "get_context",
                "Run full token-budgeted ContextAssembler for a query.",
                BudgetedQueryInput,
                self.get_context,
            ),
        ]
        return {spec.name: spec for spec in items}
