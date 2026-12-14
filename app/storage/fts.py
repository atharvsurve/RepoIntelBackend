"""Identifier-splitting utilities and FTS5 query normalization."""

from __future__ import annotations

import re

_CAMEL_BOUNDARY_1 = re.compile(r"([a-z0-9])([A-Z])")
_CAMEL_BOUNDARY_2 = re.compile(r"([A-Z]+)([A-Z][a-z])")
_NON_ALNUM = re.compile(r"[^A-Za-z0-9]+")


def split_identifier(text: str) -> str:
    """Split camelCase, PascalCase, snake_case, and path delimiters into space-separated words.

    Example:
        ``BookingService.createBooking`` -> ``booking service create booking``
    """
    if not text:
        return ""
    step1 = _CAMEL_BOUNDARY_2.sub(r"\1 \2", text)
    step2 = _CAMEL_BOUNDARY_1.sub(r"\1 \2", step1)
    tokens = [tok.lower() for tok in _NON_ALNUM.split(step2) if tok]
    return " ".join(tokens)


def build_fts_query(raw_query: str) -> str:
    """Convert a free-text or identifier query into a safe FTS5 MATCH expression.

    Preserves raw tokens and adds split-identifier tokens with OR semantics so
    queries like ``Where is booking created?`` or ``createBooking`` match cleanly.
    """
    if not raw_query.strip():
        return ""

    # Drop tiny English stop words while keeping code identifiers
    stop_words = {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "do",
        "does",
        "for",
        "from",
        "how",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "that",
        "the",
        "this",
        "to",
        "was",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "with",
    }

    raw_words = [w for w in re.findall(r"[A-Za-z0-9_]+", raw_query) if w]
    terms: list[str] = []
    seen: set[str] = set()

    for word in raw_words:
        lowered = word.lower()
        if lowered in stop_words and len(raw_words) > 1:
            continue
        if lowered not in seen:
            seen.add(lowered)
            terms.append(f'"{lowered}"')

        split_parts = split_identifier(word).split()
        for part in split_parts:
            if part in stop_words and len(split_parts) > 1:
                continue
            if part not in seen:
                seen.add(part)
                terms.append(f'"{part}"')

    if not terms:
        # Fallback if every token was a stop word
        for word in raw_words:
            lowered = word.lower()
            if lowered not in seen:
                seen.add(lowered)
                terms.append(f'"{lowered}"')

    return " OR ".join(terms)
