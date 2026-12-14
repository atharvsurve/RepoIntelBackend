"""Phase B unit & integration tests for FastAPI foundations."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient

from app.api.deps import Principal, require_scope
from app.api.main import create_app
from app.api.pagination import PaginationParams, get_pagination
from app.config import Settings, validate_startup_config
from app.infra.api_keys import ApiKeyRepository, hash_api_key
from app.infra.db import AppDatabase, resolve_app_db_path
from app.main import main as cli_main


def _dev_settings(tmp_path: Path, **overrides: object) -> Settings:
    base: dict[str, object] = {
        "env": "dev",
        "storage_root": tmp_path / "data",
        "embedding_provider": "hash",
        "vector_backend": "faiss",
        "max_request_body_bytes": 2048,
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


def test_startup_config_validation_blocks_unsafe_settings(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="AUTH_DISABLED"):
        validate_startup_config(_dev_settings(tmp_path, env="prod", auth_disabled=True))

    with pytest.raises(ValueError, match="ALLOW_LOCAL_PATHS"):
        validate_startup_config(_dev_settings(tmp_path, env="prod", allow_local_paths=True))

    with pytest.raises(ValueError, match="Wildcard CORS"):
        validate_startup_config(
            _dev_settings(tmp_path, cors_origins=["*"], cors_allow_credentials=True)
        )

    with pytest.raises(ValueError, match="REPOINTEL_ALLOW_CLOUD=true"):
        validate_startup_config(
            _dev_settings(
                tmp_path,
                allow_cloud=True,
                gemini_api_key=None,
                openrouter_api_key=None,
                pinecone_api_key=None,
            )
        )


def test_app_database_migrations_and_pragmas(tmp_path: Path) -> None:
    cfg = _dev_settings(tmp_path)
    db = AppDatabase(resolve_app_db_path(cfg))
    assert db.user_version() == 2
    with db.connect() as conn:
        fk = conn.execute("PRAGMA foreign_keys").fetchone()[0]
        jm = conn.execute("PRAGMA journal_mode").fetchone()[0]
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    assert fk == 1
    assert str(jm).lower() == "wal"
    assert {
        "repositories",
        "jobs",
        "runs",
        "run_events",
        "api_keys",
        "idempotency_keys",
        "usage",
    }.issubset(tables)


def test_api_key_lifecycle_and_cli(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("REPOINTEL_STORAGE_ROOT", str(tmp_path / "data"))
    assert cli_main(["api-key", "create", "--name", "ci-key", "--scopes", "read,write"]) == 0
    created = json.loads(capsys.readouterr().out)
    raw_key = created["api_key"]
    assert raw_key.startswith("ri_")
    assert hash_api_key(raw_key) != raw_key

    assert cli_main(["api-key", "list"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert len(listed) == 1
    assert "api_key" not in listed[0]

    assert cli_main(["api-key", "revoke", "--id", created["id"]]) == 0
    capsys.readouterr()

    db = AppDatabase(resolve_app_db_path(_dev_settings(tmp_path)))
    assert ApiKeyRepository(db).authenticate(raw_key) is None


def test_health_auth_problem_json_body_limit_and_pagination(tmp_path: Path) -> None:
    cfg = _dev_settings(tmp_path)
    app = create_app(cfg, load_models=False)

    @app.get("/api/v1/_test/protected")
    def _protected(
        params: PaginationParams = Depends(get_pagination),  # noqa: B008
        principal: Principal = Depends(require_scope("write")),  # noqa: B008
    ) -> dict[str, object]:
        return {"owner": principal.owner_id, "limit": params.limit, "offset": params.offset}

    with TestClient(app) as client:
        # Health live & ready
        r_live = client.get("/api/v1/health/live", headers={"X-Request-ID": "req_custom_1"})
        assert r_live.status_code == 200
        assert r_live.headers["X-Request-ID"] == "req_custom_1"
        assert r_live.headers["X-Content-Type-Options"] == "nosniff"

        r_ready = client.get("/api/v1/health/ready")
        assert r_ready.status_code == 200
        assert r_ready.json()["status"] == "ready"

        # 503 when model not ready
        app.state.model_ready = False
        assert client.get("/api/v1/health/ready").status_code == 503
        app.state.model_ready = True

        # 401 missing key -> problem+json
        r_unauth = client.get("/api/v1/_test/protected")
        assert r_unauth.status_code == 401
        assert r_unauth.headers["content-type"].startswith("application/problem+json")
        body = r_unauth.json()
        assert body["code"] == "unauthorized"
        assert body["request_id"].startswith("req_")

        # Create read-only key -> 403 forbidden on write route
        repo = ApiKeyRepository(app.state.db)
        _, read_raw = repo.create_key(name="reader", scopes=["read"])
        r_forbid = client.get(
            "/api/v1/_test/protected",
            headers={"Authorization": f"Bearer {read_raw}"},
        )
        assert r_forbid.status_code == 403
        assert r_forbid.json()["code"] == "forbidden"

        # Valid write key + pagination bounds
        _, write_raw = repo.create_key(name="writer", scopes=["read", "write"])
        r_ok = client.get(
            "/api/v1/_test/protected?limit=10&offset=5",
            headers={"Authorization": f"Bearer {write_raw}"},
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["limit"] == 10

        r_bad_page = client.get(
            "/api/v1/_test/protected?limit=999",
            headers={"Authorization": f"Bearer {write_raw}"},
        )
        assert r_bad_page.status_code == 422
        assert r_bad_page.json()["code"] == "validation_error"

        # 413 body limit
        r_big = client.post(
            "/api/v1/health/live",
            content=b"x" * 4096,
            headers={"Content-Length": "4096"},
        )
        assert r_big.status_code == 413
        assert r_big.json()["code"] == "payload_too_large"


def test_dev_auth_disabled_allows_without_header(tmp_path: Path) -> None:
    cfg = _dev_settings(tmp_path, auth_disabled=True)
    app = create_app(cfg, load_models=False)

    @app.get("/api/v1/_test/who")
    def _who(principal: Principal = Depends(require_scope("admin"))) -> dict[str, str]:  # noqa: B008
        return {"owner": principal.owner_id}

    with TestClient(app) as client:
        r = client.get("/api/v1/_test/who")
        assert r.status_code == 200
        assert r.json()["owner"] == "dev"
