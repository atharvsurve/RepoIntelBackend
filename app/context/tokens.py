"""Token counting via tiktoken (when cached) with offline deterministic fallback."""

from __future__ import annotations

import re

from app.logging_config import get_logger

logger = get_logger("context.tokens")


class TokenCounter:
    """Counts tokens using ``tiktoken`` or an offline heuristic fallback."""

    def __init__(self, encoding_name: str = "cl100k_base") -> None:
        self.encoding_name = encoding_name
        self._encoding: object | None = None
        self._tiktoken_failed = False
        self.using_fallback = False

    def _get_encoding(self) -> object | None:
        if self._encoding is not None:
            return self._encoding
        if self._tiktoken_failed:
            return None
        try:
            import tiktoken

            self._encoding = tiktoken.get_encoding(self.encoding_name)
            return self._encoding
        except Exception as exc:  # noqa: BLE001
            self._tiktoken_failed = True
            self.using_fallback = True
            logger.info(
                "tiktoken encoding '%s' unavailable offline (%s); using heuristic token estimator",
                self.encoding_name,
                exc,
            )
            return None

    def count(self, text: str) -> int:
        """Return token count for ``text``."""
        if not text:
            return 0
        enc = self._get_encoding()
        if enc is not None:
            return len(enc.encode(text))  # type: ignore[attr-defined]
        # Offline fallback: count identifier/word pieces + punctuation (~3.5 chars/token)
        pieces = re.findall(r"[A-Za-z0-9_]+|[^\sA-Za-z0-9_]", text)
        return max(len(pieces), (len(text) + 3) // 4)

    def truncate_to_tokens(self, text: str, max_tokens: int) -> str:
        """Trim plain text (such as AGENTS.md) at line boundaries to fit ``max_tokens``."""
        if max_tokens <= 0 or not text:
            return ""
        if self.count(text) <= max_tokens:
            return text
        kept: list[str] = []
        used = 0
        for line in text.splitlines():
            t = self.count(line + "\n")
            if used + t > max_tokens:
                break
            kept.append(line)
            used += t
        return "\n".join(kept)
