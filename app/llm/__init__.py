"""Provider-agnostic LLM client layer with retries, structured repair, and cassettes."""

from app.llm.cache import LLMResponseCache, compute_request_hash
from app.llm.cassette import RecordReplayClient
from app.llm.client import LLMClient, estimate_cost_usd
from app.llm.errors import (
    LLMBudgetExceeded,
    LLMError,
    LLMInvalidOutput,
    LLMRateLimit,
    LLMTimeout,
    LLMUnavailable,
)
from app.llm.fake import FakeLLM
from app.llm.gemini import GeminiClient
from app.llm.models import LLMMessage, LLMResponse, TokenUsage
from app.llm.ollama import OllamaClient
from app.llm.openrouter import OpenRouterClient

__all__ = [
    "FakeLLM",
    "GeminiClient",
    "LLMBudgetExceeded",
    "LLMClient",
    "LLMError",
    "LLMInvalidOutput",
    "LLMMessage",
    "LLMRateLimit",
    "LLMResponse",
    "LLMResponseCache",
    "LLMTimeout",
    "LLMUnavailable",
    "OllamaClient",
    "OpenRouterClient",
    "RecordReplayClient",
    "TokenUsage",
    "compute_request_hash",
    "estimate_cost_usd",
]
