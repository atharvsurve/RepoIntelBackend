"""HTTP middleware for Request-ID, body size limits, security headers, and access logs."""

from __future__ import annotations

import json
import time
import uuid

from fastapi import FastAPI, Request
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from app.api.errors import ErrorCode, problem_response
from app.logging_config import get_logger
from app.observability.logging_json import reset_correlation_context, set_correlation_context
from app.repository.safeguards import redact_sensitive_text

access_logger = get_logger("api.access")


def register_middlewares(app: FastAPI, *, max_body_bytes: int) -> None:
    """Attach Request-ID, body-limit, security headers, and JSON access logging."""

    @app.middleware("http")
    async def _request_context_middleware(
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        req_id = request.headers.get("X-Request-ID") or f"req_{uuid.uuid4().hex[:12]}"
        request.state.request_id = req_id
        request.state.principal_id = "anonymous"

        content_len = request.headers.get("content-length")
        if content_len is not None:
            try:
                if int(content_len) > max_body_bytes:
                    return problem_response(
                        request,
                        status_code=413,
                        code=ErrorCode.PAYLOAD_TOO_LARGE,
                        title="Payload Too Large",
                        detail=f"Request body exceeds {max_body_bytes} bytes.",
                    )
            except ValueError:
                pass

        corr_tokens = set_correlation_context(
            request_id=req_id,
            operation=f"{request.method} {request.url.path}",
        )
        t0 = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            reset_correlation_context(corr_tokens)
        duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        response.headers["X-Request-ID"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"

        route = request.scope.get("route")
        route_template = getattr(route, "path", request.url.path)
        metrics = getattr(request.app.state, "metrics", None)
        if metrics is not None:
            metrics.http_requests.labels(
                method=request.method,
                route=route_template,
                status=str(response.status_code),
            ).inc()
            metrics.http_latency.labels(method=request.method, route=route_template).observe(
                duration_ms / 1000.0
            )
            if response.status_code >= 400 and hasattr(metrics, "http_errors"):
                cat = (
                    "AUTHENTICATION_FAILURE"
                    if response.status_code == 401
                    else "AUTHORIZATION_FAILURE"
                    if response.status_code == 403
                    else "INTERNAL_ERROR"
                    if response.status_code >= 500
                    else "CLIENT_ERROR"
                )
                metrics.http_errors.labels(route=route_template, category=cat).inc()
        log_record = {
            "event": "http_access",
            "request_id": req_id,
            "method": request.method,
            "route": route_template,
            "status": response.status_code,
            "duration_ms": duration_ms,
            "principal_id": getattr(request.state, "principal_id", "anonymous"),
        }
        access_logger.info(redact_sensitive_text(json.dumps(log_record, ensure_ascii=True)))
        return response
