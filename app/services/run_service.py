"""Run orchestration, cooperative cancellation, resume, cloud policy, and trace service."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any, Literal

from app.agents import RunState, run_baseline
from app.agents.baseline import make_run_tracer
from app.agents.evidence import RunCancelledError
from app.agents.graph import resume_graph, run_graph
from app.cli_agents import build_llm_client
from app.config import Settings
from app.infra.events import EventSpanExporter, EventStore
from app.infra.jobs import JobRecord, JobStore
from app.infra.repos_db import RepositoryStore
from app.infra.runs_db import RunRecord, RunStore
from app.infra.storage import WorkspaceStorage
from app.llm import LLMClient
from app.observability import (
    get_correlation_context,
    load_run_spans,
    new_id,
    reset_correlation_context,
    set_correlation_context,
)
from app.runtime import AppContext
from app.services.errors import (
    ServiceConflictError,
    ServiceForbiddenError,
    ServiceNotFoundError,
    ServiceRateLimitError,
    ServiceValidationError,
)
from app.storage.pipeline import resolve_db_path
from app.storage.sqlite_store import SQLiteStore

LLMFactory = Callable[[str, Settings, bool], LLMClient]


class RunService:
    """Executes, tracks, cancels, and resumes ask/review runs."""

    def __init__(
        self,
        *,
        settings: Settings,
        storage: WorkspaceStorage,
        repo_store: RepositoryStore,
        run_store: RunStore,
        job_store: JobStore,
        event_store: EventStore,
        app_context: AppContext,
        llm_factory: LLMFactory | None = None,
    ) -> None:
        self.settings = settings
        self.storage = storage
        self.repo_store = repo_store
        self.run_store = run_store
        self.job_store = job_store
        self.event_store = event_store
        self.app_context = app_context
        self.llm_factory = llm_factory

    def _resolve_provider_and_cloud(
        self,
        requested_provider: str | None,
        requested_allow_cloud: bool,
    ) -> tuple[str, bool]:
        provider = requested_provider or self.settings.llm_provider
        if provider == "cassette":
            raise ServiceValidationError("Provider 'cassette' is not allowed via HTTP API.")
        # Cloud is used ONLY if both server config and caller request allow it
        effective_cloud = bool(requested_allow_cloud and self.settings.allow_cloud)
        if provider in {"gemini", "openrouter"} and not effective_cloud:
            raise ServiceForbiddenError(
                f"Cloud provider '{provider}' requires both server allow_cloud=true "
                "and request allow_cloud=true."
            )
        return provider, effective_cloud

    def create_run(
        self,
        *,
        repository_id: str,
        owner_id: str,
        is_admin: bool,
        task_type: Literal["ask", "review"],
        query: str,
        mode: Literal["baseline", "multiagent"] = "multiagent",
        engine: Literal["langgraph"] = "langgraph",
        provider: str | None = None,
        budget_tokens: int | None = None,
        allow_cloud: bool = False,
    ) -> tuple[RunRecord, JobRecord]:
        repo = self.repo_store.get(repository_id)
        if repo is None:
            raise ServiceNotFoundError(f"Repository '{repository_id}' not found.")
        if not is_admin and repo.owner_id != owner_id:
            raise ServiceForbiddenError("You do not have access to this repository.")
        if repo.status != "ready":
            raise ServiceConflictError(
                f"Repository '{repository_id}' is in status '{repo.status}', not 'ready'.",
                code="repository_not_ready",
            )

        quota_err = self.run_store.check_owner_quotas(
            owner_id,
            max_concurrent=self.settings.quota_max_concurrent_runs,
            max_runs_per_day=self.settings.quota_max_runs_per_day,
            max_tokens_per_day=self.settings.quota_max_tokens_per_day,
        )
        if quota_err is not None:
            raise ServiceRateLimitError(quota_err, code="quota_exceeded", retry_after=60)

        eff_provider, cloud_used = self._resolve_provider_and_cloud(provider, allow_cloud)
        clamped_budget = min(
            budget_tokens or self.settings.max_run_tokens,
            self.settings.max_run_tokens,
        )
        run_id = new_id("run_")
        run = self.run_store.create(
            run_id=run_id,
            repository_id=repository_id,
            owner_id=owner_id,
            task_type=task_type,
            query=query,
            mode=mode,
            engine=engine,
            provider=eff_provider,
            cloud_used=cloud_used,
        )
        self.repo_store.touch_last_used(repository_id)
        req_id = get_correlation_context().get("request_id") or ""
        job = self.job_store.enqueue(
            job_type="run",
            owner_id=owner_id,
            repository_id=repository_id,
            payload={"run_id": run_id, "budget_tokens": clamped_budget, "request_id": req_id},
        )
        return run, job

    def _build_llm(self, provider: str, cfg: Settings, cloud_used: bool) -> LLMClient:
        if self.llm_factory is not None:
            return self.llm_factory(provider, cfg, cloud_used)
        return build_llm_client(provider, cfg, allow_cloud=cloud_used)

    def _build_result_payload(self, state: RunState) -> dict[str, Any]:
        claims = [c.model_dump() for c in state.draft.claims] if state.draft else []
        findings = [f.model_dump() for f in state.draft.findings] if state.draft else []
        excluded = (
            [e.model_dump() for e in self.app_context.last_context_package.excluded_or_summarized]
            if self.app_context.last_context_package is not None
            else []
        )
        return {
            "answer": state.final_answer,
            "claims": claims,
            "findings": findings,
            "excluded_or_summarized": excluded,
            "evidence": [e.model_dump() for e in state.evidence],
            "error_detail": state.error_detail,
            "degraded_context": state.degraded_context,
        }

    def handle_run_job(self, job: JobRecord) -> None:
        """Execute a queued ask/review run job and persist result, events, and usage."""
        run_id = str(job.payload["run_id"])
        run = self.run_store.get(run_id)
        if run is None:
            return
        if self.run_store.is_cancel_requested(run_id):
            self.event_store.append(run_id, "run.cancelled", {"reason": "cancelled before start"})
            return

        self.run_store.mark_running(run_id)
        self.event_store.append(
            run_id,
            "run.started",
            {"mode": run.mode, "engine": run.engine, "provider": run.provider},
        )

        wp = self.storage.paths(run.repository_id)
        budget = int(job.payload.get("budget_tokens") or self.settings.max_run_tokens)
        repo_cfg = self.storage.repo_settings(self.settings, run.repository_id).model_copy(
            update={"max_run_tokens": budget, "allow_cloud": run.cloud_used}
        )
        req_id = str(job.payload.get("request_id") or "") or None
        corr_tokens = set_correlation_context(request_id=req_id, operation="run_job")
        tracer = make_run_tracer(wp.source, repo_cfg, run_id)
        tracer.exporters.append(EventSpanExporter(self.event_store))

        def _cancel() -> bool:
            return self.run_store.is_cancel_requested(run_id) or self.job_store.is_cancel_requested(
                job.id
            )

        t0 = time.perf_counter()
        try:
            llm = self._build_llm(run.provider, repo_cfg, run.cloud_used)
            task_type: Literal["ask", "review"] = (
                "review" if run.task_type == "review" else "ask"
            )
            if run.mode == "baseline":
                state = run_baseline(
                    wp.source,
                    run.query,
                    llm,
                    repo_cfg,
                    task_type=task_type,
                    tracer=tracer,
                )
            else:
                state = run_graph(
                    wp.source,
                    run.query,
                    llm,
                    repo_cfg,
                    task_type=task_type,
                    tracer=tracer,
                    app_context=self.app_context,
                    cancel_check=_cancel,
                )

            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            payload = self._build_result_payload(state)
            self.run_store.mark_completed(
                run_id,
                status="completed",
                stop_reason=state.stop_reason.value if state.stop_reason else "completed",
                verified=state.verified,
                verification_status=state.verification_status,
                result=payload,
                tokens_total=state.total_tokens,
                tokens_by_agent=state.agent_tokens,
                cost_usd=state.cost_usd,
                latency_ms=elapsed_ms,
            )
            updated_run = self.run_store.get(run_id)
            if updated_run is not None:
                self.run_store.record_usage(updated_run)
            self.event_store.append(
                run_id,
                "run.completed",
                {
                    "stop_reason": state.stop_reason.value if state.stop_reason else "completed",
                    "verified": state.verified,
                    "tokens_total": state.total_tokens,
                },
            )
        except RunCancelledError:
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            self.run_store.mark_completed(
                run_id,
                status="cancelled",
                stop_reason="cancelled",
                verified=False,
                verification_status="UNVERIFIED",
                result={"answer": "Run cancelled.", "claims": [], "excluded_or_summarized": []},
                tokens_total=0,
                tokens_by_agent={},
                cost_usd=0.0,
                latency_ms=elapsed_ms,
            )
            self.event_store.append(run_id, "run.cancelled", {"reason": "cancelled"})
        except Exception as exc:  # noqa: BLE001
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            self.run_store.mark_completed(
                run_id,
                status="failed",
                stop_reason="llm_unavailable",
                verified=False,
                verification_status="UNVERIFIED",
                result={"answer": str(exc)[:300], "claims": [], "excluded_or_summarized": []},
                tokens_total=0,
                tokens_by_agent={},
                cost_usd=0.0,
                latency_ms=elapsed_ms,
            )
            self.event_store.append(run_id, "run.failed", {"error": str(exc)[:240]})
            raise
        finally:
            reset_correlation_context(corr_tokens)

    def handle_resume_job(self, job: JobRecord) -> None:
        """Resume a checkpointed LangGraph run."""
        run_id = str(job.payload["run_id"])
        run = self.run_store.get(run_id)
        if run is None:
            return
        self.run_store.mark_running(run_id)
        self.event_store.append(run_id, "run.started", {"resumed": True, "engine": run.engine})
        wp = self.storage.paths(run.repository_id)
        repo_cfg = self.storage.repo_settings(self.settings, run.repository_id).model_copy(
            update={"allow_cloud": run.cloud_used}
        )
        tracer = make_run_tracer(wp.source, repo_cfg, run_id)
        tracer.exporters.append(EventSpanExporter(self.event_store))
        t0 = time.perf_counter()
        llm = self._build_llm(run.provider, repo_cfg, run.cloud_used)
        state = resume_graph(
            wp.source,
            run_id,
            llm,
            repo_cfg,
            tracer=tracer,
            app_context=self.app_context,
            cancel_check=lambda: self.run_store.is_cancel_requested(run_id),
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        self.run_store.mark_completed(
            run_id,
            status="completed",
            stop_reason=state.stop_reason.value if state.stop_reason else "completed",
            verified=state.verified,
            verification_status=state.verification_status,
            result=self._build_result_payload(state),
            tokens_total=state.total_tokens,
            tokens_by_agent=state.agent_tokens,
            cost_usd=state.cost_usd,
            latency_ms=elapsed_ms,
        )
        updated_run = self.run_store.get(run_id)
        if updated_run is not None:
            self.run_store.record_usage(updated_run)
        self.event_store.append(
            run_id,
            "run.completed",
            {"resumed": True, "verified": state.verified, "tokens_total": state.total_tokens},
        )

    def get_run(self, run_id: str, owner_id: str, *, is_admin: bool) -> RunRecord:
        run = self.run_store.get(run_id)
        if run is None:
            raise ServiceNotFoundError(f"Run '{run_id}' not found.")
        if not is_admin and run.owner_id != owner_id:
            raise ServiceForbiddenError("You do not have access to this run.")
        return run

    def list_runs(
        self,
        *,
        owner_id: str,
        is_admin: bool,
        repository_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[RunRecord], int]:
        return self.run_store.list_runs(
            owner_id=None if is_admin else owner_id,
            repository_id=repository_id,
            status=status,
            limit=limit,
            offset=offset,
        )

    def get_run_evidence(
        self, run_id: str, owner_id: str, *, is_admin: bool
    ) -> list[dict[str, Any]]:
        run = self.get_run(run_id, owner_id, is_admin=is_admin)
        return list(run.result.get("evidence", []))

    def get_run_trace(self, run_id: str, owner_id: str, *, is_admin: bool) -> list[dict[str, Any]]:
        run = self.get_run(run_id, owner_id, is_admin=is_admin)
        wp = self.storage.paths(run.repository_id)
        repo_cfg = self.storage.repo_settings(self.settings, run.repository_id)
        store = SQLiteStore(resolve_db_path(wp.source, repo_cfg))
        return [sp.model_dump() for sp in load_run_spans(store, run_id)]

    def cancel_run(self, run_id: str, owner_id: str, *, is_admin: bool) -> RunRecord:
        self.get_run(run_id, owner_id, is_admin=is_admin)
        updated = self.run_store.request_cancel(run_id)
        if updated is None:
            raise ServiceNotFoundError(f"Run '{run_id}' not found.")
        if updated.status == "cancelled":
            self.event_store.append(run_id, "run.cancelled", {"reason": "cancelled while queued"})
        return updated

    def resume_run(
        self, run_id: str, owner_id: str, *, is_admin: bool
    ) -> tuple[RunRecord, JobRecord]:
        run = self.get_run(run_id, owner_id, is_admin=is_admin)
        if run.mode == "baseline" or run.engine != "langgraph":
            raise ServiceConflictError(
                "Only multiagent 'langgraph' runs with checkpoints can be resumed.",
                code="conflict",
            )
        job = self.job_store.enqueue(
            job_type="run_resume",
            owner_id=owner_id,
            repository_id=run.repository_id,
            payload={"run_id": run_id},
        )
        return run, job
