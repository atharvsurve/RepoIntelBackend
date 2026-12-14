"""Repository scanner with Git-first discovery, ignore rules, and safeguards."""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path, PurePosixPath

import pathspec

from app.config import Settings
from app.logging_config import get_logger
from app.models.repository import (
    FileCategory,
    Language,
    RepositoryInfo,
    ScannedFile,
    ScanResult,
    SkippedFile,
    SkipReason,
)
from app.repository.safeguards import (
    check_sensitive_content,
    check_sensitive_filename,
    is_binary_bytes,
    is_binary_extension,
)

logger = get_logger("repository.scanner")

DEFAULT_GENERATED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".repointel",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        ".tox",
        ".nox",
        ".venv",
        "venv",
        "env",
        "node_modules",
        "target",
        "build",
        "dist",
        "out",
        ".gradle",
        ".idea",
        ".vscode",
        ".settings",
        ".mvn",
        "coverage",
        "htmlcov",
    }
)

IGNORED_METADATA_FILENAMES: frozenset[str] = frozenset(
    {
        "mvnw",
        "mvnw.cmd",
        "gradlew",
        "gradlew.bat",
        ".project",
        ".classpath",
    }
)

EXTENSION_LANGUAGE_MAP: dict[str, Language] = {
    ".py": Language.PYTHON,
    ".pyi": Language.PYTHON,
    ".java": Language.JAVA,
    ".js": Language.JAVASCRIPT,
    ".mjs": Language.JAVASCRIPT,
    ".cjs": Language.JAVASCRIPT,
    ".jsx": Language.JAVASCRIPT,
    ".ts": Language.TYPESCRIPT,
    ".tsx": Language.TYPESCRIPT,
    ".mts": Language.TYPESCRIPT,
    ".cts": Language.TYPESCRIPT,
    ".json": Language.JSON,
    ".jsonc": Language.JSON,
    ".yaml": Language.YAML,
    ".yml": Language.YAML,
    ".xml": Language.XML,
    ".pom": Language.XML,
    ".md": Language.MARKDOWN,
    ".markdown": Language.MARKDOWN,
    ".mdx": Language.MARKDOWN,
    ".sql": Language.SQL,
}

CONFIG_EXTENSIONS: frozenset[str] = frozenset(
    {".json", ".jsonc", ".yaml", ".yml", ".xml", ".toml", ".ini", ".cfg", ".properties", ".conf"}
)

CONFIG_FILENAMES: frozenset[str] = frozenset(
    {
        "pyproject.toml",
        "setup.cfg",
        "pom.xml",
        "build.gradle",
        "build.gradle.kts",
        "settings.gradle",
        "settings.gradle.kts",
        "package.json",
        "tsconfig.json",
        "dockerfile",
        "makefile",
        ".gitignore",
        ".agentignore",
    }
)


def detect_language(relative_path: str) -> Language:
    """Detect programming or markup language from file extension."""
    suffix = PurePosixPath(relative_path).suffix.lower()
    return EXTENSION_LANGUAGE_MAP.get(suffix, Language.OTHER)


def detect_category(relative_path: str, language: Language) -> FileCategory:
    """Classify a file as source, test, config, docs, or other."""
    posix = PurePosixPath(relative_path)
    parts_lower = [part.lower() for part in posix.parts[:-1]]
    name_lower = posix.name.lower()
    suffix = posix.suffix.lower()

    # Documentation files
    if language == Language.MARKDOWN or "docs" in parts_lower or "doc" in parts_lower:
        return FileCategory.DOCS
    if name_lower.startswith(("readme", "changelog", "contributing", "license")) or (
        name_lower == "agents.md"
    ):
        return FileCategory.DOCS

    # Test files (Python, Java, JS/TS conventions)
    if any(p in {"tests", "test", "__tests__"} for p in parts_lower):
        return FileCategory.TEST
    if "src/test/" in relative_path.lower():
        return FileCategory.TEST
    if (
        name_lower.startswith("test_")
        or name_lower.endswith(("_test.py", "test.java", "tests.java"))
        or ".test." in name_lower
        or ".spec." in name_lower
    ):
        return FileCategory.TEST

    # Config files
    if name_lower in CONFIG_FILENAMES or suffix in CONFIG_EXTENSIONS:
        return FileCategory.CONFIG

    # Source files
    if language in {
        Language.PYTHON,
        Language.JAVA,
        Language.JAVASCRIPT,
        Language.TYPESCRIPT,
        Language.SQL,
    }:
        return FileCategory.SOURCE

    return FileCategory.OTHER


