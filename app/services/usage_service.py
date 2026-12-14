"""Token and cost usage aggregation service."""

from __future__ import annotations

from typing import Any

from app.infra.runs_db import RunStore


class UsageService:
    """Provides caller-scoped or admin-global token and cost summaries."""

    def __init__(self, run_store: RunStore) -> None:
        self.run_store = run_store

    def get_usage(self, *, owner_id: str, is_admin: bool) -> dict[str, Any]:
        return self.run_store.get_usage_summary(owner_id=None if is_admin else owner_id)
