"""Phase C security and integration tests for repositories, ingestion, jobs, and search."""

from __future__ import annotations

import io
import socket
import stat
import threading
import zipfile
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.config import Settings
from app.infra.api_keys import ApiKeyRepository
from app.infra.archive import ArchiveSecurityError, safe_extract_zip
from app.infra.git_client import GitCloneResult, GitSecurityError, SafeGitClient, validate_git_url
from app.infra.jobs import JobStore, JobWorker


def _cfg(tmp_path: Path, **overrides: object) -> Settings:
    base: dict[str, object] = {
        "env": "dev",
        "storage_root": tmp_path / "data",
        "embedding_provider": "hash",
        "vector_backend": "faiss",
        "embedded_worker": False,
        "max_request_body_bytes": 5 * 1024 * 1024,
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


def _make_sample_zip(path: Path, *, include_env: bool = True) -> Path:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "sample-main/src/service.py",
            'def greet(name: str) -> str:\n    """Return greeting."""\n    return f"hi {name}"\n',
        )
        zf.writestr("sample-main/assets/logo.png", b"\x89PNG\r\n\x1a\n\x00\x00")
        if include_env:
            zf.writestr("sample-main/.env", "SECRET_KEY=sk-test-12345678901234567890\n")
    return path


def test_git_ssrf_schemes_credentials_and_token_redaction(tmp_path: Path) -> None:
    # Blocked schemes
    for bad_url in (
        "file:///etc/passwd",
        "ssh://git@github.com/org/repo.git",
        "git://github.com/org/repo.git",
        "http://github.com/org/repo.git",
        "https://user:pass@github.com/org/repo.git",
    ):
        with pytest.raises(GitSecurityError):
            validate_git_url(bad_url)

    # Blocked IP literals
    for ip in ("127.0.0.1", "10.0.0.5", "169.254.169.254"):
        with pytest.raises(GitSecurityError):
            validate_git_url(f"https://{ip}/org/repo.git")

    # DNS resolving to private/metadata IP
    def _private_resolver(host: str, port: int, type: int = 0) -> list[Any]:  # noqa: A002
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", port))]

    with pytest.raises(GitSecurityError, match="forbidden IP"):
        validate_git_url("https://evil.example.com/repo.git", resolver=_private_resolver)

    # Host allowlist enforcement
    def _public_resolver(host: str, port: int, type: int = 0) -> list[Any]:  # noqa: A002
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    with pytest.raises(GitSecurityError, match="git_allowed_hosts"):
        validate_git_url(
            "https://other.example.com/repo.git",
            allowed_hosts=["github.com"],
            resolver=_public_resolver,
        )

    # Token redaction on clone error
    client = SafeGitClient(resolver=_public_resolver, timeout_seconds=5.0)
    secret_tok = "ghp_super_secret_token_999"
    with pytest.raises(GitSecurityError) as exc_info:
        client.clone(
            "https://github.com/nonexistent-org-xyz/no-repo.git",
            tmp_path / "dest",
            token=secret_tok,
        )
    assert secret_tok not in str(exc_info.value)


