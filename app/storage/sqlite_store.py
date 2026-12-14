"""SQLite source-of-truth storage, FTS5 keyword search, and schema versioning."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from app.logging_config import get_logger
from app.models.parsing import (
    ImportRecord,
    ParseResult,
    RawRelationship,
    RelationshipType,
    ResolutionStatus,
    Symbol,
    SymbolType,
)
from app.models.repository import Language, RepositoryInfo, ScannedFile
from app.models.retrieval import SearchHit
from app.storage.fts import build_fts_query, split_identifier

logger = get_logger("storage.sqlite")

SCHEMA_VERSION = 3

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS repositories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    root_path TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    is_git_repo INTEGER NOT NULL,
    discovery_method TEXT NOT NULL,
    git_branch TEXT,
    git_commit TEXT,
    indexed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    repository_id INTEGER NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    relative_path TEXT NOT NULL,
    language TEXT NOT NULL,
    category TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    mtime_ns INTEGER NOT NULL,
    git_status TEXT,
    has_syntax_errors INTEGER NOT NULL DEFAULT 0,
    indexed_at TEXT NOT NULL,
    UNIQUE(repository_id, relative_path)
);

CREATE TABLE IF NOT EXISTS symbols (
    id TEXT PRIMARY KEY,
    file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    qualified_name TEXT NOT NULL,
    symbol_type TEXT NOT NULL,
    language TEXT NOT NULL,
    file_path TEXT NOT NULL,
    start_line INTEGER NOT NULL,
    end_line INTEGER NOT NULL,
    signature TEXT NOT NULL,
    parent_symbol_id TEXT,
    parent_qualified_name TEXT,
    parameters_json TEXT NOT NULL,
    return_type TEXT,
    decorators_json TEXT NOT NULL,
    docstring TEXT
);

CREATE INDEX IF NOT EXISTS idx_symbols_file_id ON symbols(file_id);
CREATE INDEX IF NOT EXISTS idx_symbols_name ON symbols(name);
CREATE INDEX IF NOT EXISTS idx_symbols_qualified_name ON symbols(qualified_name);

CREATE TABLE IF NOT EXISTS imports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    file_path TEXT NOT NULL,
    language TEXT NOT NULL,
    module_name TEXT NOT NULL,
    imported_names_json TEXT NOT NULL,
    alias TEXT,
    is_relative INTEGER NOT NULL,
    line_number INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_imports_file_id ON imports(file_id);

CREATE TABLE IF NOT EXISTS relationships (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    source_symbol_id TEXT,
    source_qualified_name TEXT NOT NULL,
    source_file_path TEXT NOT NULL,
    target_symbol_id TEXT,
    target_name TEXT NOT NULL,
    relationship_type TEXT NOT NULL,
    confidence REAL NOT NULL,
    resolution_status TEXT NOT NULL,
    line_number INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_rel_source_sym ON relationships(source_symbol_id);
CREATE INDEX IF NOT EXISTS idx_rel_target_sym ON relationships(target_symbol_id);
CREATE INDEX IF NOT EXISTS idx_rel_file_id ON relationships(file_id);

CREATE TABLE IF NOT EXISTS chunks (
    id TEXT PRIMARY KEY,
    file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    symbol_id TEXT REFERENCES symbols(id) ON DELETE SET NULL,
    parent_symbol_id TEXT,
    parent_qualified_name TEXT,
    file_path TEXT NOT NULL,
    language TEXT NOT NULL,
    symbol_type TEXT NOT NULL,
    qualified_name TEXT NOT NULL,
    start_line INTEGER NOT NULL,
    end_line INTEGER NOT NULL,
    content TEXT NOT NULL,
    header_text TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    token_count INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_chunks_file_id ON chunks(file_id);
CREATE INDEX IF NOT EXISTS idx_chunks_content_hash ON chunks(content_hash);

CREATE TABLE IF NOT EXISTS embedding_cache (
    content_hash TEXT NOT NULL,
    model_name TEXT NOT NULL,
    model_version TEXT NOT NULL,
    dimensions INTEGER NOT NULL,
    vector_blob BLOB NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (content_hash, model_name, model_version)
);

CREATE TABLE IF NOT EXISTS index_metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS llm_cache (
    request_hash TEXT PRIMARY KEY,
    model TEXT NOT NULL,
    response_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS spans (
    span_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    parent_id TEXT,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    duration_ms REAL NOT NULL,
    status TEXT NOT NULL,
    attributes_json TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_spans_run_id ON spans(run_id);

CREATE TABLE IF NOT EXISTS run_summaries (
    run_id TEXT PRIMARY KEY,
    task TEXT NOT NULL,
    mode TEXT NOT NULL,
    stop_reason TEXT NOT NULL,
    total_latency_ms REAL NOT NULL,
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    total_tokens INTEGER NOT NULL,
    cost_usd REAL NOT NULL,
    tool_calls INTEGER NOT NULL,
    retries INTEGER NOT NULL,
    verifier_outcome TEXT NOT NULL,
    cassette_path TEXT,
    created_at TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS fts_entries USING fts5(
    entry_id UNINDEXED,
    entry_type UNINDEXED,
    file_path,
    symbol_name,
    qualified_name,
    signature,
    split_tokens,
    body_text,
    docs_text,
    tokenize='porter unicode61'
);
"""


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _slice_lines(text: str, start_line: int, end_line: int, max_lines: int = 40) -> str:
    lines = text.splitlines()
    if not lines:
        return ""
    s_idx = max(0, start_line - 1)
    e_idx = min(len(lines), end_line)
    if e_idx - s_idx > max_lines:
        e_idx = s_idx + max_lines
    return "\n".join(lines[s_idx:e_idx])


