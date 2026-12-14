"""Domain exceptions and RFC 9457 problem+json exception handlers.

Maps domain errors, validation errors, HTTPExceptions, and unexpected errors
to consistent ``application/problem+json`` payloads without leaking stack traces.
"""

from __future__ import annotations

from enum import StrEnum

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.schemas.common import FieldError, ProblemDetail
from app.logging_config import get_logger
from app.services.errors import ServiceError, ServiceRateLimitError

logger = get_logger("api.errors")


class ErrorCode(StrEnum):
    """Stable machine-readable error codes returned in problem+json responses."""

    VALIDATION_ERROR = "validation_error"
    UNAUTHORIZED = "unauthorized"
    FORBIDDEN = "forbidden"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"
    IDEMPOTENCY_CONFLICT = "idempotency_conflict"
    REPOSITORY_NOT_READY = "repository_not_ready"
    REPOSITORY_JOB_CONFLICT = "repository_job_conflict"
    RATE_LIMITED = "rate_limited"
    QUOTA_EXCEEDED = "quota_exceeded"
    PAYLOAD_TOO_LARGE = "payload_too_large"
    BAD_REQUEST = "bad_request"
    INTERNAL_ERROR = "internal_error"


class AppError(Exception):
    """Base domain exception mapped to RFC 9457 problem+json."""

    def __init__(
        self,
        detail: str,
        *,
        status_code: int = 400,
        code: ErrorCode = ErrorCode.BAD_REQUEST,
        title: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code
        self.code = code
        self.title = title or code.value.replace("_", " ").title()
        self.headers = headers or {}


class UnauthorizedError(AppError):
    def __init__(self, detail: str = "Authentication required.") -> None:
        super().__init__(
            detail,
            status_code=401,
            code=ErrorCode.UNAUTHORIZED,
            title="Unauthorized",
            headers={"WWW-Authenticate": "Bearer"},
        )


class ForbiddenError(AppError):
    def __init__(self, detail: str = "Insufficient permissions.") -> None:
        super().__init__(detail, status_code=403, code=ErrorCode.FORBIDDEN, title="Forbidden")


class NotFoundError(AppError):
    def __init__(self, detail: str = "Resource not found.") -> None:
        super().__init__(detail, status_code=404, code=ErrorCode.NOT_FOUND, title="Not Found")


class ConflictError(AppError):
    def __init__(
        self,
        detail: str,
        *,
        code: ErrorCode = ErrorCode.CONFLICT,
    ) -> None:
        super().__init__(detail, status_code=409, code=code, title="Conflict")


class RateLimitedError(AppError):
    def __init__(
        self,
        detail: str = "Rate limit exceeded.",
        *,
        retry_after: int = 60,
        code: ErrorCode = ErrorCode.RATE_LIMITED,
    ) -> None:
        super().__init__(
            detail,
            status_code=429,
            code=code,
            title="Too Many Requests",
            headers={"Retry-After": str(retry_after)},
        )


class PayloadTooLargeError(AppError):
    def __init__(self, detail: str = "Request body exceeds configured limit.") -> None:
        super().__init__(
            detail,
            status_code=413,
            code=ErrorCode.PAYLOAD_TOO_LARGE,
            title="Payload Too Large",
        )


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", ""))


def problem_response(
    request: Request,
    *,
    status_code: int,
    code: ErrorCode,
    title: str,
    detail: str,
    errors: list[FieldError] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Build an RFC 9457 ``application/problem+json`` JSONResponse."""
    payload = ProblemDetail(
        type=f"https://repointel.local/errors/{code.value}",
        title=title,
        status=status_code,
        detail=detail,
        code=code.value,
        request_id=_request_id(request),
        errors=errors or [],
    )
    resp_headers = dict(headers or {})
    if payload.request_id:
        resp_headers.setdefault("X-Request-ID", payload.request_id)
    return JSONResponse(
        status_code=status_code,
        content=payload.model_dump(),
        media_type="application/problem+json",
        headers=resp_headers,
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register all problem+json exception handlers on the FastAPI app."""

    @app.exception_handler(AppError)
    async def _handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return problem_response(
            request,
            status_code=exc.status_code,
            code=exc.code,
            title=exc.title,
            detail=exc.detail,
            headers=exc.headers,
        )

    @app.exception_handler(ServiceError)
    async def _handle_service_error(request: Request, exc: ServiceError) -> JSONResponse:
        try:
            code = ErrorCode(exc.code)
        except ValueError:
            code = ErrorCode.BAD_REQUEST
        headers = (
            {"Retry-After": str(exc.retry_after)}
            if isinstance(exc, ServiceRateLimitError)
            else None
        )
        return problem_response(
            request,
            status_code=exc.status_code,
            code=code,
            title=code.value.replace("_", " ").title(),
            detail=exc.detail,
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        fields = [
            FieldError(
                field=".".join(str(part) for part in err.get("loc", ())),
                message=str(err.get("msg", "Invalid value")),
            )
            for err in exc.errors()
        ]
        return problem_response(
            request,
            status_code=422,
            code=ErrorCode.VALIDATION_ERROR,
            title="Validation Error",
            detail="Request validation failed.",
            errors=fields,
        )

    @app.exception_handler(HTTPException)
    async def _handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
        code = ErrorCode.NOT_FOUND if exc.status_code == 404 else ErrorCode.BAD_REQUEST
        return problem_response(
            request,
            status_code=exc.status_code,
            code=code,
            title=code.value.replace("_", " ").title(),
            detail=str(exc.detail),
            headers=dict(exc.headers or {}),
        )

    @app.exception_handler(Exception)
    async def _handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled API exception request_id=%s err=%s",
            _request_id(request),
            type(exc).__name__,
        )
        return problem_response(
            request,
            status_code=500,
            code=ErrorCode.INTERNAL_ERROR,
            title="Internal Server Error",
            detail="An unexpected internal error occurred.",
        )
