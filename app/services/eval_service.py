"""Admin evaluation suite service."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from app.config import Settings
from app.evals import run_eval_suite
from app.infra.jobs import JobRecord, JobStore
from app.services.errors import ServiceNotFoundError


class EvalService:
    """Schedules and inspects offline/live evaluation runs."""

    def __init__(self, *, settings: Settings, job_store: JobStore) -> None:
        self.settings = settings
        self.job_store = job_store
        self._reports: dict[str, dict[str, Any]] = {}

    def list_datasets(self) -> list[dict[str, str]]:
        evals_dir = Path("evals")
        if not evals_dir.is_dir():
            return []
        return [
            {"name": p.stem, "path": p.as_posix()}
            for p in sorted(evals_dir.glob("*.yaml"))
        ]

    def start_eval_run(
        self,
        *,
        owner_id: str,
        dataset: str = "evals/core.yaml",
        mode: Literal["baseline", "multiagent", "langgraph", "both", "all"] = "both",
    ) -> JobRecord:
        return self.job_store.enqueue(
            job_type="eval",
            owner_id=owner_id,
            repository_id=None,
            payload={"dataset": dataset, "mode": mode},
        )

    def handle_eval_job(self, job: JobRecord) -> None:
        dataset = Path(str(job.payload.get("dataset", "evals/core.yaml")))
        mode: Literal["baseline", "multiagent", "langgraph", "both", "all"] = job.payload.get(
            "mode", "both"
        )
        self.job_store.update_progress(job.id, 20, "running_evals")
        report = run_eval_suite(
            dataset,
            mode=mode,
            settings=self.settings.model_copy(
                update={"vector_backend": "faiss", "embedding_provider": "fastembed"}
            ),
        )
        self._reports[job.id] = report.model_dump()

    def get_eval_run(self, eval_run_id: str) -> tuple[JobRecord, dict[str, Any] | None]:
        job = self.job_store.get(eval_run_id)
        if job is None or job.type != "eval":
            raise ServiceNotFoundError(f"Eval run '{eval_run_id}' not found.")
        return job, self._reports.get(eval_run_id)
