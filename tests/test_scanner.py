"""Tests for Step 2: repository scanner, ignore rules, and sensitive-file safeguards."""

from __future__ import annotations

import subprocess
from pathlib import Path

from app.config import Settings
from app.models.repository import FileCategory, Language, SkipReason
from app.repository.scanner import scan_repository


def _create_sample_tree(root: Path) -> None:
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "docs").mkdir()
    (root / "node_modules" / "pkg").mkdir(parents=True)
    (root / "__pycache__").mkdir()

    (root / ".gitignore").write_text("*.log\nbuild_out/\n", encoding="utf-8")
    (root / ".agentignore").write_text("docs/scratch.md\n", encoding="utf-8")

    (root / "src" / "service.py").write_text(
        "def create_booking(user_id: str) -> str:\n    return user_id\n",
        encoding="utf-8",
    )
    (root / "src" / "Model.java").write_text(
        "public class Model { public int id() { return 1; } }\n",
        encoding="utf-8",
    )
    (root / "src" / "schema.sql").write_text("CREATE TABLE bookings (id INT);\n", encoding="utf-8")
    (root / "src" / "app.ts").write_text("export const x: number = 1;\n", encoding="utf-8")
    (root / "tests" / "test_service.py").write_text(
        "def test_ok(): assert True\n", encoding="utf-8"
    )
    (root / "docs" / "guide.md").write_text("# Guide\nDetails.\n", encoding="utf-8")
    (root / "docs" / "scratch.md").write_text("Ignore me.\n", encoding="utf-8")
    (root / "config.yaml").write_text("port: 8080\n", encoding="utf-8")

    # Ignored & generated files
    (root / "debug.log").write_text("ignored log\n", encoding="utf-8")
    (root / "node_modules" / "pkg" / "index.js").write_text(
        "module.exports = {};\n", encoding="utf-8"
    )
    (root / "__pycache__" / "service.cpython-311.pyc").write_bytes(b"\x00\x01\x02")

    # Binary file
    (root / "logo.bin").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00")
    (root / "blob.txt").write_bytes(b"hello\x00world")

    # Sensitive files (filename + content)
    (root / ".env").write_text("DB_PASS=supersecret\n", encoding="utf-8")
    (root / ".env.local").write_text("LOCAL_TOKEN=123\n", encoding="utf-8")
    (root / "private.pem").write_text("not even key text\n", encoding="utf-8")
    (root / "credentials.json").write_text('{"client": "abc"}\n', encoding="utf-8")
    (root / "src" / "leaked.py").write_text(
        'API_KEY = "sk-proj-1234567890abcdef1234567890abcdef"\n',
        encoding="utf-8",
    )
    (root / "src" / "key_material.txt").write_text(
        "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA\n-----END RSA PRIVATE KEY-----\n",
        encoding="utf-8",
    )


def test_scanner_filesystem_walk_without_git(tmp_path: Path) -> None:
    _create_sample_tree(tmp_path)
    result = scan_repository(tmp_path, Settings())

    assert result.repository.is_git_repo is False
    assert result.repository.discovery_method == "filesystem_walk"

    paths = {f.relative_path: f for f in result.files}
    assert "src/service.py" in paths
    assert "src/Model.java" in paths
    assert "src/schema.sql" in paths
    assert "src/app.ts" in paths
    assert "tests/test_service.py" in paths
    assert "docs/guide.md" in paths
    assert "config.yaml" in paths

    assert paths["src/service.py"].language == Language.PYTHON
    assert paths["src/service.py"].category == FileCategory.SOURCE
    assert paths["src/Model.java"].language == Language.JAVA
    assert paths["tests/test_service.py"].category == FileCategory.TEST
    assert paths["docs/guide.md"].category == FileCategory.DOCS
    assert paths["config.yaml"].category == FileCategory.CONFIG
    assert len(paths["src/service.py"].sha256) == 64

    # Excluded items must never be indexed
    excluded_paths = {
        "debug.log",
        "docs/scratch.md",
        "node_modules/pkg/index.js",
        "logo.bin",
        "blob.txt",
        ".env",
        ".env.local",
        "private.pem",
        "credentials.json",
        "src/leaked.py",
        "src/key_material.txt",
    }
    assert excluded_paths.isdisjoint(paths.keys())

    skipped_by_path = {s.relative_path: s.reason for s in result.skipped}
    assert skipped_by_path[".env"] == SkipReason.SENSITIVE_FILENAME
    assert skipped_by_path[".env.local"] == SkipReason.SENSITIVE_FILENAME
    assert skipped_by_path["private.pem"] == SkipReason.SENSITIVE_FILENAME
    assert skipped_by_path["credentials.json"] == SkipReason.SENSITIVE_FILENAME
    assert skipped_by_path["src/leaked.py"] == SkipReason.SENSITIVE_CONTENT
    assert skipped_by_path["src/key_material.txt"] == SkipReason.SENSITIVE_CONTENT
    assert skipped_by_path["docs/scratch.md"] == SkipReason.IGNORED
    assert skipped_by_path["blob.txt"] == SkipReason.BINARY


def test_scanner_prefers_git_ls_files_when_git_repo(tmp_path: Path) -> None:
    _create_sample_tree(tmp_path)
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "src/service.py", "config.yaml"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)

    result = scan_repository(tmp_path, Settings())
    assert result.repository.is_git_repo is True
    assert result.repository.discovery_method == "git_ls_files"
    assert result.repository.git_commit is not None

    paths = {f.relative_path for f in result.files}
    assert "src/service.py" in paths
    assert "src/leaked.py" not in paths
    assert ".env" not in paths
    assert "debug.log" not in paths
