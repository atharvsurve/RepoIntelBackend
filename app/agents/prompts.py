"""Prompt file loader with version-header parsing and SHA-256 hashing.

Every agent prompt lives in ``app/agents/prompts/<name>.md`` so prompt versions
and content hashes are recorded deterministically in observability spans.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
_HEADER_RE = re.compile(r"^#\s*prompt:\s*([A-Za-z0-9_\-]+)\s*\|\s*version:\s*([^\s]+)")


@dataclass(frozen=True)
class LoadedPrompt:
    """Prompt body paired with its parsed name, version, and SHA-256 prefix."""

    name: str
    version: str
    version_hash: str
    text: str

    @property
    def trace_tag(self) -> str:
        """Return compact ``version@hash`` string for logs and RunState."""
        return f"{self.version}@{self.version_hash}"


def load_prompt(name: str) -> LoadedPrompt:
    """Load ``app/agents/prompts/<name>.md``, parse header, and compute content hash."""
    path = PROMPTS_DIR / f"{name}.md"
    raw = path.read_text(encoding="utf-8").strip()
    first_line = raw.splitlines()[0] if raw else ""
    match = _HEADER_RE.match(first_line)
    parsed_name = match.group(1) if match else name
    version = match.group(2) if match else "0.0"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]
    return LoadedPrompt(name=parsed_name, version=version, version_hash=digest, text=raw)
