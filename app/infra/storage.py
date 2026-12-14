"""Isolated per-repository workspace layout on disk.

Each repository lives under ``<storage_root>/workspaces/{repository_id}/`` with
``source/``, ``index.db``, ``faiss/``, ``checkpoints.db``, ``traces/``, and
``metadata.json`` so deleting a repository cleanly removes everything.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.config import Settings


@dataclass(frozen=True)
class WorkspacePaths:
    """Resolved paths inside one repository's isolated workspace."""

    root: Path
    source: Path
    index_db: Path
    faiss_dir: Path
    faiss_file: Path
    checkpoints_db: Path
    traces_dir: Path
    metadata_json: Path


def _handle_remove_readonly(func: Callable[[str], None], path: str, _exc: Any) -> None:
    """Clear read-only attributes (e.g. Windows .git pack files) before deleting."""
    os.chmod(path, stat.S_IWRITE)
    func(path)


class WorkspaceStorage:
    """Manages isolated per-repository directories under ``settings.storage_root``."""

    def __init__(self, storage_root: Path) -> None:
        self.storage_root = storage_root.resolve()
        self.workspaces_dir = self.storage_root / "workspaces"
        self.workspaces_dir.mkdir(parents=True, exist_ok=True)

    def paths(self, repository_id: str) -> WorkspacePaths:
        """Return resolved paths for ``repository_id`` (validating no traversal)."""
        clean = repository_id.strip()
        if not clean or "/" in clean or "\\" in clean or ".." in clean:
            raise ValueError(f"Invalid repository_id '{repository_id}'.")
        root = (self.workspaces_dir / clean).resolve()
        root.relative_to(self.workspaces_dir)
        return WorkspacePaths(
            root=root,
            source=root / "source",
            index_db=root / "index.db",
            faiss_dir=root / "faiss",
            faiss_file=root / "faiss" / "vectors.faiss",
            checkpoints_db=root / "checkpoints.db",
            traces_dir=root / "traces",
            metadata_json=root / "metadata.json",
        )

    def ensure_workspace(self, repository_id: str) -> WorkspacePaths:
        """Create the workspace directory structure and return its paths."""
        wp = self.paths(repository_id)
        wp.root.mkdir(parents=True, exist_ok=True)
        wp.source.mkdir(parents=True, exist_ok=True)
        wp.faiss_dir.mkdir(parents=True, exist_ok=True)
        wp.traces_dir.mkdir(parents=True, exist_ok=True)
        return wp

    def repo_settings(self, base: Settings, repository_id: str) -> Settings:
        """Return a Settings copy pointing engine storage at this workspace."""
        wp = self.paths(repository_id)
        return base.model_copy(
            update={
                "data_dir": wp.root,
                "db_filename": "index.db",
                "faiss_filename": "faiss/vectors.faiss",
                "trace_subdir": "traces",
                "pinecone_namespace": f"repo-{repository_id}",
            }
        )

    def write_metadata(self, repository_id: str, meta: dict[str, Any]) -> None:
        """Persist workspace metadata.json."""
        wp = self.ensure_workspace(repository_id)
        wp.metadata_json.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    def delete_workspace(self, repository_id: str) -> None:
        """Delete the entire workspace directory tree if it exists."""
        wp = self.paths(repository_id)
        if wp.root.exists():
            shutil.rmtree(wp.root, onerror=_handle_remove_readonly)

    @staticmethod
    def dir_size_bytes(path: Path) -> int:
        """Compute total byte size of all regular files under ``path``."""
        if not path.exists():
            return 0
        total = 0
        for p in path.rglob("*"):
            try:
                if p.is_file() and not p.is_symlink():
                    total += p.stat().st_size
            except OSError:
                continue
        return total
