"""Optional standalone worker entrypoint (`python -m app.worker`)."""

from __future__ import annotations

import signal
import time

from app.config import Settings, validate_startup_config
from app.infra.db import AppDatabase, resolve_app_db_path
from app.infra.git_client import SafeGitClient
from app.infra.jobs import JobStore, JobWorker
from app.infra.repos_db import RepositoryStore
from app.infra.storage import WorkspaceStorage
from app.logging_config import configure_logging, get_logger
from app.runtime import AppContext
from app.services.ingestion_service import IngestionService

logger = get_logger("worker")


def main() -> int:
    """Run standalone background job worker until SIGINT/SIGTERM."""
    settings = Settings()
    validate_startup_config(settings)
    configure_logging(settings.log_level)

    db = AppDatabase(resolve_app_db_path(settings))
    storage = WorkspaceStorage(settings.storage_root)
    repo_store = RepositoryStore(db)
    job_store = JobStore(db)
    job_store.recover_stuck_jobs(requeue=True)
    app_ctx = AppContext(settings)
    app_ctx.get_embedding_provider(settings)

    git_client = SafeGitClient(
        allowed_hosts=settings.git_allowed_hosts,
        timeout_seconds=settings.git_clone_timeout_seconds,
        max_clone_bytes=settings.git_max_clone_bytes,
    )
    ingest = IngestionService(
        settings=settings,
        storage=storage,
        repo_store=repo_store,
        job_store=job_store,
        git_client=git_client,
        app_context=app_ctx,
    )
    worker = JobWorker(
        job_store,
        handlers={
            "ingest": ingest.handle_ingest_job,
            "reindex": ingest.handle_reindex_job,
            "delete": ingest.handle_delete_job,
        },
        poll_interval_s=settings.worker_poll_interval_seconds,
    )

    stop = False

    def _on_sig(_signum: int, _frame: object) -> None:
        nonlocal stop
        stop = True

    signal.signal(signal.SIGINT, _on_sig)
    signal.signal(signal.SIGTERM, _on_sig)

    worker.start()
    logger.info("Standalone worker started (storage_root=%s)", settings.storage_root)
    try:
        while not stop:
            time.sleep(0.5)
    finally:
        worker.stop(timeout=10.0)
        logger.info("Standalone worker stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
