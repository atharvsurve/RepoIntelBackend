"""Structural retrieval via query-identifier and file-path extraction."""

from __future__ import annotations

import re

from app.models.retrieval import SearchHit
from app.storage.sqlite_store import SQLiteStore

_PATH_PATTERN = re.compile(
    r"(?:[A-Za-z0-9_.\-]+/)+[A-Za-z0-9_.\-]+|"
    r"\b[A-Za-z0-9_.\-]+\.(?:py|java|js|ts|tsx|jsx|json|ya?ml|xml|md|sql|toml)\b"
)
_QUALIFIED_PATTERN = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+\b")
_CAMEL_OR_SNAKE = re.compile(
    r"\b(?:[a-z]+_[a-z0-9_]+|[a-z]+[A-Z][A-Za-z0-9]*|[A-Z][a-z0-9]+[A-Z][A-Za-z0-9]*)\b"
)
_PASCAL_SINGLE = re.compile(r"\b[A-Z][A-Za-z0-9]{2,}\b")


def extract_query_clues(query: str) -> tuple[list[str], list[str]]:
    """Extract ``(file_paths, code_identifiers)`` from a user query."""
    paths: list[str] = []
    seen_paths: set[str] = set()
    for match in _PATH_PATTERN.findall(query):
        cleaned = match.strip().replace("\\", "/")
        if cleaned not in seen_paths:
            seen_paths.add(cleaned)
            paths.append(cleaned)

    identifiers: list[str] = []
    seen_ids: set[str] = set()

    # Skip file extension tails like service.py when extracting dotted symbol names
    path_set = set(paths)
    for pattern in (_QUALIFIED_PATTERN, _CAMEL_OR_SNAKE, _PASCAL_SINGLE):
        for match in pattern.findall(query):
            if match in path_set:
                continue
            if match not in seen_ids:
                seen_ids.add(match)
                identifiers.append(match)

    return paths, identifiers


class StructuralRetriever:
    """Matches extracted file paths and code identifiers directly against SQLite."""

    def __init__(self, store: SQLiteStore) -> None:
        self.store = store

    def search(self, query: str, limit: int = 20) -> list[SearchHit]:
        """Retrieve symbols and files matching structural clues in ``query``."""
        paths, identifiers = extract_query_clues(query)
        if not paths and not identifiers:
            return []

        scored: dict[str, tuple[float, SearchHit]] = {}

        with self.connect() as conn:
            # 1. File path matches
            for p_clue in paths:
                rows = conn.execute(
                    """
                    SELECT relative_path, language, category
                    FROM files
                    WHERE relative_path = ? OR relative_path LIKE ? OR relative_path LIKE ?
                    """,
                    (p_clue, f"%/{p_clue}", f"%{p_clue}%"),
                ).fetchall()
                for r in rows:
                    rel = str(r["relative_path"])
                    if rel == p_clue:
                        score = 1.0
                        reason = f"Exact file path match: '{p_clue}'"
                    elif rel.endswith(f"/{p_clue}"):
                        score = 0.9
                        reason = f"Filename match: '{p_clue}'"
                    else:
                        score = 0.65
                        reason = f"Partial file path match: '{p_clue}'"

                    key = f"file:{rel}"
                    existing = scored.get(key)
                    if existing is None or score > existing[0]:
                        scored[key] = (
                            score,
                            SearchHit(
                                entry_id=key,
                                entry_type="file",
                                file_path=rel,
                                symbol_id=None,
                                qualified_name=rel,
                                symbol_type=str(r["category"]),
                                signature=str(r["language"]),
                                start_line=1,
                                end_line=1,
                                score=score,
                                source="structural",
                                snippet="",
                                reasons=[reason],
                            ),
                        )

            # 2. Symbol identifier matches
            for ident in identifiers:
                rows = conn.execute(
                    """
                    SELECT * FROM symbols
                    WHERE qualified_name = ?
                       OR name = ?
                       OR qualified_name LIKE ?
                    """,
                    (ident, ident, f"%.{ident}"),
                ).fetchall()
                for r in rows:
                    sym = self.store._row_to_symbol(r)
                    if sym.qualified_name == ident:
                        score = 1.0
                        reason = f"Exact qualified symbol match: '{ident}'"
                    elif sym.qualified_name.endswith(f".{ident}") and "." in ident:
                        score = 0.95
                        reason = f"Qualified suffix match: '{ident}'"
                    elif sym.name == ident:
                        score = 0.85
                        reason = f"Exact symbol name match: '{ident}'"
                    else:
                        score = 0.7
                        reason = f"Symbol suffix match: '{ident}'"

                    key = f"sym:{sym.id}"
                    existing = scored.get(key)
                    if existing is None or score > existing[0]:
                        scored[key] = (
                            score,
                            SearchHit(
                                entry_id=sym.id,
                                entry_type="symbol",
                                file_path=sym.file_path,
                                symbol_id=sym.id,
                                qualified_name=sym.qualified_name,
                                symbol_type=sym.symbol_type.value,
                                signature=sym.signature,
                                start_line=sym.start_line,
                                end_line=sym.end_line,
                                score=score,
                                source="structural",
                                snippet=sym.docstring or sym.signature,
                                reasons=[reason],
                            ),
                        )

                # Also match exact code/config identifiers inside indexed chunks (e.g. YAML keys)
                if not rows and ("_" in ident or "." in ident):
                    chunk_rows = conn.execute(
                        """
                        SELECT * FROM chunks
                        WHERE content LIKE ?
                        LIMIT 5
                        """,
                        (f"%{ident}%",),
                    ).fetchall()
                    for cr in chunk_rows:
                        ckey = f"chunk:{cr['id']}"
                        if ckey not in scored:
                            scored[ckey] = (
                                0.78,
                                SearchHit(
                                    entry_id=str(cr["id"]),
                                    entry_type="chunk",
                                    file_path=str(cr["file_path"]),
                                    symbol_id=cr["symbol_id"],
                                    qualified_name=str(cr["qualified_name"]),
                                    symbol_type=str(cr["symbol_type"]),
                                    signature=None,
                                    start_line=int(cr["start_line"]),
                                    end_line=int(cr["end_line"]),
                                    score=0.78,
                                    source="structural",
                                    snippet=str(cr["content"])[:400],
                                    reasons=[f"Exact identifier occurrence in chunk: '{ident}'"],
                                ),
                            )

        ranked = sorted(
            (pair[1] for pair in scored.values()),
            key=lambda h: (-h.score, h.file_path, h.start_line),
        )[:limit]

        for rank, hit in enumerate(ranked, start=1):
            hit.per_source_ranks = {"structural": rank}
            hit.per_source_scores = {"structural": hit.score}
        return ranked

    def connect(self):
        """Delegate connection opening to SQLiteStore."""
        return self.store.connect()
