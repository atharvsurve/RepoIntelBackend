"""Safe ZIP extraction blocking zip-slip, symlinks, drive letters, and zip bombs."""

from __future__ import annotations

import stat
import zipfile
from pathlib import Path, PurePosixPath


class ArchiveSecurityError(ValueError):
    """Raised when a ZIP archive violates path, symlink, count, or ratio limits."""


def _validate_entry_name(raw_name: str) -> PurePosixPath:
    norm = raw_name.replace("\\", "/")
    if not norm or norm.startswith("/") or (len(norm) >= 2 and norm[1] == ":"):
        raise ArchiveSecurityError(f"Blocked absolute/drive path in ZIP: '{raw_name}'")
    parts = [p for p in norm.split("/") if p and p != "."]
    if any(p == ".." for p in parts):
        raise ArchiveSecurityError(f"Blocked path traversal in ZIP: '{raw_name}'")
    return PurePosixPath(*parts)


def safe_extract_zip(
    zip_path: Path,
    dest_dir: Path,
    *,
    max_files: int = 5000,
    max_uncompressed_bytes: int = 100 * 1024 * 1024,
    max_ratio: float = 100.0,
) -> int:
    """Extract ``zip_path`` into ``dest_dir`` safely; return extracted file count."""
    dest_resolved = dest_dir.resolve()
    dest_resolved.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(zip_path, "r") as zf:
        infos = zf.infolist()
        file_infos = [i for i in infos if not i.is_dir()]
        if len(file_infos) > max_files:
            raise ArchiveSecurityError(
                f"ZIP contains {len(file_infos)} files (max {max_files})."
            )

        parsed_paths: list[tuple[zipfile.ZipInfo, PurePosixPath]] = []
        total_uncompressed = 0

        for info in infos:
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise ArchiveSecurityError(f"Blocked symlink in ZIP: '{info.filename}'")
            if stat.S_IFMT(mode) != 0 and not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
                raise ArchiveSecurityError(f"Blocked special file in ZIP: '{info.filename}'")

            rel = _validate_entry_name(info.filename)
            if info.is_dir():
                continue

            total_uncompressed += info.file_size
            if total_uncompressed > max_uncompressed_bytes:
                raise ArchiveSecurityError("ZIP uncompressed size exceeds limit.")
            comp = max(1, info.compress_size)
            if (info.file_size / comp) > max_ratio and info.file_size > 1024 * 1024:
                raise ArchiveSecurityError(
                    f"Blocked potential zip bomb in '{info.filename}' (ratio > {max_ratio})."
                )
            parsed_paths.append((info, rel))

        # Strip a single common top-level directory if every file shares it
        strip_prefix: str | None = None
        if parsed_paths and all(len(p.parts) >= 2 for _, p in parsed_paths):
            first_parts = {p.parts[0] for _, p in parsed_paths}
            if len(first_parts) == 1:
                strip_prefix = next(iter(first_parts))

        extracted = 0
        for info, rel in parsed_paths:
            parts = rel.parts[1:] if (strip_prefix and rel.parts[0] == strip_prefix) else rel.parts
            if not parts:
                continue
            target = (dest_resolved / Path(*parts)).resolve()
            try:
                target.relative_to(dest_resolved)
            except ValueError as exc:
                raise ArchiveSecurityError(
                    f"Blocked path escape for ZIP entry '{info.filename}'."
                ) from exc
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, target.open("wb") as dst:
                while chunk := src.read(65536):
                    dst.write(chunk)
            extracted += 1

    return extracted
