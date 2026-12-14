"""Tests for Step 11 & 12: incremental indexing, rename/delete handling, and full CLI."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from app.config import Settings
from app.main import main as cli_main
from app.storage import pipeline as pipeline_mod
from app.storage.pipeline import index_repository_incremental, resolve_db_path, resolve_faiss_path
from app.storage.sqlite_store import SQLiteStore

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def test_incremental_indexing_added_modified_renamed_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    shutil.copytree(
        FIXTURES_DIR / "synthetic_booking_repo",
        repo,
        ignore=shutil.ignore_patterns(".repointel"),
    )
    settings = Settings(embedding_provider="hash")

    # 1. Initial full index
    _, rep1, stats1 = index_repository_incremental(repo, settings)
    assert rep1.mode == "full"
    initial_files = int(stats1["files"] or 0)
    assert initial_files > 0

    # 2. Re-run with no changes -> 0 files reparsed, 0 embeddings recomputed
    parse_calls: list[str] = []
    orig_parse = pipeline_mod.parse_file

    def tracked_parse(fp: str, lang, text: str):
        parse_calls.append(fp)
        return orig_parse(fp, lang, text)

    monkeypatch.setattr(pipeline_mod, "parse_file", tracked_parse)
    _, rep2, _ = index_repository_incremental(repo, settings)
    assert rep2.mode == "incremental"
    assert parse_calls == []
    assert rep2.unchanged == initial_files
    assert rep2.newly_embedded == 0

    # 3. Apply add + modify + rename + delete
    (repo / "src" / "audit.py").write_text(
        "def write_audit(event: str) -> None:\n    pass\n", encoding="utf-8"
    )
    val_path = repo / "src" / "validators.py"
    val_path.write_text(
        val_path.read_text(encoding="utf-8")
        + "\ndef validate_currency(code: str) -> bool:\n    return len(code) == 3\n",
        encoding="utf-8",
    )
    # Rename notifications.py -> alerts.py with identical content
    (repo / "src" / "notifications.py").rename(repo / "src" / "alerts.py")
    # Delete config/booking.yaml
    (repo / "config" / "booking.yaml").unlink()

    parse_calls.clear()
    _, rep3, stats3 = index_repository_incremental(repo, settings)
    assert rep3.mode == "incremental"
    assert "src/audit.py" in rep3.added
    assert "src/validators.py" in rep3.modified
    assert ("src/notifications.py", "src/alerts.py") in rep3.renamed
    assert "config/booking.yaml" in rep3.deleted
    assert set(parse_calls) == {"src/audit.py", "src/validators.py", "src/alerts.py"}

    store = SQLiteStore(resolve_db_path(repo, settings))
    # Deleted and old renamed files' symbols/FTS entries must be gone
    assert all(
        h.file_path != "config/booking.yaml"
        for h in store.search_fts("cancellation_window_hours")
    )
    notif_hits = store.search_fts("NotificationDispatcher")
    assert notif_hits
    assert all(h.file_path != "src/notifications.py" for h in notif_hits)
    assert any(h.file_path == "src/alerts.py" for h in notif_hits)
    # Added and modified symbols must be searchable
    assert any("write_audit" in (h.qualified_name or "") for h in store.search_fts("write_audit"))
    assert any(
        "validate_currency" in (h.qualified_name or "")
        for h in store.search_fts("validate_currency")
    )
    assert resolve_faiss_path(repo, settings).is_file()
    assert int(stats3["files"] or 0) == initial_files  # +1 added -1 deleted


def test_full_cli_end_to_end(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = tmp_path / "cli_repo"
    shutil.copytree(
        FIXTURES_DIR / "synthetic_booking_repo",
        repo,
        ignore=shutil.ignore_patterns(".repointel"),
    )

    assert cli_main(["--provider", "hash", "index", "--repo", str(repo)]) == 0
    idx_out = json.loads(capsys.readouterr().out)
    assert idx_out["report"]["mode"] == "full"

    assert cli_main(["--provider", "hash", "inspect", "--repo", str(repo)]) == 0
    insp_out = json.loads(capsys.readouterr().out)
    assert insp_out["stats"]["files"] > 0
    assert "booking_service.py" in insp_out["repo_map"]

    assert (
        cli_main(
            [
                "--provider",
                "hash",
                "search",
                "--repo",
                str(repo),
                "--query",
                "Where is booking created?",
            ]
        )
        == 0
    )
    search_out = capsys.readouterr().out
    assert "createBooking" in search_out

    assert (
        cli_main(
            [
                "--provider",
                "hash",
                "trace",
                "--repo",
                str(repo),
                "--symbol",
                "BookingService.createBooking",
            ]
        )
        == 0
    )
    trace_out = json.loads(capsys.readouterr().out)
    assert trace_out["matches"]

    assert (
        cli_main(
            [
                "--provider",
                "hash",
                "context",
                "--repo",
                str(repo),
                "--query",
                "Review booking cancellation",
                "--json",
            ]
        )
        == 0
    )
    ctx_out = json.loads(capsys.readouterr().out)
    assert ctx_out["user_query"] == "Review booking cancellation"
    assert ctx_out["total_token_count"] <= ctx_out["effective_token_budget"]
    assert ctx_out["relevant_files"]