def test_zip_security_blocks_and_safe_extraction(tmp_path: Path) -> None:
    # 1. Zip slip
    z_slip = tmp_path / "slip.zip"
    with zipfile.ZipFile(z_slip, "w") as zf:
        zf.writestr("../../evil.txt", "pwned")
    with pytest.raises(ArchiveSecurityError, match="traversal"):
        safe_extract_zip(z_slip, tmp_path / "out1")

    # 2. Absolute / drive letter
    z_abs = tmp_path / "abs.zip"
    with zipfile.ZipFile(z_abs, "w") as zf:
        zf.writestr("C:/Windows/evil.txt", "pwned")
    with pytest.raises(ArchiveSecurityError, match="absolute/drive"):
        safe_extract_zip(z_abs, tmp_path / "out2")

    # 3. Symlink entry
    z_sym = tmp_path / "sym.zip"
    with zipfile.ZipFile(z_sym, "w") as zf:
        zi = zipfile.ZipInfo("link")
        zi.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(zi, "/etc/passwd")
    with pytest.raises(ArchiveSecurityError, match="symlink"):
        safe_extract_zip(z_sym, tmp_path / "out3")

    # 4. Too many files
    z_many = tmp_path / "many.zip"
    with zipfile.ZipFile(z_many, "w") as zf:
        for i in range(5):
            zf.writestr(f"f{i}.txt", "ok")
    with pytest.raises(ArchiveSecurityError, match="files"):
        safe_extract_zip(z_many, tmp_path / "out4", max_files=3)

    # 5. Zip bomb ratio
    z_bomb = tmp_path / "bomb.zip"
    with zipfile.ZipFile(z_bomb, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("big.txt", "A" * (2 * 1024 * 1024))
    with pytest.raises(ArchiveSecurityError, match="zip bomb"):
        safe_extract_zip(z_bomb, tmp_path / "out5", max_ratio=10.0)


def test_upload_browsing_sandbox_search_context_and_delete_cascade(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = _cfg(tmp_path)
    app = create_app(cfg, load_models=False)
    zip_file = _make_sample_zip(tmp_path / "sample.zip", include_env=True)

    with TestClient(app) as client:
        key_repo = ApiKeyRepository(app.state.db)
        _, key_a = key_repo.create_key(name="user-a", scopes=["read", "write"], owner_id="owner_a")
        _, key_b = key_repo.create_key(name="user-b", scopes=["read", "write"], owner_id="owner_b")
        h_a = {"Authorization": f"Bearer {key_a}"}
        h_b = {"Authorization": f"Bearer {key_b}"}

        # Upload ZIP with Idempotency-Key
        r_up = client.post(
            "/api/v1/repositories/upload",
            files={"file": ("sample.zip", io.BytesIO(zip_file.read_bytes()), "application/zip")},
            headers={**h_a, "Idempotency-Key": "idem-up-1"},
        )
        assert r_up.status_code == 202
        repo_id = r_up.json()["id"]
        assert "Location" in r_up.headers

        # Same Idempotency-Key + same metadata returns original 202
        r_dup = client.post(
            "/api/v1/repositories/upload",
            files={"file": ("sample.zip", io.BytesIO(zip_file.read_bytes()), "application/zip")},
            headers={**h_a, "Idempotency-Key": "idem-up-1"},
        )
        assert r_dup.status_code == 202
        assert r_dup.json()["id"] == repo_id

        # Same Idempotency-Key + different metadata returns 409
        r_diff = client.post(
            "/api/v1/repositories/upload",
            files={"file": ("other.zip", io.BytesIO(zip_file.read_bytes()), "application/zip")},
            headers={**h_a, "Idempotency-Key": "idem-up-1"},
        )
        assert r_diff.status_code == 409
        assert r_diff.json()["code"] == "idempotency_conflict"

        # Run inline worker to finish ingest
        assert app.state.worker.run_once() is True

        r_det = client.get(f"/api/v1/repositories/{repo_id}", headers=h_a)
        assert r_det.status_code == 200
        assert r_det.json()["status"] == "ready"
        assert r_det.json()["stats"]["skipped_sensitive"] >= 1

        # Ownership isolation: key_b cannot read key_a's repository
        assert client.get(f"/api/v1/repositories/{repo_id}", headers=h_b).status_code == 403

        # Files inventory (.env must NOT be listed)
        r_files = client.get(f"/api/v1/repositories/{repo_id}/files", headers=h_a)
        assert r_files.status_code == 200
        paths = [f["relative_path"] for f in r_files.json()["items"]]
        assert "src/service.py" in paths
        assert ".env" not in paths

        # File content sandbox: traversal, .env, and binary blocked; valid file succeeds
        assert (
            client.get(
                f"/api/v1/repositories/{repo_id}/files/content?path=../../secret", headers=h_a
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"/api/v1/repositories/{repo_id}/files/content?path=.env", headers=h_a
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"/api/v1/repositories/{repo_id}/files/content?path=assets/logo.png", headers=h_a
            ).status_code
            == 403
        )
        r_txt = client.get(
            f"/api/v1/repositories/{repo_id}/files/content?path=src/service.py&start_line=1&end_line=3",
            headers=h_a,
        )
        assert r_txt.status_code == 200
        assert "def greet" in r_txt.json()["content"]

        # Map, symbols, relations, graph, search, context
        assert client.get(f"/api/v1/repositories/{repo_id}/map", headers=h_a).status_code == 200
        r_syms = client.get(f"/api/v1/repositories/{repo_id}/symbols?q=greet", headers=h_a)
        assert r_syms.status_code == 200
        sym_id = r_syms.json()["items"][0]["id"]
        assert (
            client.get(
                f"/api/v1/repositories/{repo_id}/symbols/{sym_id}/relations", headers=h_a
            ).status_code
            == 200
        )
        assert client.get(f"/api/v1/repositories/{repo_id}/graph", headers=h_a).status_code == 400
        assert (
            client.get(
                f"/api/v1/repositories/{repo_id}/graph?file_prefix=src/", headers=h_a
            ).status_code
            == 200
        )

        r_srch = client.post(
            f"/api/v1/repositories/{repo_id}/search",
            json={"query": "greet", "k": 5, "mode": "rrf"},
            headers=h_a,
        )
        assert r_srch.status_code == 200
        assert len(r_srch.json()["hits"]) >= 1

        r_ctx = client.post(
            f"/api/v1/repositories/{repo_id}/context",
            json={"query": "How does greet work?", "token_budget": 1000},
            headers=h_a,
        )
        assert r_ctx.status_code == 200
        assert r_ctx.json()["total_token_count"] > 0

        # Delete cascade (workspace dir + DB row removed)
        ws_dir = app.state.storage.paths(repo_id).root
        assert ws_dir.exists()
        r_del = client.delete(f"/api/v1/repositories/{repo_id}", headers=h_a)
        assert r_del.status_code == 202
        assert app.state.worker.run_once() is True
        assert not ws_dir.exists()
        assert client.get(f"/api/v1/repositories/{repo_id}", headers=h_a).status_code == 404


def test_job_atomic_claiming_retry_stuck_recovery_and_lock_conflict(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    app = create_app(cfg, load_models=False)
    with TestClient(app):
        store: JobStore = JobStore(app.state.db)

        # Atomic claiming by 2 concurrent workers: only 1 may claim the job
        job = store.enqueue(job_type="reindex", owner_id="u1", repository_id=None)
        claimed: list[str] = []
        lock = threading.Lock()

        def _claim(wid: str) -> None:
            res = store.claim_next_job(wid)
            if res is not None:
                with lock:
                    claimed.append(wid)

        t1 = threading.Thread(target=_claim, args=("w1",))
        t2 = threading.Thread(target=_claim, args=("w2",))
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        assert len(claimed) == 1

        # Stuck-job recovery puts running job back in queued
        recovered = store.recover_stuck_jobs(requeue=True)
        assert recovered == 1
        assert store.get(job.id).status == "queued"  # type: ignore[union-attr]

        # Failure + retry up to max_attempts
        worker = JobWorker(store, handlers={"reindex": MagicMock(side_effect=RuntimeError("boom"))})
        assert worker.run_once() is True
        assert store.get(job.id).status == "queued"  # type: ignore[union-attr]
        assert worker.run_once() is True
        assert store.get(job.id).status == "failed"  # type: ignore[union-attr]


def test_git_create_mocked_clone_and_repo_lock_conflict(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = _cfg(tmp_path)
    app = create_app(cfg, load_models=False)

    monkeypatch.setattr(
        "app.services.repository_service.validate_git_url",
        lambda url, **kw: url,
    )

    class _FakeGitClient:
        def clone(self, url: str, dest_dir: Path, **kw: Any) -> GitCloneResult:
            (dest_dir / "main.py").write_text("def hello():\n    return 1\n", encoding="utf-8")
            return GitCloneResult(commit_sha="abc1234", branch="main", size_bytes=30)

    with TestClient(app) as client:
        app.state.ingestion_service.git_client = _FakeGitClient()
        _, raw = ApiKeyRepository(app.state.db).create_key(name="dev", scopes=["read", "write"])
        hdr = {"Authorization": f"Bearer {raw}"}
        r_create = client.post(
            "/api/v1/repositories",
            json={"url": "https://github.com/example/demo.git", "token": "secret-tok"},
            headers=hdr,
        )
        assert r_create.status_code == 202
        repo_id = r_create.json()["id"]
        job_id = r_create.json()["job_id"]

        # Conflict when trying to reindex while ingest job is still queued
        r_conflict = client.post(f"/api/v1/repositories/{repo_id}/reindex", headers=hdr)
        assert r_conflict.status_code == 409
        assert r_conflict.json()["code"] == "repository_job_conflict"

        assert app.state.worker.run_once() is True
        r_job = client.get(f"/api/v1/jobs/{job_id}", headers=hdr)
        assert r_job.status_code == 200
        assert r_job.json()["status"] == "succeeded"
