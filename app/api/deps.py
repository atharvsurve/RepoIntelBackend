"""FastAPI dependency providers for Settings, AppDatabase, and Principal auth."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends, Header, Request

from app.api.errors import ForbiddenError, RateLimitedError, UnauthorizedError
from app.config import Settings
from app.infra.api_keys import ApiKeyRepository
from app.infra.audit_db import AuditLogStore
from app.infra.db import AppDatabase
from app.infra.events import SQLiteEventStore
from app.infra.jobs import JobStore
from app.infra.jwt_auth import JwtValidationError, SupabaseJwtVerifier
from app.infra.repos_db import IdempotencyStore, RepositoryStore
from app.infra.workspaces_db import WorkspaceStore
from app.runtime import AppContext
from app.services.authorization import AuthorizationService
from app.services.eval_service import EvalService
from app.services.job_service import JobService
from app.services.repository_service import RepositoryService
from app.services.run_service import RunService
from app.services.search_service import SearchService
from app.services.usage_service import UsageService


@dataclass(frozen=True)
class Principal:
    """Authenticated caller identity (API key, verified Supabase JWT, or dev-mode bypass)."""

    owner_id: str
    key_id: str
    scopes: frozenset[str]
    email: str = ""
    auth_type: str = "api_key"

    @property
    def is_admin(self) -> bool:
        return "admin" in self.scopes


def get_settings(request: Request) -> Settings:
    """Return process-scoped Settings from app.state."""
    return request.app.state.settings  # type: ignore[no-any-return]


def get_db(request: Request) -> AppDatabase:
    """Return process-scoped AppDatabase from app.state."""
    return request.app.state.db  # type: ignore[no-any-return]


def get_app_context(request: Request) -> AppContext:
    """Return process-scoped AppContext (cached embedding provider) from app.state."""
    return request.app.state.app_context  # type: ignore[no-any-return]


def get_workspace_store(request: Request) -> WorkspaceStore:
    """Return process-scoped WorkspaceStore from app.state."""
    return request.app.state.workspace_store  # type: ignore[no-any-return]


def get_audit_store(request: Request) -> AuditLogStore:
    """Return process-scoped AuditLogStore from app.state."""
    return request.app.state.audit_store  # type: ignore[no-any-return]


def get_authorization_service(request: Request) -> AuthorizationService:
    """Return process-scoped AuthorizationService from app.state."""
    return request.app.state.authorization_service  # type: ignore[no-any-return]


def get_principal(
    request: Request,
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),  # noqa: B008
    db: AppDatabase = Depends(get_db),  # noqa: B008
) -> Principal:
    """Authenticate Bearer API key, verified Supabase JWT, or dev bypass."""
    if settings.auth_disabled and settings.env == "dev" and not authorization:
        principal = Principal(
            owner_id="dev",
            key_id="dev_disabled",
            scopes=frozenset({"read", "write", "admin"}),
            email="dev@local",
            auth_type="dev",
        )
        request.state.principal_id = principal.owner_id
        return principal

    if not authorization or not authorization.lower().startswith("bearer "):
        raise UnauthorizedError("Missing or malformed Authorization: Bearer <token> header.")

    raw_token = authorization.split(" ", 1)[1].strip()
    if not raw_token:
        raise UnauthorizedError("Empty Bearer token.")

    # Support both local `ri_...` API keys and Supabase JWTs
    if raw_token.startswith("ri_") or "." not in raw_token:
        rec = ApiKeyRepository(db).authenticate(raw_token)
        if rec is None:
            raise UnauthorizedError("Invalid or revoked API key.")
        principal = Principal(
            owner_id=rec.owner_id,
            key_id=rec.id,
            scopes=frozenset(rec.scopes),
            auth_type="api_key",
        )
        request.state.principal_id = principal.owner_id
        return principal

    verifier: SupabaseJwtVerifier | None = getattr(request.app.state, "jwt_verifier", None)
    if verifier is None or not verifier.is_configured():
        raise UnauthorizedError("JWT authentication is not configured on this server.")
    try:
        claims = verifier.verify(raw_token)
    except JwtValidationError as exc:
        raise UnauthorizedError(str(exc)) from exc

    ws_store: WorkspaceStore | None = getattr(request.app.state, "workspace_store", None)
    if ws_store is not None:
        ws_store.upsert_profile(claims.sub, claims.email)
        ws_store.ensure_personal_workspace(claims.sub)

    principal = Principal(
        owner_id=claims.sub,
        key_id=f"jwt:{claims.sub}",
        scopes=frozenset({"read", "write"}),
        email=claims.email,
        auth_type="jwt",
    )
    request.state.principal_id = principal.owner_id
    return principal


def require_scope(scope: str) -> Callable[..., Principal]:
    """Return a dependency enforcing that Principal holds ``scope`` (or ``admin``)."""

    def _checker(
        principal: Principal = Depends(get_principal),  # noqa: B008
    ) -> Principal:
        if scope not in principal.scopes and not principal.is_admin:
            raise ForbiddenError(f"Scope '{scope}' is required for this operation.")
        return principal

    return _checker


def get_repository_service(request: Request) -> RepositoryService:
    """Return process-scoped RepositoryService from app.state."""
    return request.app.state.repository_service  # type: ignore[no-any-return]


def get_search_service(request: Request) -> SearchService:
    """Return process-scoped SearchService from app.state."""
    return request.app.state.search_service  # type: ignore[no-any-return]


def get_job_service(request: Request) -> JobService:
    """Return process-scoped JobService from app.state."""
    return request.app.state.job_service  # type: ignore[no-any-return]


def get_idempotency_store(db: AppDatabase = Depends(get_db)) -> IdempotencyStore:  # noqa: B008
    """Return IdempotencyStore backed by AppDatabase."""
    return IdempotencyStore(db)


def get_repo_store(db: AppDatabase = Depends(get_db)) -> RepositoryStore:  # noqa: B008
    """Return RepositoryStore backed by AppDatabase."""
    return RepositoryStore(db)


def get_job_store(db: AppDatabase = Depends(get_db)) -> JobStore:  # noqa: B008
    """Return JobStore backed by AppDatabase."""
    return JobStore(db)


def get_event_store(request: Request) -> SQLiteEventStore:
    """Return process-scoped SQLiteEventStore from app.state."""
    return request.app.state.event_store  # type: ignore[no-any-return]


def get_run_service(request: Request) -> RunService:
    """Return process-scoped RunService from app.state."""
    return request.app.state.run_service  # type: ignore[no-any-return]


def get_eval_service(request: Request) -> EvalService:
    """Return process-scoped EvalService from app.state."""
    return request.app.state.eval_service  # type: ignore[no-any-return]


def get_usage_service(request: Request) -> UsageService:
    """Return process-scoped UsageService from app.state."""
    return request.app.state.usage_service  # type: ignore[no-any-return]


def rate_limit(bucket: str = "default") -> Callable[..., Principal]:
    """Return a dependency enforcing per-key token-bucket rate limits."""

    def _limiter(
        request: Request,
        principal: Principal = Depends(get_principal),  # noqa: B008
    ) -> Principal:
        limiter = getattr(request.app.state, "rate_limiter", None)
        if limiter is not None:
            allowed, retry_after = limiter.check(principal.key_id, bucket=bucket)
            if not allowed:
                raise RateLimitedError(
                    f"Rate limit exceeded for bucket '{bucket}'.",
                    retry_after=retry_after,
                )
        return principal

    return _limiter
