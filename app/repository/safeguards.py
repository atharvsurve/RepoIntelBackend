"""Binary detection and mandatory sensitive-file safeguards."""

from __future__ import annotations

import re
from pathlib import PurePosixPath

BINARY_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".bmp",
        ".webp",
        ".ico",
        ".svgz",
        ".pdf",
        ".zip",
        ".tar",
        ".gz",
        ".tgz",
        ".bz2",
        ".xz",
        ".7z",
        ".rar",
        ".jar",
        ".war",
        ".ear",
        ".class",
        ".pyc",
        ".pyo",
        ".pyd",
        ".so",
        ".dll",
        ".dylib",
        ".exe",
        ".bin",
        ".dat",
        ".db",
        ".sqlite",
        ".sqlite3",
        ".faiss",
        ".onnx",
        ".safetensors",
        ".pt",
        ".pth",
        ".whl",
        ".woff",
        ".woff2",
        ".ttf",
        ".otf",
        ".eot",
        ".mp3",
        ".mp4",
        ".wav",
        ".avi",
        ".mov",
    }
)

SENSITIVE_EXACT_NAMES: frozenset[str] = frozenset(
    {
        ".env",
        ".netrc",
        ".pypirc",
        ".npmrc",
        ".htpasswd",
        ".dockercfg",
        "id_rsa",
        "id_dsa",
        "id_ecdsa",
        "id_ed25519",
        "credentials",
        "secrets",
    }
)

SENSITIVE_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".pem",
        ".key",
        ".p12",
        ".pfx",
        ".jks",
        ".keystore",
        ".ppk",
        ".kdbx",
    }
)

_SENSITIVE_NAME_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^\.env(\..+)?$", re.IGNORECASE),
    re.compile(r"^id_(rsa|dsa|ecdsa|ed25519)(\..+)?$", re.IGNORECASE),
    re.compile(r"^service[-_]?account.*\.json$", re.IGNORECASE),
    re.compile(r"^(?:.*[-_.])?(credentials?|secrets?)(?:\.[^.]+)?$", re.IGNORECASE),
)

# Code extensions where words like "credentials" in module names are normal source files;
# content safeguards still inspect every file regardless of extension.
_CODE_OR_DOC_EXTENSIONS: frozenset[str] = frozenset(
    {".py", ".pyi", ".java", ".js", ".jsx", ".ts", ".tsx", ".md", ".rst", ".sql"}
)

_SENSITIVE_CONTENT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "private_key_header",
        re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY-----"),
    ),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
    ("github_fine_grained_pat", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("openai_or_anthropic_key", re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[0-9A-Za-z\-]{10,}\b")),
    ("gitlab_pat", re.compile(r"\bglpat-[0-9A-Za-z\-_]{20,}\b")),
    (
        "inline_credential_literal",
        re.compile(
            r"""(?i)\b(?:api_key|apikey|secret_key|private_key|auth_token|access_token)\b"""
            r"""\s*[:=]\s*["'][A-Za-z0-9+/=_\-]{20,}["']"""
        ),
    ),
)


def is_binary_extension(relative_path: str) -> bool:
    """Return True if the file extension is a known binary format."""
    suffix = PurePosixPath(relative_path).suffix.lower()
    return suffix in BINARY_EXTENSIONS


def is_binary_bytes(sample: bytes) -> bool:
    """Detect whether raw bytes represent binary (non-text) data."""
    if not sample:
        return False
    if b"\x00" in sample:
        return True

    # Trim up to 3 trailing UTF-8 continuation bytes if sample was sliced mid-codepoint.
    trimmed = sample
    for _ in range(3):
        try:
            trimmed.decode("utf-8")
            return False
        except UnicodeDecodeError:
            if not trimmed:
                break
            trimmed = trimmed[:-1]

    return True


def check_sensitive_filename(relative_path: str) -> str | None:
    """Return a non-empty reason if the file path/name indicates sensitive material."""
    posix = PurePosixPath(relative_path)
    name = posix.name
    lower_name = name.lower()
    suffix = posix.suffix.lower()

    if lower_name in SENSITIVE_EXACT_NAMES:
        return f"matched sensitive filename '{name}'"

    if suffix in SENSITIVE_EXTENSIONS:
        return f"matched sensitive key/certificate extension '{suffix}'"

    if re.match(r"^\.env(\..+)?$", lower_name):
        return f"matched dotenv pattern '{name}'"

    if re.match(r"^id_(rsa|dsa|ecdsa|ed25519)(\..+)?$", lower_name):
        return f"matched SSH key filename '{name}'"

    if suffix not in _CODE_OR_DOC_EXTENSIONS:
        for pattern in _SENSITIVE_NAME_PATTERNS[2:]:
            if pattern.match(lower_name):
                return f"matched sensitive filename pattern '{name}'"

    return None


def check_sensitive_content(text: str) -> str | None:
    """Return a non-empty reason if text contains private keys or API key patterns.

    Never returns the matched secret itself so logs and metadata stay safe.
    """
    for label, pattern in _SENSITIVE_CONTENT_PATTERNS:
        if pattern.search(text):
            return f"matched sensitive content pattern '{label}'"
    return None


def redact_sensitive_text(text: str) -> str:
    """Redact private keys and known API token patterns before logging or output."""
    redacted = text
    for label, pattern in _SENSITIVE_CONTENT_PATTERNS:
        redacted = pattern.sub(f"[REDACTED:{label}]", redacted)
    return redacted
