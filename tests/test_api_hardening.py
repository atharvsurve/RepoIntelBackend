"""Phase E hardening tests: OpenAPI, async safety, rate limits, retention, metrics, concurrency."""

from __future__ import annotations

import ast
import io
import json
import time
import zipfile
from pathlib import Path
from typing import Any

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.agents.models import AnalystClaim, AnalystOutput
from app.api.main import create_app
from app.config import Settings
from app.infra.api_keys import ApiKeyRepository
from app.infra.rate_limit import InMemoryTokenBucketRateLimiter
from app.llm.fake import FakeLLM


def _cfg(tmp_path: Path, **overrides: object) -> Settings:
    base: dict[str, object] = {
        "env": "dev",
        "storage_root": tmp_path / "data",
        "embedding_provider": "hash",
        "vector_backend": "faiss",
        "embedded_worker": False,
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


def _make_zip(path: Path, code: str) -> bytes:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("repo/src/mod.py", code)
    return path.read_bytes()


def test_openapi_contract_freshness_and_route_metadata(tmp_path: Path) -> None:
    app = create_app(_cfg(tmp_path), load_models=False)
    live_spec = app.openapi()
    committed_path = Path("docs/api/openapi.json")
    assert committed_path.is_file(), "docs/api/openapi.json must exist"
    committed_spec = json.loads(committed_path.read_text(encoding="utf-8"))
    assert live_spec == committed_spec, "docs/api/openapi.json is stale; regenerate it"

    op_ids: set[str] = set()
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        if not route.path.startswith("/api/v1") or "/_test/" in route.path:
            continue
        assert route.operation_id, f"Missing operation_id on {route.path}"
        assert route.operation_id not in op_ids, f"Duplicate operation_id {route.operation_id}"
        op_ids.add(route.operation_id)
        assert route.tags, f"Missing tags on {route.path}"
        assert route.summary, f"Missing summary on {route.path}"
        if route.operation_id != "stream_run_events":
            assert route.response_model is not None, f"Missing response_model on {route.path}"


def test_no_blocking_calls_in_async_endpoints() -> None:
    forbidden_attrs = {"connect", "Popen", "run", "rmtree"}
    routers_dir = Path("app/api/routers")
    for py_file in routers_dir.glob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.AsyncFunctionDef):
                for child in ast.walk(node):
                    if isinstance(child, ast.Call):
                        if (
                            isinstance(child.func, ast.Attribute)
                            and isinstance(child.func.value, ast.Name)
                            and child.func.value.id == "time"
                            and child.func.attr == "sleep"
                        ):
                            raise AssertionError(
                                f"Async endpoint {py_file.name}::{node.name} calls time.sleep"
                            )
                        attr = child.func.attr if isinstance(child.func, ast.Attribute) else ""
                        assert attr not in forbidden_attrs, (
                            f"Async endpoint {py_file.name}::{node.name} calls blocking '{attr}'"
                        )


def test_rate_limit_metrics_and_retention_cleanup(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, retention_days=7)
    app = create_app(cfg, load_models=False)

    with TestClient(app) as client:
        app.state.rate_limiter = InMemoryTokenBucketRateLimiter(
            ingest_rate_per_min=60.0, ingest_burst=1.0
        )
        key_repo = ApiKeyRepository(app.state.db)
        _, user_key = key_repo.create_key(name="u", scopes=["read", "write"], owner_id="u1")
        _, admin_key = key_repo.create_key(
            name="adm", scopes=["read", "write", "admin"], owner_id="adm"
        )
        h_u = {"Authorization": f"Bearer {user_key}"}
        h_a = {"Authorization": f"Bearer {admin_key}"}

        # 1st ingest passes, 2nd immediate burst hits 429 rate_limited
        z = _make_zip(tmp_path / "r1.zip", "def a():\n    return 1\n")
        assert (
            client.post(
                "/api/v1/repositories/upload",
                files={"file": ("r1.zip", io.BytesIO(z), "application/zip")},
                headers=h_u,
            ).status_code
            == 202
        )
        r_429 = client.post(
            "/api/v1/repositories/upload",
            files={"file": ("r1.zip", io.BytesIO(z), "application/zip")},
            headers=h_u,
        )
        assert r_429.status_code == 429
        assert r_429.json()["code"] == "rate_limited"
        assert "Retry-After" in r_429.headers

        assert app.state.worker.run_once() is True

        # Metrics: non-admin forbidden, admin gets Prometheus text
        assert client.get("/metrics", headers=h_u).status_code == 403
        r_m = client.get("/metrics", headers=h_a)
        assert r_m.status_code == 200
        assert "repointel_http_requests_total" in r_m.text
        assert "repointel_jobs_queue_depth" in r_m.text

        # Force old last_used_at and run retention cleanup
        with app.state.db.connect() as conn:
            conn.execute("UPDATE repositories SET last_used_at = '2020-01-01T00:00:00+00:00'")
        deleted = app.state.retention_service.cleanup_expired_repositories()
        assert deleted == 1
        assert client.get("/api/v1/repositories", headers=h_u).json()["total"] == 0


