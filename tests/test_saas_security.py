"""Security regression tests for Supabase JWT auth, RBAC, IDOR, audit logs, and ObjectStore."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.config import Settings
from app.infra.jwt_auth import JwtValidationError, SupabaseJwtVerifier
from app.infra.object_store import LocalObjectStore


def _make_hs256_token(
    secret: str,
    *,
    sub: str = "user-uuid-1",
    email: str = "alice@example.com",
    iss: str = "https://proj.supabase.co/auth/v1",
    aud: str = "authenticated",
    exp_offset: int = 3600,
) -> str:
    now = int(time.time())
    payload = {
        "sub": sub,
        "email": email,
        "role": "authenticated",
        "iss": iss,
        "aud": aud,
        "iat": now,
        "exp": now + exp_offset,
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def test_jwt_validation_hs256_and_rs256_and_rejections() -> None:
    secret = "test-super-secret-jwt-key-with-32-bytes!"
    cfg = Settings(
        env="dev",
        supabase_url="https://proj.supabase.co",
        supabase_jwt_secret=secret,
    )
    verifier = SupabaseJwtVerifier(cfg)

    # 1. Valid HS256
    tok = _make_hs256_token(secret)
    claims = verifier.verify(tok)
    assert claims.sub == "user-uuid-1"
    assert claims.email == "alice@example.com"

    # 2. Expired
    with pytest.raises(JwtValidationError):
        verifier.verify(_make_hs256_token(secret, exp_offset=-60))

    # 3. Wrong issuer
    with pytest.raises(JwtValidationError):
        verifier.verify(_make_hs256_token(secret, iss="https://evil.example.com/auth/v1"))

    # 4. Wrong audience
    with pytest.raises(JwtValidationError):
        verifier.verify(_make_hs256_token(secret, aud="wrong-aud"))

    # 5. Invalid signature
    with pytest.raises(JwtValidationError):
        verifier.verify(_make_hs256_token("wrong-secret-key-with-32-bytes-long!"))

    # 6. alg=none rejected
    none_tok = jwt.encode(
        {"sub": "x", "aud": "authenticated", "exp": int(time.time()) + 60}, "", algorithm="none"
    )
    with pytest.raises(JwtValidationError):
        verifier.verify(none_tok)

    # 7. Valid RS256 via JWKS client
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub = priv.public_key()

    class _FakeSigningKey:
        key = pub

    class _FakeJwkClient:
        def get_signing_key_from_jwt(self, _t: str) -> Any:
            return _FakeSigningKey()

    rs_verifier = SupabaseJwtVerifier(cfg, jwk_client=_FakeJwkClient())
    rs_tok = jwt.encode(
        {
            "sub": "rs-user-1",
            "email": "bob@example.com",
            "iss": "https://proj.supabase.co/auth/v1",
            "aud": "authenticated",
            "exp": int(time.time()) + 3600,
        },
        priv,
        algorithm="RS256",
    )
    rs_claims = rs_verifier.verify(rs_tok)
    assert rs_claims.sub == "rs-user-1"


def test_workspaces_rbac_idor_audit_and_security_headers(tmp_path: Path) -> None:
    secret = "test-super-secret-jwt-key-with-32-bytes!"
    cfg = Settings(
        env="dev",
        storage_root=tmp_path / "data",
        embedding_provider="hash",
        vector_backend="faiss",
        embedded_worker=False,
        supabase_url="https://proj.supabase.co",
        supabase_jwt_secret=secret,
    )
    app = create_app(cfg, load_models=False)

    alice_tok = _make_hs256_token(secret, sub="alice", email="a@x.com")
    alice_hdr = {"Authorization": f"Bearer {alice_tok}"}
    bob_hdr = {"Authorization": f"Bearer {_make_hs256_token(secret, sub='bob', email='b@x.com')}"}
    eve_hdr = {"Authorization": f"Bearer {_make_hs256_token(secret, sub='eve', email='e@x.com')}"}

    with TestClient(app) as client:
        # Missing token -> 401 + security headers present
        r_unauth = client.get("/api/v1/auth/me")
        assert r_unauth.status_code == 401
        assert r_unauth.headers.get("X-Content-Type-Options") == "nosniff"
        assert r_unauth.headers.get("X-Frame-Options") == "DENY"

        # /auth/me provisions personal workspace
        me = client.get("/api/v1/auth/me", headers=alice_hdr)
        assert me.status_code == 200
        assert me.json()["user_id"] == "alice"
        assert len(me.json()["workspaces"]) >= 1

        # Alice creates a team workspace
        r_ws = client.post("/api/v1/workspaces", json={"name": "Acme Eng"}, headers=alice_hdr)
        assert r_ws.status_code == 201
        ws_id = r_ws.json()["id"]

        # Eve (non-member) cannot read workspace (IDOR blocked -> 403)
        assert client.get(f"/api/v1/workspaces/{ws_id}", headers=eve_hdr).status_code == 403
        assert client.get(f"/api/v1/workspaces/{ws_id}/members", headers=eve_hdr).status_code == 403

        # Alice adds Bob as VIEWER -> Bob can read workspace, cannot update or view audit logs
        r_add = client.post(
            f"/api/v1/workspaces/{ws_id}/members",
            json={"user_id": "bob", "role": "VIEWER"},
            headers=alice_hdr,
        )
        assert r_add.status_code == 200
        assert client.get(f"/api/v1/workspaces/{ws_id}", headers=bob_hdr).status_code == 200
        assert (
            client.patch(
                f"/api/v1/workspaces/{ws_id}", json={"name": "Hacked"}, headers=bob_hdr
            ).status_code
            == 403
        )
        assert (
            client.get(f"/api/v1/workspaces/{ws_id}/audit-logs", headers=bob_hdr).status_code
            == 403
        )

        # Promote Bob to ADMIN -> Bob can rename & view audit logs, cannot promote OWNER
        assert (
            client.post(
                f"/api/v1/workspaces/{ws_id}/members",
                json={"user_id": "bob", "role": "ADMIN"},
                headers=alice_hdr,
            ).status_code
            == 200
        )
        assert (
            client.patch(
                f"/api/v1/workspaces/{ws_id}", json={"name": "Acme Corp"}, headers=bob_hdr
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/workspaces/{ws_id}/members",
                json={"user_id": "eve", "role": "OWNER"},
                headers=bob_hdr,
            ).status_code
            == 403
        )
        assert client.delete(f"/api/v1/workspaces/{ws_id}", headers=bob_hdr).status_code == 403

        # Audit logs recorded without leaking secrets
        app.state.audit_store.record(
            workspace_id=ws_id,
            actor_id="alice",
            action="secret.test",
            resource_type="repo",
            metadata={"note": "ghp_1234567890abcdefghij1234567890abcd"},
        )
        logs = client.get(f"/api/v1/workspaces/{ws_id}/audit-logs", headers=bob_hdr)
        assert logs.status_code == 200
        assert "ghp_" not in logs.text
        assert "[REDACTED:" in logs.text


def test_local_object_store_isolation(tmp_path: Path) -> None:
    store = LocalObjectStore(tmp_path / "obj")
    store.put_bytes("ws1/repo1/archive.zip", b"zipbytes")
    assert store.get_bytes("ws1/repo1/archive.zip") == b"zipbytes"
    with pytest.raises(ValueError):
        store.put_bytes("../../etc/passwd", b"x")
    assert store.delete_prefix("ws1/repo1") == 1
