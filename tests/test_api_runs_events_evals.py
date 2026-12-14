"""Phase D tests for runs, SSE events, cancel/resume, cloud policy, quotas, usage, and evals."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.agents.models import (
    AnalystClaim,
    AnalystOutput,
    PlannerOutput,
    PlanStep,
    RetrieverAction,
    RouterOutput,
    VerifierOutput,
)
from app.api.main import create_app
from app.config import Settings
from app.infra.api_keys import ApiKeyRepository
from app.llm import LLMUnavailable
from app.llm.fake import FakeLLM


def _cfg(tmp_path: Path, **overrides: object) -> Settings:
    base: dict[str, object] = {
        "env": "dev",
        "storage_root": tmp_path / "data",
        "embedding_provider": "hash",
        "vector_backend": "faiss",
        "embedded_worker": False,
        "max_run_tokens": 16000,
        "quota_max_concurrent_runs": 2,
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


def _make_zip(path: Path) -> bytes:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "repo/src/booking.py",
            'def create_booking(user_id: str) -> str:\n'
            '    """Create booking."""\n'
            "    return user_id\n",
        )
    return path.read_bytes()


def _happy_llm_responses() -> list[object]:
    return [
        RouterOutput(task_type="ask", token_budget=16000, reason="ask"),
        PlannerOutput(
            sub_questions=["How does create_booking work?"],
            steps=[
                PlanStep(
                    objective="Find create_booking",
                    tool_hint="get_symbol",
                    query_or_symbol="create_booking",
                    sub_question="How does create_booking work?",
                )
            ],
        ),
        RetrieverAction(action="finish", reason="done"),
        AnalystOutput(
            answer="create_booking returns user_id [E1].",
            claims=[AnalystClaim(statement="Returns user_id.", evidence_ids=["E1"])],
            answered_sub_questions=["How does create_booking work?"],
        ),
        VerifierOutput(passed=True, verification_status="VERIFIED"),
    ]


def _upload_and_index(client: TestClient, app: Any, zip_bytes: bytes, hdr: dict[str, str]) -> str:
    r = client.post(
        "/api/v1/repositories/upload",
        files={"file": ("repo.zip", io.BytesIO(zip_bytes), "application/zip")},
        headers=hdr,
    )
    assert r.status_code == 202
    assert app.state.worker.run_once() is True
    return str(r.json()["id"])


def test_run_lifecycle_sse_replay_evidence_trace_and_usage(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    app = create_app(cfg, load_models=False)
    zip_bytes = _make_zip(tmp_path / "repo.zip")

    with TestClient(app) as client:
        key_repo = ApiKeyRepository(app.state.db)
        _, key_a = key_repo.create_key(name="a", scopes=["read", "write"], owner_id="owner_a")
        _, key_b = key_repo.create_key(name="b", scopes=["read", "write"], owner_id="owner_b")
        h_a = {"Authorization": f"Bearer {key_a}"}
        h_b = {"Authorization": f"Bearer {key_b}"}

        repo_id = _upload_and_index(client, app, zip_bytes, h_a)
        app.state.run_service.llm_factory = lambda *_args: FakeLLM(_happy_llm_responses())

        r_create = client.post(
            f"/api/v1/repositories/{repo_id}/runs",
            json={
                "task_type": "ask",
                "query": "How does create_booking work?",
                "mode": "multiagent",
                "engine": "langgraph",
                "budget_tokens": 12000,
            },
            headers={**h_a, "Idempotency-Key": "run-idem-1"},
        )
        assert r_create.status_code == 202
        run_id = r_create.json()["id"]
        assert "Location" in r_create.headers

        # Idempotent replay returns same run_id
        r_dup = client.post(
            f"/api/v1/repositories/{repo_id}/runs",
            json={
                "task_type": "ask",
                "query": "How does create_booking work?",
                "mode": "multiagent",
                "engine": "langgraph",
                "budget_tokens": 12000,
            },
            headers={**h_a, "Idempotency-Key": "run-idem-1"},
        )
        assert r_dup.status_code == 202
        assert r_dup.json()["id"] == run_id

        assert app.state.worker.run_once() is True

        r_det = client.get(f"/api/v1/runs/{run_id}", headers=h_a)
        assert r_det.status_code == 200
        det = r_det.json()
        assert det["status"] == "completed"
        assert det["verified"] is True
        assert det["stop_reason"] == "completed"
        assert len(det["claims"]) == 1
        assert "excluded_or_summarized" in det

        # Evidence & Trace
        r_ev = client.get(f"/api/v1/runs/{run_id}/evidence", headers=h_a)
        assert r_ev.status_code == 200
        assert len(r_ev.json()) >= 1
        r_tr = client.get(f"/api/v1/runs/{run_id}/trace", headers=h_a)
        assert r_tr.status_code == 200
        assert len(r_tr.json()["spans"]) >= 1

        # SSE full stream & Last-Event-ID replay
        r_sse = client.get(f"/api/v1/runs/{run_id}/events", headers=h_a)
        assert r_sse.status_code == 200
        assert r_sse.headers["cache-control"] == "no-cache"
        assert "event: run.started" in r_sse.text
        assert "event: run.completed" in r_sse.text

        r_sse_replay = client.get(
            f"/api/v1/runs/{run_id}/events",
            headers={**h_a, "Last-Event-ID": "1"},
        )
        assert r_sse_replay.status_code == 200
        assert "id: 1\n" not in r_sse_replay.text
        assert "event: run.completed" in r_sse_replay.text

        # Usage recorded
        r_use = client.get("/api/v1/usage", headers=h_a)
        assert r_use.status_code == 200
        assert r_use.json()["total_runs"] == 1
        assert r_use.json()["total_tokens"] > 0

        # Ownership isolation
        assert client.get(f"/api/v1/runs/{run_id}", headers=h_b).status_code == 403
        assert client.get(f"/api/v1/runs/{run_id}/events", headers=h_b).status_code == 403
        assert client.get(f"/api/v1/runs/{run_id}/evidence", headers=h_b).status_code == 403
        assert client.get(f"/api/v1/runs/{run_id}/trace", headers=h_b).status_code == 403


def test_run_cloud_policy_quotas_cancel_and_resume(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, allow_cloud=False, quota_max_concurrent_runs=1)
    app = create_app(cfg, load_models=False)
    zip_bytes = _make_zip(tmp_path / "repo.zip")

    with TestClient(app) as client:
        _, raw = ApiKeyRepository(app.state.db).create_key(name="u", scopes=["read", "write"])
        hdr = {"Authorization": f"Bearer {raw}"}
        repo_id = _upload_and_index(client, app, zip_bytes, hdr)

        # 1. Cloud provider requested when server forbids cloud -> 403
        r_cloud = client.post(
            f"/api/v1/repositories/{repo_id}/runs",
            json={
                "task_type": "ask",
                "query": "How does create_booking work?",
                "provider": "gemini",
                "allow_cloud": True,
            },
            headers=hdr,
        )
        assert r_cloud.status_code == 403

        # 2. Create a baseline run and hit quota on second concurrent run (429 + Retry-After)
        r_base = client.post(
            f"/api/v1/repositories/{repo_id}/runs",
            json={"task_type": "ask", "query": "How does create_booking work?", "mode": "baseline"},
            headers=hdr,
        )
        assert r_base.status_code == 202
        base_id = r_base.json()["id"]

        r_quota = client.post(
            f"/api/v1/repositories/{repo_id}/runs",
            json={"task_type": "ask", "query": "Another question"},
            headers=hdr,
        )
        assert r_quota.status_code == 429
        assert r_quota.json()["code"] == "quota_exceeded"
        assert "Retry-After" in r_quota.headers

        # Resume on baseline run -> 409 conflict
        assert client.post(f"/api/v1/runs/{base_id}/resume", headers=hdr).status_code == 409

        # Cancel queued run -> cancelled
        r_can = client.post(f"/api/v1/runs/{base_id}/cancel", headers=hdr)
        assert r_can.status_code == 202
        assert r_can.json()["status"] == "cancelled"
        assert app.state.worker.run_once() is True  # drains cancelled job cleanly

        # 3. Crash in langgraph retriever -> resume succeeds without re-running planner
        app.state.run_service.llm_factory = lambda *_args: FakeLLM(
            [
                RouterOutput(task_type="ask", token_budget=16000, reason="ask"),
                PlannerOutput(
                    sub_questions=["How does create_booking work?"],
                    steps=[
                        PlanStep(
                            objective="Find create_booking",
                            tool_hint="get_symbol",
                            query_or_symbol="create_booking",
                            sub_question="How does create_booking work?",
                        )
                    ],
                ),
                LLMUnavailable("drop 1"),
                LLMUnavailable("drop 2"),
                LLMUnavailable("drop 3"),
            ]
        )
        r_lg = client.post(
            f"/api/v1/repositories/{repo_id}/runs",
            json={
                "task_type": "ask",
                "query": "How does create_booking work?",
                "engine": "langgraph",
            },
            headers=hdr,
        )
        assert r_lg.status_code == 202
        lg_id = r_lg.json()["id"]
        assert app.state.worker.run_once() is True
        r_lg_det = client.get(f"/api/v1/runs/{lg_id}", headers=hdr).json()
        assert r_lg_det["stop_reason"] == "llm_unavailable"

        # Now resume with only retriever -> analyst -> verifier
        app.state.run_service.llm_factory = lambda *_args: FakeLLM(
            [
                RetrieverAction(action="finish", reason="done"),
                AnalystOutput(
                    answer="create_booking returns user_id [E1].",
                    claims=[AnalystClaim(statement="Returns user_id.", evidence_ids=["E1"])],
                    answered_sub_questions=["How does create_booking work?"],
                ),
                VerifierOutput(passed=True, verification_status="VERIFIED"),
            ]
        )
        r_res = client.post(f"/api/v1/runs/{lg_id}/resume", headers=hdr)
        assert r_res.status_code == 202
        assert app.state.worker.run_once() is True
        r_done = client.get(f"/api/v1/runs/{lg_id}", headers=hdr)
        assert r_done.json()["status"] == "completed"
        assert r_done.json()["verified"] is True


def test_meta_providers_and_admin_evals(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    app = create_app(cfg, load_models=False)
    with TestClient(app) as client:
        key_repo = ApiKeyRepository(app.state.db)
        _, user_key = key_repo.create_key(name="u", scopes=["read", "write"])
        _, admin_key = key_repo.create_key(name="adm", scopes=["read", "write", "admin"])
        h_u = {"Authorization": f"Bearer {user_key}"}
        h_a = {"Authorization": f"Bearer {admin_key}"}

        r_meta = client.get("/api/v1/meta/providers", headers=h_u)
        assert r_meta.status_code == 200
        assert r_meta.json()["server_allow_cloud"] is False
        assert "langgraph" in r_meta.json()["engines"]

        # Non-admin blocked from evals
        assert client.get("/api/v1/evals/datasets", headers=h_u).status_code == 403
        assert client.post("/api/v1/evals/runs", json={}, headers=h_u).status_code == 403

        # Admin can list datasets and start eval run
        r_ds = client.get("/api/v1/evals/datasets", headers=h_a)
        assert r_ds.status_code == 200
        assert any(d["name"] == "core" for d in r_ds.json())

        r_ev = client.post(
            "/api/v1/evals/runs",
            json={"dataset": "evals/core.yaml", "mode": "baseline"},
            headers=h_a,
        )
        assert r_ev.status_code == 202
        eval_id = r_ev.json()["id"]
        r_get = client.get(f"/api/v1/evals/runs/{eval_id}", headers=h_a)
        assert r_get.status_code == 200
        assert r_get.json()["status"] == "queued"
