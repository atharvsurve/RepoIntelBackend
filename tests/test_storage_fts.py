"""Tests for Step 4: SQLite schema, foreign keys, FTS5 identifier splitting, and CLI search."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.config import Settings
from app.main import main as cli_main
from app.storage.fts import build_fts_query, split_identifier
from app.storage.pipeline import index_repository_basic, resolve_db_path
from app.storage.sqlite_store import SCHEMA_VERSION, SQLiteStore


def test_split_identifier_and_fts_query() -> None:
    assert split_identifier("createBooking") == "create booking"
    assert split_identifier("BookingService.create_booking") == "booking service create booking"
    q = build_fts_query("Where is booking created?")
    assert '"booking"' in q
    assert '"created"' in q


def test_sqlite_pragmas_schema_version_and_foreign_keys(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "index.db")
    assert store.get_schema_version() == SCHEMA_VERSION

    with store.connect() as conn:
        fk = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        assert fk == 1
        assert str(mode).lower() == "wal"

        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO symbols(
                    id, file_id, name, qualified_name, symbol_type, language, file_path,
                    start_line, end_line, signature, parameters_json, decorators_json
                ) VALUES ('bad', 9999, 'x', 'x', 'function', 'python', 'x.py',
                          1, 1, 'def x()', '[]', '[]')
                """
            )


def test_index_and_fts_search_first_working_slice(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = tmp_path / "sample"
    (repo / "app").mkdir(parents=True)
    (repo / "app" / "bookings.py").write_text(
        '''
class BookingService:
    def createBooking(self, user_id: str) -> str:
        """Create a new booking record for a user."""
        return f"booking:{user_id}"

    def cancel_booking(self, booking_id: str) -> bool:
        return True
''',
        encoding="utf-8",
    )
    (repo / "README.md").write_text("# Sample Repo\nBooking workflow guide.\n", encoding="utf-8")

    settings = Settings()
    _, stats = index_repository_basic(repo, settings)
    assert stats["files"] == 2
    assert stats["symbols"] >= 4

    store = SQLiteStore(resolve_db_path(repo, settings))

    # CamelCase identifier matched by split natural-language tokens
    hits_nl = store.search_fts("create booking")
    assert hits_nl
    assert any(h.qualified_name and "createBooking" in h.qualified_name for h in hits_nl)

    # Exact identifier match
    hits_exact = store.search_fts("cancel_booking")
    assert hits_exact
    assert hits_exact[0].file_path == "app/bookings.py"

    # CLI smoke test
    assert cli_main(["index", "--repo", str(repo)]) == 0
    assert cli_main(["search", "--repo", str(repo), "--query", "create booking"]) == 0
    captured = capsys.readouterr().out
    assert "createBooking" in captured
