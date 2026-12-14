"""Path sandbox, sensitive-file blocking, and boundary-safe output truncation.

Centralizes filesystem safety checks for ToolRunner so individual read-only tools
cannot accidentally escape the repository root or expose secrets.
"""

from __future__ import annotations

from pathlib import Path

from app.context.tokens import TokenCounter
from app.repository.safeguards import (
    check_sensitive_content,
    check_sensitive_filename,
    is_binary_bytes,
    is_binary_extension,
    redact_sensitive_text,
)


class ToolSecurityError(ValueError):
    """Raised cleanly inside ToolRunner when a read violates sandbox or safeguard rules."""


def resolve_sandboxed_file(repo_root: Path, relative_or_subpath: str) -> tuple[Path, str]:
    """Resolve ``relative_or_subpath`` inside ``repo_root``, blocking traversal and escapes."""
    root = repo_root.resolve()
    raw = relative_or_subpath.strip().replace("\\", "/")
    if not raw or raw.startswith("/") or (len(raw) >= 2 and raw[1] == ":"):
        raise ToolSecurityError(f"blocked: absolute path '{relative_or_subpath}' is not allowed")

    candidate = root / raw
    try:
        resolved = candidate.resolve(strict=True)
    except OSError as exc:
        raise ToolSecurityError(f"file not found: '{relative_or_subpath}'") from exc

    try:
        rel_posix = resolved.relative_to(root).as_posix()
    except ValueError as exc:
        raise ToolSecurityError(
            f"blocked: path '{relative_or_subpath}' escapes repository root"
        ) from exc

    if ".repointel" in rel_posix.split("/"):
        raise ToolSecurityError(f"blocked: internal index path '{rel_posix}' is restricted")

    if not resolved.is_file():
        raise ToolSecurityError(f"not a regular file: '{rel_posix}'")

    name_reason = check_sensitive_filename(rel_posix)
    if name_reason:
        raise ToolSecurityError(f"blocked: sensitive file '{rel_posix}' ({name_reason})")

    if is_binary_extension(rel_posix):
        raise ToolSecurityError(f"blocked: binary file '{rel_posix}'")

    return resolved, rel_posix


def safe_read_lines(
    repo_root: Path,
    relative_path: str,
    start_line: int,
    end_line: int,
) -> tuple[str, int, int, str]:
    """Safely read 1-indexed inclusive lines from a sandboxed non-sensitive file."""
    resolved, rel_posix = resolve_sandboxed_file(repo_root, relative_path)
    raw_bytes = resolved.read_bytes()
    if is_binary_bytes(raw_bytes[:8192]):
        raise ToolSecurityError(f"blocked: binary content in '{rel_posix}'")

    text = raw_bytes.decode("utf-8", errors="replace")
    if check_sensitive_content(text):
        raise ToolSecurityError(f"blocked: sensitive content detected in '{rel_posix}'")

    lines = text.splitlines()
    if not lines:
        return rel_posix, 1, 1, ""

    s = max(1, start_line)
    e = min(len(lines), max(s, end_line))
    content = redact_sensitive_text("\n".join(lines[s - 1 : e]))
    return rel_posix, s, e, content


def truncate_text_by_lines(
    text: str,
    counter: TokenCounter,
    max_lines: int,
    max_tokens: int,
) -> tuple[str, bool]:
    """Truncate text only at complete line boundaries to stay within line and token caps."""
    if not text:
        return "", False
    lines = text.splitlines()
    if len(lines) <= max_lines and counter.count(text) <= max_tokens:
        return text, False

    kept: list[str] = []
    used_tokens = 0
    for idx, line in enumerate(lines):
        if idx >= max_lines:
            break
        tok = counter.count(line + "\n")
        if kept and used_tokens + tok > max_tokens:
            break
        kept.append(line)
        used_tokens += tok

    return "\n".join(kept), True
