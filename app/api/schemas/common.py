"""Shared API response schemas: RFC 9457 ProblemDetail and PaginatedResponse."""

from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class FieldError(BaseModel):
    """Single validation field error inside an RFC 9457 problem+json payload."""

    field: str
    message: str


class ProblemDetail(BaseModel):
    """RFC 9457 problem+json error response with stable machine-readable code."""

    type: str
    title: str
    status: int
    detail: str
    code: str
    request_id: str = ""
    errors: list[FieldError] = Field(default_factory=list)


class PaginatedResponse(BaseModel, Generic[T]):
    """Standard paginated collection envelope."""

    items: list[T]
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)
