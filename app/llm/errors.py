"""Typed LLM error hierarchy for retry, fallback, and observability handling.

Separates transient errors (timeout, rate limit) from permanent or structural failures
so callers retry only where recovery is realistic.
"""

from __future__ import annotations


class LLMError(Exception):
    """Base error raised by all LLM clients and structured output helpers."""


class LLMTimeout(LLMError):
    """Raised when an LLM provider request exceeds its configured timeout."""


class LLMRateLimit(LLMError):
    """Raised when an LLM provider throttles requests (HTTP 429 or quota limit)."""


class LLMInvalidOutput(LLMError):
    """Raised when structured output fails Pydantic validation even after one repair prompt."""


class LLMUnavailable(LLMError):
    """Raised when the configured LLM backend is unreachable, unconfigured, or disallowed."""


class LLMBudgetExceeded(LLMError):
    """Raised when a run exceeds its configured token or cost cap."""
