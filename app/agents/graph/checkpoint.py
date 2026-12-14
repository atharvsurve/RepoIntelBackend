"""SQLite checkpointing and retention pruning for LangGraph runs.

Stores graph state in ``.repointel/checkpoints.db`` with ``thread_id = run_id``
using ``JsonPlusSerializer(pickle_fallback=False)`` so pickle deserialization is
explicitly disabled. Checkpoints hold code snippets and are treated as sensitive.
"""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver

from app.config import Settings
from app.storage.pipeline import resolve_data_dir


def resolve_checkpoint_db(repo_root: Path, settings: Settings) -> Path:
    """Return the local gitignored path to the LangGraph checkpoint SQLite DB."""
    data_dir = resolve_data_dir(repo_root, settings)
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir / "checkpoints.db"


def open_checkpoint_saver(
    repo_root: Path,
    settings: Settings,
) -> tuple[SqliteSaver, sqlite3.Connection]:
    """Open ``SqliteSaver`` with WAL, foreign_keys=ON, and pickle disabled."""
    db_path = resolve_checkpoint_db(repo_root, settings)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS checkpoint_runs (
            thread_id TEXT PRIMARY KEY,
            updated_at REAL NOT NULL
        )
        """
    )
    conn.commit()
    serde = JsonPlusSerializer(pickle_fallback=False)
    saver = SqliteSaver(conn, serde=serde)
    saver.setup()
    return saver, conn


def touch_checkpoint_run(conn: sqlite3.Connection, thread_id: str) -> None:
    """Record or refresh the timestamp for a checkpointed ``thread_id``."""
    conn.execute(
        """
        INSERT INTO checkpoint_runs (thread_id, updated_at)
        VALUES (?, ?)
        ON CONFLICT(thread_id) DO UPDATE SET updated_at = excluded.updated_at
        """,
        (thread_id, time.time()),
    )
    conn.commit()


def prune_checkpoints(
    repo_root: Path,
    settings: Settings,
    *,
    older_than_days: float,
) -> int:
    """Delete checkpoint threads older than ``older_than_days`` and return count."""
    db_path = resolve_checkpoint_db(repo_root, settings)
    if not db_path.exists():
        return 0
    saver, conn = open_checkpoint_saver(repo_root, settings)
    try:
        cutoff = time.time() - max(0.0, older_than_days) * 86400.0
        rows = conn.execute(
            "SELECT thread_id FROM checkpoint_runs WHERE updated_at < ?",
            (cutoff,),
        ).fetchall()
        pruned = 0
        for (thread_id,) in rows:
            saver.delete_thread(thread_id)
            conn.execute("DELETE FROM checkpoint_runs WHERE thread_id = ?", (thread_id,))
            pruned += 1
        conn.commit()
        return pruned
    finally:
        conn.close()
