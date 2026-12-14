"""In-memory per-key token-bucket rate limiter (single-instance v1)."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Protocol


class RateLimiter(Protocol):
    """Protocol for per-key rate limiting (swappable with Redis in multi-node deployments)."""

    def check(self, key_id: str, *, bucket: str = "default") -> tuple[bool, int]:
        """Consume 1 token for ``(key_id, bucket)``; return ``(allowed, retry_after_s)``."""
        ...


@dataclass
class _BucketState:
    tokens: float
    last_refill: float


class InMemoryTokenBucketRateLimiter:
    """Thread-safe token-bucket rate limiter keyed by ``(key_id, bucket)``."""

    def __init__(
        self,
        *,
        default_rate_per_min: float = 120.0,
        default_burst: float = 30.0,
        ingest_rate_per_min: float = 10.0,
        ingest_burst: float = 5.0,
        run_rate_per_min: float = 30.0,
        run_burst: float = 10.0,
    ) -> None:
        self._limits: dict[str, tuple[float, float]] = {
            "default": (default_rate_per_min / 60.0, default_burst),
            "ingest": (ingest_rate_per_min / 60.0, ingest_burst),
            "run": (run_rate_per_min / 60.0, run_burst),
        }
        self._buckets: dict[tuple[str, str], _BucketState] = {}
        self._lock = threading.Lock()

    def check(self, key_id: str, *, bucket: str = "default") -> tuple[bool, int]:
        rate_per_s, capacity = self._limits.get(bucket, self._limits["default"])
        now = time.monotonic()
        with self._lock:
            k = (key_id, bucket)
            state = self._buckets.get(k)
            if state is None:
                state = _BucketState(tokens=capacity, last_refill=now)
                self._buckets[k] = state
            else:
                elapsed = max(0.0, now - state.last_refill)
                state.tokens = min(capacity, state.tokens + elapsed * rate_per_s)
                state.last_refill = now

            if state.tokens >= 1.0:
                state.tokens -= 1.0
                return True, 0

            needed = 1.0 - state.tokens
            retry_after = max(1, int(needed / max(rate_per_s, 1e-6)) + 1)
            return False, retry_after
