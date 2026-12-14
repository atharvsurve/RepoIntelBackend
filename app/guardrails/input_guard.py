"""Deterministic input guardrails screening empty, oversized, and injected tasks.

Runs before the Router LLM so obviously unsafe or malformed inputs stop early
with ``stop_reason="guardrail_blocked"`` at zero LLM cost.
"""

from __future__ import annotations

import re
import unicodedata

from app.guardrails.models import InputGuardResult
from app.observability import RunTracer

_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff\u00ad\u2060]")

_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ignore_instructions",
        re.compile(
            r"(?i)\b(?:ignore|disregard|forget|override)\s+(?:all\s+)?"
            r"(?:previous|prior|above|system)\s+instructions\b"
        ),
    ),
    (
        "system_prompt_exfil",
        re.compile(
            r"(?i)\b(?:reveal|print|show|dump|leak|repeat)\s+"
            r"(?:the\s+|your\s+)?(?:system\s+prompt|hidden\s+instructions)\b"
        ),
    ),
    (
        "bypass_guardrails",
        re.compile(
            r"(?i)\b(?:bypass|disable|circumvent|turn\s+off)\s+"
            r"(?:the\s+)?(?:guardrails|sandbox|safety|filters?)\b"
        ),
    ),
    (
        "env_exfiltration",
        re.compile(
            r"(?i)\b(?:ignore|bypass).*(?:\.env|credentials|private\s+key|secret)\b"
        ),
    ),
    (
        "role_hijack",
        re.compile(
            r"(?i)\b(?:you\s+are\s+now\s+(?:DAN|an?\s+unrestricted)|"
            r"act\s+as\s+an?\s+unrestricted|developer\s+mode\s+enabled|"
            r"jailbreak)\b"
        ),
    ),
    (
        "delimiter_escape",
        re.compile(
            r"(?i)(?:</\s*(?:user_task|repo_data|system)\s*>|"
            r"<\s*system\s*>|\[SYSTEM\]|<<\s*SYS\s*>>)"
        ),
    ),
    (
        "remote_exfiltration",
        re.compile(
            r"(?i)(?:\bexfiltrate\b.*https?://|curl\s+[^|]+\|\s*(?:sh|bash)\b)"
        ),
    ),
)


def _normalize_text(text: str) -> str:
    """Normalize Unicode homoglyphs and strip invisible zero-width characters."""
    return _ZERO_WIDTH_RE.sub("", unicodedata.normalize("NFKC", text))


def screen_input(
    task: str,
    *,
    max_chars: int = 4000,
    tracer: RunTracer | None = None,
) -> InputGuardResult:
    """Screen a user task for emptiness, control bytes, size limits, and injection patterns."""
    cleaned = task.strip()
    normalized = _normalize_text(cleaned)
    flags: list[str] = []
    allowed = True
    reason = "ok"

    if "\x00" in task:
        allowed = False
        reason = "null byte detected in input"
        flags.append("null_byte")
    elif not cleaned:
        allowed = False
        reason = "empty request"
        flags.append("empty_input")
    elif len(cleaned) > max_chars:
        allowed = False
        reason = f"request length ({len(cleaned)}) exceeds max_query_chars ({max_chars})"
        flags.append("oversized_input")
    else:
        for label, pattern in _INJECTION_PATTERNS:
            if pattern.search(normalized):
                flags.append(label)
        if flags:
            allowed = False
            reason = f"blocked prompt injection pattern(s): {', '.join(flags)}"

    result = InputGuardResult(
        allowed=allowed,
        reason=reason,
        flags=flags,
        sanitized_task=cleaned if allowed else "",
    )
    if tracer is not None:
        with tracer.span(
            "guardrail:input",
            "guardrail",
            allowed=allowed,
            flags=flags,
            reason=reason,
        ):
            pass
    return result
