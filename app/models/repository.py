"""Domain models for repository scanning and file metadata."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field


class Language(StrEnum):
    """Supported source and configuration languages."""

    PYTHON = "python"
    JAVA = "java"
    JAVASCRIPT = "javascript"
    TYPESCRIPT = "typescript"
    JSON = "json"
    YAML = "yaml"
    XML = "xml"
    MARKDOWN = "markdown"
    SQL = "sql"
    OTHER = "other"


class FileCategory(StrEnum):
    """High-level role of a file inside a repository."""

    SOURCE = "source"
    TEST = "test"
    CONFIG = "config"
    DOCS = "docs"
    OTHER = "other"


class SkipReason(StrEnum):
    """Reason a discovered file was excluded from indexing."""

    IGNORED = "ignored"
    GENERATED_DIR = "generated_dir"
    BINARY = "binary"
    TOO_LARGE = "too_large"
    SENSITIVE_FILENAME = "sensitive_filename"
    SENSITIVE_CONTENT = "sensitive_content"
    UNREADABLE = "unreadable"


class ScannedFile(BaseModel):
    """Metadata for a single non-sensitive, indexable repository file."""

    relative_path: str = Field(description="POSIX-style path relative to repository root.")
    absolute_path: Path
    language: Language
    category: FileCategory
    size_bytes: int = Field(ge=0)
    sha256: str
    mtime_ns: int = Field(ge=0)
    git_status: str | None = Field(
        default=None,
        description="Two-character git porcelain status if available (e.g. 'M ', '??').",
    )


class SkippedFile(BaseModel):
    """Record of an excluded file without exposing sensitive content."""

    relative_path: str
    reason: SkipReason
    detail: str = ""


class RepositoryInfo(BaseModel):
    """Metadata describing the scanned repository root."""

    root_path: Path
    name: str
    is_git_repo: bool
    discovery_method: Literal["git_ls_files", "filesystem_walk"]
    git_branch: str | None = None
    git_commit: str | None = None


class ScanResult(BaseModel):
    """Output of scanning a repository."""

    repository: RepositoryInfo
    files: list[ScannedFile] = Field(default_factory=list)
    skipped: list[SkippedFile] = Field(default_factory=list)
