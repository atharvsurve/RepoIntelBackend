"""Framework-agnostic domain exceptions raised by ``app/services/``."""

from __future__ import annotations


class ServiceError(Exception):
    """Base domain error mapped to HTTP problem+json by ``app/api/errors.py``."""

    def __init__(self, detail: str, *, code: str = "bad_request", status_code: int = 400) -> None:
        super().__init__(detail)
        self.detail = detail
        self.code = code
        self.status_code = status_code


class ServiceNotFoundError(ServiceError):
    def __init__(self, detail: str = "Resource not found.") -> None:
        super().__init__(detail, code="not_found", status_code=404)


class ServiceForbiddenError(ServiceError):
    def __init__(self, detail: str = "Access denied.") -> None:
        super().__init__(detail, code="forbidden", status_code=403)


class ServiceConflictError(ServiceError):
    def __init__(self, detail: str, *, code: str = "conflict") -> None:
        super().__init__(detail, code=code, status_code=409)


class ServiceValidationError(ServiceError):
    def __init__(self, detail: str, *, code: str = "bad_request") -> None:
        super().__init__(detail, code=code, status_code=400)


class ServiceRateLimitError(ServiceError):
    def __init__(
        self,
        detail: str,
        *,
        code: str = "rate_limited",
        retry_after: int = 60,
    ) -> None:
        super().__init__(detail, code=code, status_code=429)
        self.retry_after = retry_after