def _load_ignore_spec(root: Path, filename: str) -> pathspec.PathSpec | None:
    """Load gitignore-style patterns from a file at repository root if present."""
    ignore_path = root / filename
    if not ignore_path.is_file():
        return None
    try:
        lines = ignore_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        logger.warning("Failed to read %s: %s", ignore_path, exc)
        return None
    return pathspec.PathSpec.from_lines("gitwildmatch", lines)


def _run_git(root: Path, args: list[str]) -> subprocess.CompletedProcess[str] | None:
    """Execute a git command safely, returning None if git is unavailable or fails."""
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    return proc


def _probe_git_repo(root: Path) -> tuple[bool, str | None, str | None, dict[str, str]]:
    """Return (is_git_repo, branch, commit, porcelain_status_map)."""
    inside = _run_git(root, ["rev-parse", "--is-inside-work-tree"])
    if inside is None or inside.stdout.strip().lower() != "true":
        return False, None, None, {}

    branch_proc = _run_git(root, ["rev-parse", "--abbrev-ref", "HEAD"])
    branch = branch_proc.stdout.strip() if branch_proc else None

    commit_proc = _run_git(root, ["rev-parse", "HEAD"])
    commit = commit_proc.stdout.strip() if commit_proc else None

    status_map: dict[str, str] = {}
    status_proc = _run_git(root, ["status", "--porcelain", "-z"])
    if status_proc and status_proc.stdout:
        entries = status_proc.stdout.split("\x00")
        idx = 0
        while idx < len(entries):
            entry = entries[idx]
            if len(entry) >= 4:
                code = entry[:2]
                rel = entry[3:].replace("\\", "/")
                status_map[rel] = code
                if code[0] in {"R", "C"} and idx + 1 < len(entries):
                    idx += 1
            idx += 1

    return True, branch, commit, status_map


def _git_ls_files(root: Path) -> list[str] | None:
    """List non-ignored tracked and untracked files using git ls-files."""
    proc = _run_git(root, ["ls-files", "-z", "--cached", "--others", "--exclude-standard"])
    if proc is None:
        return None
    raw_items = [item for item in proc.stdout.split("\x00") if item]
    return sorted({item.replace("\\", "/") for item in raw_items})


def _walk_filesystem(
    root: Path,
    gitignore_spec: pathspec.PathSpec | None,
) -> tuple[list[str], list[SkippedFile]]:
    """Walk filesystem recursively when git ls-files is not available."""
    discovered: list[str] = []
    skipped: list[SkippedFile] = []

    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = Path(dirpath).relative_to(root)
        kept_dirs: list[str] = []
        for dirname in sorted(dirnames):
            if dirname in DEFAULT_GENERATED_DIRS:
                continue
            rel_subdir = (rel_dir / dirname).as_posix() if rel_dir != Path(".") else dirname
            if gitignore_spec is not None and gitignore_spec.match_file(f"{rel_subdir}/"):
                skipped.append(
                    SkippedFile(
                        relative_path=f"{rel_subdir}/",
                        reason=SkipReason.IGNORED,
                        detail="matched .gitignore directory rule",
                    )
                )
                continue
            kept_dirs.append(dirname)
        dirnames[:] = kept_dirs

        for filename in sorted(filenames):
            rel_path = (rel_dir / filename).as_posix() if rel_dir != Path(".") else filename
            if gitignore_spec is not None and gitignore_spec.match_file(rel_path):
                skipped.append(
                    SkippedFile(
                        relative_path=rel_path,
                        reason=SkipReason.IGNORED,
                        detail="matched .gitignore",
                    )
                )
                continue
            discovered.append(rel_path)

    return discovered, skipped