class SQLiteStore:
    """Manages SQLite persistence, WAL transactions, and FTS5 keyword search."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Open a SQLite connection with FK enforcement and WAL mode enabled."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self) -> None:
        """Create schema tables and apply versioned migrations if needed."""
        with self.connect() as conn:
            current_version = conn.execute("PRAGMA user_version;").fetchone()[0]
            if current_version < SCHEMA_VERSION:
                if 0 < current_version < 2:
                    conn.execute("DROP TABLE IF EXISTS fts_entries;")
                conn.executescript(_SCHEMA_SQL)
                # executescript commits implicitly; reapply PRAGMA inside same connection
                conn.execute("PRAGMA foreign_keys = ON;")
                conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION};")
                conn.execute(
                    """
                    INSERT OR REPLACE INTO index_metadata(key, value)
                    VALUES ('schema_version', ?)
                    """,
                    (str(SCHEMA_VERSION),),
                )
                logger.info("Initialized SQLite schema v%d at %s", SCHEMA_VERSION, self.db_path)

    def get_schema_version(self) -> int:
        """Return SQLite PRAGMA user_version."""
        with self.connect() as conn:
            return int(conn.execute("PRAGMA user_version;").fetchone()[0])

    def _upsert_repository(self, conn: sqlite3.Connection, repo: RepositoryInfo) -> int:
        now = _now_iso()
        conn.execute(
            """
            INSERT INTO repositories(
                root_path, name, is_git_repo, discovery_method, git_branch, git_commit, indexed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(root_path) DO UPDATE SET
                name = excluded.name,
                is_git_repo = excluded.is_git_repo,
                discovery_method = excluded.discovery_method,
                git_branch = excluded.git_branch,
                git_commit = excluded.git_commit,
                indexed_at = excluded.indexed_at
            """,
            (
                str(repo.root_path),
                repo.name,
                1 if repo.is_git_repo else 0,
                repo.discovery_method,
                repo.git_branch,
                repo.git_commit,
                now,
            ),
        )
        row = conn.execute(
            "SELECT id FROM repositories WHERE root_path = ?",
            (str(repo.root_path),),
        ).fetchone()
        assert row is not None
        return int(row["id"])

    def insert_file_bundle(
        self,
        conn: sqlite3.Connection,
        repository_id: int,
        scanned: ScannedFile,
        parsed: ParseResult,
        source_text: str,
    ) -> int:
        """Insert or update a file and its parsed symbols, imports, relationships, and FTS rows."""
        now = _now_iso()
        # Delete previous row if present so ON DELETE CASCADE cleans symbols/imports/rels
        existing = conn.execute(
            "SELECT id FROM files WHERE repository_id = ? AND relative_path = ?",
            (repository_id, scanned.relative_path),
        ).fetchone()
        if existing is not None:
            self._delete_fts_for_file(conn, scanned.relative_path)
            conn.execute("DELETE FROM files WHERE id = ?", (int(existing["id"]),))

        cur = conn.execute(
            """
            INSERT INTO files(
                repository_id, relative_path, language, category, size_bytes,
                sha256, mtime_ns, git_status, has_syntax_errors, indexed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                repository_id,
                scanned.relative_path,
                scanned.language.value,
                scanned.category.value,
                scanned.size_bytes,
                scanned.sha256,
                scanned.mtime_ns,
                scanned.git_status,
                1 if parsed.has_syntax_errors else 0,
                now,
            ),
        )
        file_id = int(cur.lastrowid)

        for sym in parsed.symbols:
            conn.execute(
                """
                INSERT OR REPLACE INTO symbols(
                    id, file_id, name, qualified_name, symbol_type, language, file_path,
                    start_line, end_line, signature, parent_symbol_id, parent_qualified_name,
                    parameters_json, return_type, decorators_json, docstring
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sym.id,
                    file_id,
                    sym.name,
                    sym.qualified_name,
                    sym.symbol_type.value,
                    sym.language.value,
                    sym.file_path,
                    sym.start_line,
                    sym.end_line,
                    sym.signature,
                    sym.parent_symbol_id,
                    sym.parent_qualified_name,
                    json.dumps(sym.parameters),
                    sym.return_type,
                    json.dumps(sym.decorators),
                    sym.docstring,
                ),
            )

            body_slice = _slice_lines(source_text, sym.start_line, sym.end_line)
            path_tail = "/".join(Path(sym.file_path).parts[-2:])
            split_tokens = " ".join(
                filter(
                    None,
                    [
                        split_identifier(sym.name),
                        split_identifier(sym.qualified_name),
                        split_identifier(path_tail),
                        split_identifier(sym.signature),
                    ],
                )
            )
            conn.execute(
                """
                INSERT INTO fts_entries(
                    entry_id, entry_type, file_path, symbol_name, qualified_name,
                    signature, split_tokens, body_text, docs_text
                ) VALUES (?, 'symbol', ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sym.id,
                    sym.file_path,
                    sym.name,
                    sym.qualified_name,
                    sym.signature,
                    split_tokens,
                    body_slice,
                    sym.docstring or "",
                ),
            )

        # Also index non-symbol / docs / config files as a file-level FTS document
        if not parsed.symbols or scanned.category.value in {"docs", "config"}:
            file_tail = "/".join(Path(scanned.relative_path).parts[-2:])
            file_split = split_identifier(file_tail)
            docs_body = source_text[:8000] if scanned.category.value == "docs" else ""
            code_body = "" if scanned.category.value == "docs" else source_text[:8000]
            conn.execute(
                """
                INSERT INTO fts_entries(
                    entry_id, entry_type, file_path, symbol_name, qualified_name,
                    signature, split_tokens, body_text, docs_text
                ) VALUES (?, 'file', ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"file:{scanned.relative_path}",
                    scanned.relative_path,
                    Path(scanned.relative_path).name,
                    scanned.relative_path,
                    scanned.language.value,
                    file_split,
                    code_body,
                    docs_body,
                ),
            )

        for imp in parsed.imports:
            conn.execute(
                """
                INSERT INTO imports(
                    file_id, file_path, language, module_name, imported_names_json,
                    alias, is_relative, line_number
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    file_id,
                    imp.file_path,
                    imp.language.value,
                    imp.module_name,
                    json.dumps(imp.imported_names),
                    imp.alias,
                    1 if imp.is_relative else 0,
                    imp.line_number,
                ),
            )

        for rel in parsed.relationships:
            conn.execute(
                """
                INSERT INTO relationships(
                    file_id, source_symbol_id, source_qualified_name, source_file_path,
                    target_symbol_id, target_name, relationship_type,
                    confidence, resolution_status, line_number
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    file_id,
                    rel.source_symbol_id,
                    rel.source_qualified_name,
                    rel.source_file_path,
                    None,
                    rel.target_name,
                    rel.relationship_type.value,
                    rel.confidence,
                    rel.resolution_status.value,
                    rel.line_number,
                ),
            )

        return file_id

    def _delete_fts_for_file(self, conn: sqlite3.Connection, relative_path: str) -> None:
        conn.execute("DELETE FROM fts_entries WHERE file_path = ?", (relative_path,))

    def delete_files_by_paths(
        self, conn: sqlite3.Connection, repository_id: int, relative_paths: list[str]
    ) -> None:
        """Delete file records, cascading symbols/imports/relationships/chunks, and FTS rows."""
        for rel in relative_paths:
            self._delete_fts_for_file(conn, rel)
            conn.execute(
                "DELETE FROM files WHERE repository_id = ? AND relative_path = ?",
                (repository_id, rel),
            )

    def update_unchanged_file_meta(
        self,
        conn: sqlite3.Connection,
        repository_id: int,
        scanned: ScannedFile,
    ) -> None:
        """Refresh mtime_ns and git_status for an unchanged file without reparsing."""
        conn.execute(
            """
            UPDATE files
            SET mtime_ns = ?, git_status = ?
            WHERE repository_id = ? AND relative_path = ?
            """,
            (scanned.mtime_ns, scanned.git_status, repository_id, scanned.relative_path),
        )

    def replace_repository_snapshot(
        self,
        repo: RepositoryInfo,
        items: list[tuple[ScannedFile, ParseResult, str]],
    ) -> int:
        """Atomically replace all indexed data for ``repo`` in one transaction."""
        with self.connect() as conn:
            repo_id = self._upsert_repository(conn, repo)
            old_paths = [
                row["relative_path"]
                for row in conn.execute(
                    "SELECT relative_path FROM files WHERE repository_id = ?", (repo_id,)
                ).fetchall()
            ]
            for old_path in old_paths:
                self._delete_fts_for_file(conn, old_path)
            conn.execute("DELETE FROM files WHERE repository_id = ?", (repo_id,))

            for scanned, parsed, source_text in items:
                self.insert_file_bundle(conn, repo_id, scanned, parsed, source_text)

            conn.execute(
                "INSERT OR REPLACE INTO index_metadata(key, value) VALUES ('last_indexed_at', ?)",
                (_now_iso(),),
            )
            return repo_id

    def search_fts(self, query: str, limit: int = 20) -> list[SearchHit]:
        """Search FTS5 entries with BM25 weighting across identifiers, paths, code, and docs."""
        fts_query = build_fts_query(query)
        if not fts_query:
            return []

        sql = """
        SELECT
            f.entry_id,
            f.entry_type,
            f.file_path,
            f.symbol_name,
            f.qualified_name,
            f.signature,
            f.body_text,
            f.docs_text,
            bm25(fts_entries, 0.0, 0.0, 2.0, 6.0, 5.0, 4.0, 3.0, 1.0, 2.0) AS rank,
            s.start_line,
            s.end_line,
            s.symbol_type,
            fi.category AS file_category
        FROM fts_entries AS f
        LEFT JOIN symbols AS s ON f.entry_type = 'symbol' AND f.entry_id = s.id
        LEFT JOIN files AS fi ON f.file_path = fi.relative_path
        WHERE fts_entries MATCH ?
        ORDER BY rank ASC
        LIMIT ?
        """
        with self.connect() as conn:
            rows = conn.execute(sql, (fts_query, limit * 2)).fetchall()

        hits: list[tuple[float, int, SearchHit]] = []
        for orig_idx, row in enumerate(rows):
            raw_bm25 = max(0.0, -float(row["rank"]))
            entry_type = str(row["entry_type"])
            file_cat = str(row["file_category"] or "source")
            # Prioritize parsed code symbols & docs/tests over generic file-level entries
            if entry_type == "file" and file_cat == "other":
                raw_bm25 *= 0.4
            elif entry_type == "file" and file_cat == "config":
                raw_bm25 *= 0.75
            elif entry_type == "symbol":
                raw_bm25 += 0.25
            score = round(raw_bm25, 6)
            entry_id = str(row["entry_id"])
            start_line = int(row["start_line"]) if row["start_line"] is not None else 1
            end_line = int(row["end_line"]) if row["end_line"] is not None else 1
            snippet = (row["body_text"] or row["docs_text"] or "")[:400]
            hits.append(
                (
                    score,
                    orig_idx,
                    SearchHit(
                        entry_id=entry_id,
                        entry_type=entry_type,
                        file_path=str(row["file_path"]),
                        symbol_id=entry_id if entry_type == "symbol" else None,
                        qualified_name=str(row["qualified_name"]),
                        symbol_type=row["symbol_type"],
                        signature=row["signature"],
                        start_line=start_line,
                        end_line=end_line,
                        score=score,
                        source="keyword",
                        snippet=snippet,
                        reasons=[],
                    ),
                )
            )
        hits.sort(key=lambda pair: (-pair[0], pair[1]))
        top_hits = [pair[2] for pair in hits[:limit]]
        for idx, hit in enumerate(top_hits, start=1):
            hit.reasons = [f"FTS5 BM25 match (rank #{idx})"]
            hit.per_source_ranks = {"keyword": idx}
            hit.per_source_scores = {"keyword": hit.score}
        return top_hits

    def get_symbols_by_query(self, symbol_query: str) -> list[Symbol]:
        """Look up symbols matching exact qualified_name, suffix, or short name."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM symbols
                WHERE qualified_name = ? OR name = ? OR qualified_name LIKE ?
                ORDER BY
                    CASE WHEN qualified_name = ? THEN 0
                         WHEN qualified_name LIKE ? THEN 1
                         ELSE 2 END,
                    file_path, start_line
                """,
                (
                    symbol_query,
                    symbol_query,
                    f"%.{symbol_query}",
                    symbol_query,
                    f"%.{symbol_query}",
                ),
            ).fetchall()
        return [self._row_to_symbol(r) for r in rows]

    def get_all_symbols(self) -> list[Symbol]:
        """Return all indexed symbols."""
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM symbols ORDER BY file_path, start_line"
            ).fetchall()
        return [self._row_to_symbol(r) for r in rows]

    def get_all_imports(self) -> list[ImportRecord]:
        """Return all indexed import records."""
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM imports ORDER BY file_path, line_number").fetchall()
        return [
            ImportRecord(
                file_path=r["file_path"],
                language=Language(r["language"]),
                module_name=r["module_name"],
                imported_names=json.loads(r["imported_names_json"]),
                alias=r["alias"],
                is_relative=bool(r["is_relative"]),
                line_number=int(r["line_number"]),
            )
            for r in rows
        ]

    def get_all_relationships(self) -> list[tuple[int, str | None, RawRelationship]]:
        """Return all stored relationships as (row_id, target_symbol_id, RawRelationship)."""
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM relationships ORDER BY id").fetchall()
        out: list[tuple[int, str | None, RawRelationship]] = []
        for r in rows:
            out.append(
                (
                    int(r["id"]),
                    r["target_symbol_id"],
                    RawRelationship(
                        source_symbol_id=r["source_symbol_id"],
                        source_qualified_name=r["source_qualified_name"],
                        source_file_path=r["source_file_path"],
                        target_name=r["target_name"],
                        relationship_type=RelationshipType(r["relationship_type"]),
                        confidence=float(r["confidence"]),
                        resolution_status=ResolutionStatus(r["resolution_status"]),
                        line_number=int(r["line_number"]),
                    ),
                )
            )
        return out

    def get_stats(self) -> dict[str, int | str | None]:
        """Return summary counts and repository metadata."""
        with self.connect() as conn:
            repo = conn.execute("SELECT * FROM repositories LIMIT 1").fetchone()
            files_count = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
            symbols_count = conn.execute("SELECT COUNT(*) FROM symbols").fetchone()[0]
            imports_count = conn.execute("SELECT COUNT(*) FROM imports").fetchone()[0]
            rels_count = conn.execute("SELECT COUNT(*) FROM relationships").fetchone()[0]
            chunks_count = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
            cache_count = conn.execute("SELECT COUNT(*) FROM embedding_cache").fetchone()[0]
            fts_count = conn.execute("SELECT COUNT(*) FROM fts_entries").fetchone()[0]
        return {
            "repo_name": repo["name"] if repo else None,
            "root_path": repo["root_path"] if repo else None,
            "git_branch": repo["git_branch"] if repo else None,
            "git_commit": repo["git_commit"] if repo else None,
            "files": int(files_count),
            "symbols": int(symbols_count),
            "imports": int(imports_count),
            "relationships": int(rels_count),
            "chunks": int(chunks_count),
            "embedding_cache": int(cache_count),
            "fts_entries": int(fts_count),
            "schema_version": self.get_schema_version(),
        }

    def get_all_files(self) -> list[dict[str, object]]:
        """Return file rows as dicts."""
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM files ORDER BY relative_path").fetchall()
        return [dict(r) for r in rows]

    @staticmethod
    def _row_to_symbol(row: sqlite3.Row) -> Symbol:
        return Symbol(
            id=row["id"],
            name=row["name"],
            qualified_name=row["qualified_name"],
            symbol_type=SymbolType(row["symbol_type"]),
            language=Language(row["language"]),
            file_path=row["file_path"],
            start_line=int(row["start_line"]),
            end_line=int(row["end_line"]),
            signature=row["signature"],
            parent_symbol_id=row["parent_symbol_id"],
            parent_qualified_name=row["parent_qualified_name"],
            parameters=json.loads(row["parameters_json"]),
            return_type=row["return_type"],
            decorators=json.loads(row["decorators_json"]),
            docstring=row["docstring"],
        )
