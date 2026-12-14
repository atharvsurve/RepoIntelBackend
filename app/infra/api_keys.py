"""SQLite repository for SHA-256 hashed Bearer API keys.

Raw keys are generated with ``secrets.token_urlsafe(32)`` and returned once on
creation; only ``key_prefix`` and ``SHA-256(raw_key)`` are persisted.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from dataclasses import dataclass

from app.infra.db import AppDatabase, utc_now_iso


@dataclass(frozen=True)
class ApiKeyRecord:
    """Metadata for a stored API key (never contains the raw secret)."""

    id: str
    name: str
    key_prefix: str
    scopes: tuple[str, ...]
    owner_id: str
    revoked_at: str | None
    created_at: str
    last_used_at: str | None


def hash_api_key(raw_key: str) -> str:
    """Return hex SHA-256 digest of a raw Bearer token."""
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


class ApiKeyRepository:
    """CRUD operations over the ``api_keys`` table."""

    def __init__(self, db: AppDatabase) -> None:
        self.db = db

    def create_key(
        self,
        *,
        name: str,
        scopes: list[str] | tuple[str, ...],
        owner_id: str | None = None,
    ) -> tuple[ApiKeyRecord, str]:
        """Create a new API key and return ``(record, raw_key)`` (shown once)."""
        key_id = f"key_{uuid.uuid4().hex[:12]}"
        owner = owner_id or f"usr_{uuid.uuid4().hex[:12]}"
        raw_key = f"ri_{secrets.token_urlsafe(32)}"
        prefix = raw_key[:10]
        digest = hash_api_key(raw_key)
        now = utc_now_iso()
        clean_scopes = tuple(dict.fromkeys(s.strip() for s in scopes if s.strip()))

        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO api_keys
                    (id, name, key_prefix, key_hash, scopes_json, owner_id, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (key_id, name, prefix, digest, json.dumps(list(clean_scopes)), owner, now),
            )
        rec = ApiKeyRecord(
            id=key_id,
            name=name,
            key_prefix=prefix,
            scopes=clean_scopes,
            owner_id=owner,
            revoked_at=None,
            created_at=now,
            last_used_at=None,
        )
        return rec, raw_key

    def authenticate(self, raw_key: str) -> ApiKeyRecord | None:
        """Look up an active (non-revoked) API key by raw token and update ``last_used_at``."""
        digest = hash_api_key(raw_key)
        now = utc_now_iso()
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM api_keys WHERE key_hash = ?",
                (digest,),
            ).fetchone()
            if row is None or row["revoked_at"] is not None:
                return None
            conn.execute(
                "UPDATE api_keys SET last_used_at = ? WHERE id = ?",
                (now, row["id"]),
            )
            return ApiKeyRecord(
                id=str(row["id"]),
                name=str(row["name"]),
                key_prefix=str(row["key_prefix"]),
                scopes=tuple(json.loads(str(row["scopes_json"]))),
                owner_id=str(row["owner_id"]),
                revoked_at=None,
                created_at=str(row["created_at"]),
                last_used_at=now,
            )

    def list_keys(self) -> list[ApiKeyRecord]:
        """List all API keys (without hashes)."""
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM api_keys ORDER BY created_at DESC"
            ).fetchall()
        return [
            ApiKeyRecord(
                id=str(r["id"]),
                name=str(r["name"]),
                key_prefix=str(r["key_prefix"]),
                scopes=tuple(json.loads(str(r["scopes_json"]))),
                owner_id=str(r["owner_id"]),
                revoked_at=str(r["revoked_at"]) if r["revoked_at"] else None,
                created_at=str(r["created_at"]),
                last_used_at=str(r["last_used_at"]) if r["last_used_at"] else None,
            )
            for r in rows
        ]

    def revoke_key(self, key_id: str) -> bool:
        """Revoke an API key by ID; returns True if an active key was revoked."""
        now = utc_now_iso()
        with self.db.connect() as conn:
            cur = conn.execute(
                "UPDATE api_keys SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
                (now, key_id),
            )
            return cur.rowcount > 0