def test_concurrent_runs_and_ingest_no_deadlocks_or_crosstalk(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, embedded_worker=True, worker_poll_interval_seconds=0.05)
    app = create_app(cfg, load_models=False)

    with TestClient(app) as client:
        _, raw = ApiKeyRepository(app.state.db).create_key(name="c", scopes=["read", "write"])
        hdr = {"Authorization": f"Bearer {raw}"}

        z1 = _make_zip(
            tmp_path / "alpha.zip",
            'def alpha_fn() -> str:\n    """Alpha function."""\n    return "alpha"\n',
        )
        z2 = _make_zip(
            tmp_path / "beta.zip",
            'def beta_fn() -> str:\n    """Beta function."""\n    return "beta"\n',
        )

        r1 = client.post(
            "/api/v1/repositories/upload",
            files={"file": ("alpha.zip", io.BytesIO(z1), "application/zip")},
            headers=hdr,
        )
        assert r1.status_code == 202
        repo1 = r1.json()["id"]

        # Wait for repo1 ready
        for _ in range(100):
            if client.get(f"/api/v1/repositories/{repo1}", headers=hdr).json()["status"] == "ready":
                break
            time.sleep(0.05)
        assert client.get(f"/api/v1/repositories/{repo1}", headers=hdr).json()["status"] == "ready"

        def _fake_llm(*_args: Any) -> FakeLLM:
            return FakeLLM(
                [
                    AnalystOutput(
                        answer="alpha_fn returns alpha [E1].",
                        claims=[AnalystClaim(statement="Returns alpha.", evidence_ids=["E1"])],
                    )
                ]
            )

        app.state.run_service.llm_factory = _fake_llm

        # Start 2 baseline runs on repo1 AND 1 ingest of repo2 concurrently
        run_ids: list[str] = []
        for q in ("What does alpha_fn do?", "Summarize alpha_fn"):
            rr = client.post(
                f"/api/v1/repositories/{repo1}/runs",
                json={"task_type": "ask", "query": q, "mode": "baseline"},
                headers=hdr,
            )
            assert rr.status_code == 202
            run_ids.append(rr.json()["id"])

        r2 = client.post(
            "/api/v1/repositories/upload",
            files={"file": ("beta.zip", io.BytesIO(z2), "application/zip")},
            headers=hdr,
        )
        assert r2.status_code == 202
        repo2 = r2.json()["id"]

        # Wait for all runs + repo2 ingest to finish
        for _ in range(120):
            r2_st = client.get(f"/api/v1/repositories/{repo2}", headers=hdr).json()["status"]
            run_sts = [
                client.get(f"/api/v1/runs/{rid}", headers=hdr).json()["status"] for rid in run_ids
            ]
            if r2_st == "ready" and all(s == "completed" for s in run_sts):
                break
            time.sleep(0.05)

        assert client.get(f"/api/v1/repositories/{repo2}", headers=hdr).json()["status"] == "ready"
        for rid in run_ids:
            det = client.get(f"/api/v1/runs/{rid}", headers=hdr).json()
            assert det["status"] == "completed"
            assert det["repository_id"] == repo1
