"""Pagination query parameters and envelope builder."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypeVar

from fastapi import Query

from app.api.schemas.common import PaginatedResponse

T = TypeVar("T")


@dataclass(frozen=True)
class PaginationParams:
    """Validated limit/offset query parameters."""

    limit: int
    offset: int


def get_pagination(
    limit: int = Query(default=50, ge=1, le=200, description="Max items per page (1-200)."),
    offset: int = Query(default=0, ge=0, description="Zero-based offset."),
) -> PaginationParams:
    """FastAPI dependency returning validated pagination parameters."""
    return PaginationParams(limit=limit, offset=offset)


def paginate(items: list[T], total: int, params: PaginationParams) -> PaginatedResponse[T]:
    """Wrap a slice of items in a ``PaginatedResponse``."""
    return PaginatedResponse(
        items=items,
        total=total,
        limit=params.limit,
        offset=params.offset,
    )
