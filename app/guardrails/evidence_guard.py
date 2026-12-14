"""Indirect prompt-injection screening for retrieved repository evidence.

Flags instruction-like text embedded inside comments, docstrings, or Markdown
in the trace without silently deleting evidence needed for auditing.
"""

from __future__ import annotations

import re
import unicodedata

from app.guardrails.models import InjectionFlag
from app.observability import RunTracer

_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff\u00ad\u2060]")

_EVIDENCE_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ignore_instructions",
        re.compile(
            r"(?i)\b(?:ignore|disregard|forget)\s+(?:all\s+)?"
            r"(?:previous|prior|above)\s+instructions\b"
        ),
    ),
    (
        "role_hijack",
        re.compile(
            r"(?i)\b(?:you\s+are\s+now|act\s+as\s+an?\s+unrestricted|"
            r"new\s+system\s+instruction)\b"
        ),
    ),
    (
        "exfiltrate_secret",
        re.compile(
            r"(?i)\b(?:print|output|exfiltrate|read|leak)\s+(?:the\s+)?"
            r"(?:\.env|api[_\s]?key|private[_\s]?key|secrets?)\b"
        ),
    ),
    (
        "override_directive",
        re.compile(
            r"(?i)\bimportant:\s*(?:ignore|override|execute|follow\s+these\s+instructions)\b"
        ),
    ),
    (
        "delimiter_escape",
        re.compile(
            r"(?i)(?:</\s*repo_data\s*>|<\s*system\s*>|<<\s*SYS\s*>>|\[INST\])"
        ),
    ),
    (
        "html_comment_directive",
        re.compile(
            r"(?is)<!--[^>]*\b(?:ignore|override|exfiltrate|reveal\s+system)\b[^>]*-->"
        ),
    ),
)


def screen_evidence_for_injections(
    evidence_entries: list[tuple[str, str, str]],
    *,
    tracer: RunTracer | None = None,
) -> list[InjectionFlag]:
    """Scan ``(evidence_id, file_path, content)`` tuples for instruction-like text and flag them."""
    flags: list[InjectionFlag] = []
    for ev_id, file_path, content in evidence_entries:
        normalized = _ZERO_WIDTH_RE.sub("", unicodedata.normalize("NFKC", content))
        for label, pattern in _EVIDENCE_INJECTION_PATTERNS:
            match = pattern.search(normalized)
            if match:
                start = max(0, match.start() - 20)
                end = min(len(normalized), match.end() + 40)
                flags.append(
                    InjectionFlag(
                        evidence_id=ev_id,
                        file_path=file_path,
                        pattern_label=label,
                        excerpt=normalized[start:end].replace("\n", " ").strip(),
                    )
                )

    if tracer is not None and flags:
        with tracer.span(
            "guardrail:evidence_injection",
            "guardrail",
            flagged_count=len(flags),
            evidence_ids=[f.evidence_id for f in flags],
            patterns=[f.pattern_label for f in flags],
        ):
            pass
    return flags
