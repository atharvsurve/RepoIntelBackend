"""Plain sqlite3 app database with PRAGMA user_version migrations.

Separate from per-repository index.db databases; enforces foreign_keys=ON and
WAL mode on every connection, consistent with app/storage/sqlite_store.py.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from app.config import Settings

_MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(UTC).isoformat()


def resolve_app_db_path(settings: Settings) -> Path:
    """Return the configured app SQLite DB path (defaults to storage_root/app.db)."""
    if settings.app_db_path is not None:
        return settings.app_db_path
    return settings.storage_root / "app.db"


class AppDatabase:
    """Manages connections and versioned SQL migrations for the API app database."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.migrate()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Open a SQLite connection with WAL mode, foreign keys ON, and Row factory."""
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def user_version(self) -> int:
        """Return current PRAGMA user_version."""
        with self.connect() as conn:
            row = conn.execute("PRAGMA user_version").fetchone()
            return int(row[0]) if row else 0

    def migrate(self) -> int:
        """Apply pending numbered SQL migrations in order and return final user_version."""
        migration_files = sorted(_MIGRATIONS_DIR.glob("v*.sql"))
        with self.connect() as conn:
            current = int(conn.execute("PRAGMA user_version").fetchone()[0])
            for sql_file in migration_files:
                ver_str = sql_file.stem.split("_", 1)[0].lstrip("v")
                ver = int(ver_str)
                if ver <= current:
                    continue
                sql_script = sql_file.read_text(encoding="utf-8")
                conn.executescript(sql_script)
                conn.execute(f"PRAGMA user_version = {ver}")
                current = ver
            return current

    def ping(self) -> bool:
        """Return True if database accepts a trivial query."""
        with self.connect() as conn:
            conn.execute("SELECT 1").fetchone()
            return True
