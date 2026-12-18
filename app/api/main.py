"""FastAPI application factory, lifespan resource initialization, and router wiring."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.errors import register_exception_handlers
from app.api.middleware import register_middlewares
from app.api.routers import (
    auth,
    evals,
    health,
    jobs,
    meta,
    metrics,
    repositories,
    runs,
    search,
    workspaces,
)
from app.config import Settings, validate_startup_config
from app.infra.audit_db import AuditLogStore
from app.infra.db import AppDatabase, resolve_app_db_path
from app.infra.events import SQLiteEventStore
from app.infra.git_client import SafeGitClient
from app.infra.jobs import JobStore, JobWorker
from app.infra.jwt_auth import SupabaseJwtVerifier
from app.infra.rate_limit import InMemoryTokenBucketRateLimiter
from app.infra.repos_db import RepositoryStore
from app.infra.runs_db import RunStore
from app.infra.storage import WorkspaceStorage
from app.infra.workspaces_db import WorkspaceStore
from app.logging_config import configure_logging, get_logger
from app.observability.prometheus import get_metrics_registry
from app.runtime import AppContext
from app.services.authorization import AuthorizationService
from app.services.eval_service import EvalService
from app.services.ingestion_service import IngestionService
from app.services.job_service import JobService
from app.services.repository_service import RepositoryService
from app.services.retention_service import RetentionService
from app.services.run_service import RunService
from app.services.search_service import SearchService
from app.services.usage_service import UsageService

logger = get_logger("api.main")


def create_app(
    settings: Settings | None = None,
    *,
    load_models: bool = True,
) -> FastAPI:
    """Create and configure the versioned RepoIntel FastAPI application."""
    cfg = settings or Settings()
    validate_startup_config(cfg)
    configure_logging(cfg.log_level)

    @asynccontextmanager
    async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
        cfg.storage_root.mkdir(parents=True, exist_ok=True)
        (cfg.storage_root / "workspaces").mkdir(parents=True, exist_ok=True)
        db = AppDatabase(resolve_app_db_path(cfg))
        storage = WorkspaceStorage(cfg.storage_root)
        repo_store = RepositoryStore(db)
        job_store = JobStore(db)
        run_store = RunStore(db)
        event_store = SQLiteEventStore(db)
        job_store.recover_stuck_jobs(requeue=True)
        app_ctx = AppContext(cfg)
        git_client = SafeGitClient(
            allowed_hosts=cfg.git_allowed_hosts,
            timeout_seconds=cfg.git_clone_timeout_seconds,
            max_clone_bytes=cfg.git_max_clone_bytes,
        )
        ingest_svc = IngestionService(
            settings=cfg,
            storage=storage,
            repo_store=repo_store,
            job_store=job_store,
            git_client=git_client,
            app_context=app_ctx,
        )
        repo_svc = RepositoryService(
            settings=cfg,
            storage=storage,
            repo_store=repo_store,
            job_store=job_store,
            ingestion_service=ingest_svc,
        )
        search_svc = SearchService(
            settings=cfg,
            storage=storage,
            repo_store=repo_store,
            app_context=app_ctx,
        )
        run_svc = RunService(
            settings=cfg,
            storage=storage,
            repo_store=repo_store,
            run_store=run_store,
            job_store=job_store,
            event_store=event_store,
            app_context=app_ctx,
        )
        eval_svc = EvalService(settings=cfg, job_store=job_store)
        usage_svc = UsageService(run_store)
        retention_svc = RetentionService(
            settings=cfg,
            repo_store=repo_store,
            job_store=job_store,
            ingestion_service=ingest_svc,
        )
        job_svc = JobService(job_store)
        worker = JobWorker(
            job_store,
            handlers={
                "ingest": ingest_svc.handle_ingest_job,
                "reindex": ingest_svc.handle_reindex_job,
                "delete": ingest_svc.handle_delete_job,
                "run": run_svc.handle_run_job,
                "run_resume": run_svc.handle_resume_job,
                "eval": eval_svc.handle_eval_job,
                "cleanup": retention_svc.handle_cleanup_job,
            },
            poll_interval_s=cfg.worker_poll_interval_seconds,
        )

        app.state.settings = cfg
        app.state.db = db
        app.state.storage = storage
        app.state.app_context = app_ctx
        ws_store = WorkspaceStore(db)
        app.state.workspace_store = ws_store
        app.state.audit_store = AuditLogStore(db)
        app.state.authorization_service = AuthorizationService(ws_store)
        app.state.jwt_verifier = SupabaseJwtVerifier(cfg)
        app.state.job_store = job_store
        app.state.event_store = event_store
        app.state.run_store = run_store
        app.state.ingestion_service = ingest_svc
        app.state.repository_service = repo_svc
        app.state.search_service = search_svc
        app.state.run_service = run_svc
        app.state.eval_service = eval_svc
        app.state.usage_service = usage_svc
        app.state.retention_service = retention_svc
        app.state.job_service = job_svc
        app.state.worker = worker
        app.state.rate_limiter = InMemoryTokenBucketRateLimiter()
        app.state.metrics = get_metrics_registry()
        app.state.model_ready = False
        app.state.worker_ready = True

        if load_models:
            app_ctx.get_embedding_provider(cfg)
            app.state.model_ready = True
        else:
            app.state.model_ready = True

        if cfg.embedded_worker:
            worker.start()

        logger.info(
            "RepoIntel API started env=%s storage_root=%s vector_backend=%s allow_cloud=%s",
            cfg.env,
            cfg.storage_root,
            cfg.vector_backend,
            cfg.allow_cloud,
        )
        try:
            yield
        finally:
            if cfg.embedded_worker:
                worker.stop(timeout=10.0)

    app = FastAPI(
        title="RepoIntel API",
        version="0.1.0",
        description="Local-first repository intelligence REST + SSE API.",
        openapi_url="/api/v1/openapi.json",
        lifespan=_lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=cfg.cors_allow_credentials,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Idempotency-Key",
            "X-Request-ID",
            "Last-Event-ID",
        ],
    )
    register_middlewares(app, max_body_bytes=cfg.max_request_body_bytes)
    register_exception_handlers(app)

    api_v1 = APIRouter(prefix="/api/v1")
    api_v1.include_router(health.router)
    api_v1.include_router(auth.router)
    api_v1.include_router(workspaces.router)
    api_v1.include_router(repositories.router)
    api_v1.include_router(search.router)
    api_v1.include_router(runs.router)
    api_v1.include_router(jobs.router)
    api_v1.include_router(evals.router)
    api_v1.include_router(meta.router)
    app.include_router(api_v1)
    app.include_router(metrics.router)

    return app