class RepositoryScanner:
    """Scans a local directory into classified, safeguard-checked file metadata."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings()

    def scan(self, repo_root: Path | str) -> ScanResult:
        """Scan ``repo_root`` and return indexable files plus explicit skip records."""
        root = Path(repo_root).resolve()
        if not root.is_dir():
            raise FileNotFoundError(f"Repository path does not exist or is not a directory: {root}")

        gitignore_spec = (
            _load_ignore_spec(root, ".gitignore") if self.settings.respect_gitignore else None
        )
        agentignore_spec = (
            _load_ignore_spec(root, ".agentignore") if self.settings.respect_agentignore else None
        )

        is_git, branch, commit, git_status_map = _probe_git_repo(root)
        skipped: list[SkippedFile] = []

        candidates: list[str] | None = None
        discovery_method: str = "filesystem_walk"

        if is_git and self.settings.respect_gitignore:
            candidates = _git_ls_files(root)
            if candidates is not None:
                discovery_method = "git_ls_files"

        if candidates is None:
            candidates, walk_skipped = _walk_filesystem(root, gitignore_spec)
            skipped.extend(walk_skipped)
            discovery_method = "filesystem_walk"

        files: list[ScannedFile] = []
        for rel_path in candidates:
            posix_parts = PurePosixPath(rel_path).parts
            if any(part in DEFAULT_GENERATED_DIRS for part in posix_parts[:-1]):
                skipped.append(
                    SkippedFile(
                        relative_path=rel_path,
                        reason=SkipReason.GENERATED_DIR,
                        detail="inside excluded generated/build directory",
                    )
                )
                continue

            if PurePosixPath(rel_path).name.lower() in IGNORED_METADATA_FILENAMES:
                skipped.append(
                    SkippedFile(
                        relative_path=rel_path,
                        reason=SkipReason.IGNORED,
                        detail="build wrapper or IDE metadata file",
                    )
                )
                continue

            if agentignore_spec is not None and agentignore_spec.match_file(rel_path):
                skipped.append(
                    SkippedFile(
                        relative_path=rel_path,
                        reason=SkipReason.IGNORED,
                        detail="matched .agentignore",
                    )
                )
                continue

            sensitive_name_reason = check_sensitive_filename(rel_path)
            if sensitive_name_reason:
                logger.warning(
                    "Blocked sensitive filename %s (%s)", rel_path, sensitive_name_reason
                )
                skipped.append(
                    SkippedFile(
                        relative_path=rel_path,
                        reason=SkipReason.SENSITIVE_FILENAME,
                        detail=sensitive_name_reason,
                    )
                )
                continue

            if is_binary_extension(rel_path):
                skipped.append(
                    SkippedFile(
                        relative_path=rel_path,
                        reason=SkipReason.BINARY,
                        detail="binary extension",
                    )
                )
                continue

            abs_path = root / rel_path
            try:
                stat = abs_path.stat()
            except OSError as exc:
                skipped.append(
                    SkippedFile(
                        relative_path=rel_path,
                        reason=SkipReason.UNREADABLE,
                        detail=str(exc),
                    )
                )
                continue

            if not abs_path.is_file():
                continue

            if stat.st_size > self.settings.max_file_size_bytes:
                skipped.append(
                    SkippedFile(
                        relative_path=rel_path,
                        reason=SkipReason.TOO_LARGE,
                        detail=(
                            f"size {stat.st_size} exceeds limit "
                            f"{self.settings.max_file_size_bytes}"
                        ),
                    )
                )
                continue

            try:
                raw_bytes = abs_path.read_bytes()
            except OSError as exc:
                skipped.append(
                    SkippedFile(
                        relative_path=rel_path,
                        reason=SkipReason.UNREADABLE,
                        detail=str(exc),
                    )
                )
                continue

            if is_binary_bytes(raw_bytes[:8192]):
                skipped.append(
                    SkippedFile(
                        relative_path=rel_path,
                        reason=SkipReason.BINARY,
                        detail="binary byte content",
                    )
                )
                continue

            text = raw_bytes.decode("utf-8", errors="replace")
            sensitive_content_reason = check_sensitive_content(text)
            if sensitive_content_reason:
                logger.warning(
                    "Blocked file with sensitive content %s (%s)",
                    rel_path,
                    sensitive_content_reason,
                )
                skipped.append(
                    SkippedFile(
                        relative_path=rel_path,
                        reason=SkipReason.SENSITIVE_CONTENT,
                        detail=sensitive_content_reason,
                    )
                )
                continue

            sha256 = hashlib.sha256(raw_bytes).hexdigest()
            language = detect_language(rel_path)
            category = detect_category(rel_path, language)

            files.append(
                ScannedFile(
                    relative_path=rel_path,
                    absolute_path=abs_path,
                    language=language,
                    category=category,
                    size_bytes=stat.st_size,
                    sha256=sha256,
                    mtime_ns=stat.st_mtime_ns,
                    git_status=git_status_map.get(rel_path),
                )
            )

        repo_info = RepositoryInfo(
            root_path=root,
            name=root.name,
            is_git_repo=is_git,
            discovery_method=discovery_method,  # type: ignore[arg-type]
            git_branch=branch,
            git_commit=commit,
        )
        logger.info(
            "Scanned %s via %s: %d indexed, %d skipped",
            root,
            discovery_method,
            len(files),
            len(skipped),
        )
        return ScanResult(repository=repo_info, files=files, skipped=skipped)


def scan_repository(repo_root: Path | str, settings: Settings | None = None) -> ScanResult:
    """Convenience helper to scan a repository with optional Settings."""
    return RepositoryScanner(settings=settings).scan(repo_root)
