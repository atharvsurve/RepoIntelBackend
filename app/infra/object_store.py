"""Private object storage abstraction for repository archives and index snapshots."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol


class ObjectStore(Protocol):
    """Tenant-isolated object storage interface for archives and index snapshots."""

    def put_bytes(self, key: str, data: bytes) -> str:
        """Persist ``data`` under ``key`` and return its storage URI."""
        ...

    def get_bytes(self, key: str) -> bytes:
        """Read bytes stored at ``key``."""
        ...

    def delete_prefix(self, prefix: str) -> int:
        """Delete all objects under ``prefix`` (used on repository deletion)."""
        ...


class LocalObjectStore:
    """Sandboxed local filesystem implementation of ``ObjectStore``."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> Path:
        clean = key.lstrip("/").replace("\\", "/")
        if ".." in Path(clean).parts:
            raise ValueError("Invalid object key traversal.")
        target = (self.root / clean).resolve()
        if self.root not in target.parents and target != self.root:
            raise ValueError("Object key escapes storage root.")
        return target

    def put_bytes(self, key: str, data: bytes) -> str:
        dest = self._resolve(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return str(dest)

    def get_bytes(self, key: str) -> bytes:
        return self._resolve(key).read_bytes()

    def delete_prefix(self, prefix: str) -> int:
        target = self._resolve(prefix)
        if not target.exists():
            return 0
        count = 0
        if target.is_file():
            target.unlink()
            return 1
        for p in sorted(target.rglob("*"), reverse=True):
            if p.is_file():
                p.unlink()
                count += 1
            elif p.is_dir():
                p.rmdir()
        if target.exists():
            target.rmdir()
        return count
