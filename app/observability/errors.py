"""Centralized error classification for spans, structured logs, and Prometheus."""

from __future__ import annotations

import sqlite3
from enum import StrEnum


class ErrorCategory(StrEnum):
    """Canonical error categories across API, agents, retrieval, LLM, and indexing."""

    LLM_TIMEOUT = "LLM_TIMEOUT"
    LLM_RATE_LIMIT = "LLM_RATE_LIMIT"
    LLM_INVALID_RESPONSE = "LLM_INVALID_RESPONSE"
    LLM_PROVIDER_ERROR = "LLM_PROVIDER_ERROR"
    RETRIEVAL_FAILURE = "RETRIEVAL_FAILURE"
    EMPTY_RETRIEVAL = "EMPTY_RETRIEVAL"
    DATABASE_ERROR = "DATABASE_ERROR"
    AUTHENTICATION_FAILURE = "AUTHENTICATION_FAILURE"
    AUTHORIZATION_FAILURE = "AUTHORIZATION_FAILURE"
    REPOSITORY_INDEXING_FAILURE = "REPOSITORY_INDEXING_FAILURE"
    PARSING_FAILURE = "PARSING_FAILURE"
    EMBEDDING_FAILURE = "EMBEDDING_FAILURE"
    VECTOR_STORE_FAILURE = "VECTOR_STORE_FAILURE"
    TOOL_EXECUTION_FAILURE = "TOOL_EXECUTION_FAILURE"
    GROUNDING_FAILURE = "GROUNDING_FAILURE"
    CONTEXT_ASSEMBLY_FAILURE = "CONTEXT_ASSEMBLY_FAILURE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


def classify_exception(exc: BaseException) -> ErrorCategory:
    """Map an arbitrary exception to a stable ``ErrorCategory`` without hiding its type."""
    name = type(exc).__name__
    msg = str(exc).lower()

    if name == "LLMTimeout":
        return ErrorCategory.LLM_TIMEOUT
    if name == "LLMRateLimit":
        return ErrorCategory.LLM_RATE_LIMIT
    if name == "LLMInvalidOutput":
        return ErrorCategory.LLM_INVALID_RESPONSE
    if name in {"LLMUnavailable", "LLMError", "LLMBudgetExceeded"}:
        return ErrorCategory.LLM_PROVIDER_ERROR
    if name == "UnauthorizedError" or "jwt" in name.lower():
        return ErrorCategory.AUTHENTICATION_FAILURE
    if name in {"ForbiddenError", "ServiceForbiddenError"}:
        return ErrorCategory.AUTHORIZATION_FAILURE
    if name in {"ToolSecurityError", "ToolError"}:
        return ErrorCategory.TOOL_EXECUTION_FAILURE
    if isinstance(exc, sqlite3.Error):
        return ErrorCategory.DATABASE_ERROR
    if "pinecone" in msg or "faiss" in msg or "vector" in msg:
        return ErrorCategory.VECTOR_STORE_FAILURE
    if "embed" in msg:
        return ErrorCategory.EMBEDDING_FAILURE
    if "parse" in msg or "tree_sitter" in msg:
        return ErrorCategory.PARSING_FAILURE
    if "retriev" in msg:
        return ErrorCategory.RETRIEVAL_FAILURE
    return ErrorCategory.INTERNAL_ERROR
