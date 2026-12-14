"""Cryptographic Supabase JWT validation (JWKS RS256/ES256 and HS256 secret).

Never decodes tokens without signature verification; enforces algorithm allowlist,
issuer, audience, expiration, and non-empty subject (``sub``) claims.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import jwt
from jwt import PyJWKClient

from app.config import Settings

ALLOWED_JWT_ALGORITHMS = ("RS256", "ES256", "HS256")


class JwtValidationError(Exception):
    """Raised when a Bearer JWT fails signature or claim validation."""


@dataclass(frozen=True)
class VerifiedJwtClaims:
    """Validated identity claims extracted from a Supabase access token."""

    sub: str
    email: str
    role: str
    iss: str
    aud: str


class SupabaseJwtVerifier:
    """Verifies Supabase JWTs using JWKS (asymmetric) or JWT secret (HS256)."""

    def __init__(
        self,
        settings: Settings,
        *,
        jwk_client: Any = None,
    ) -> None:
        self.settings = settings
        self._jwk_client = jwk_client
        self._issuer = settings.supabase_jwt_issuer or (
            f"{settings.supabase_url.rstrip('/')}/auth/v1" if settings.supabase_url else None
        )

    def is_configured(self) -> bool:
        """Return True if either Supabase URL (JWKS) or HS256 JWT secret is set."""
        return bool(self.settings.supabase_url or self.settings.supabase_jwt_secret)

    def _get_jwk_client(self) -> Any:
        if self._jwk_client is not None:
            return self._jwk_client
        if not self.settings.supabase_url:
            return None
        jwks_url = f"{self.settings.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
        self._jwk_client = PyJWKClient(jwks_url)
        return self._jwk_client

    def verify(self, token: str) -> VerifiedJwtClaims:
        """Verify signature and standard claims; raise ``JwtValidationError`` on failure."""
        if not self.is_configured():
            raise JwtValidationError("Supabase JWT verification is not configured.")
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise JwtValidationError(f"Malformed JWT header: {exc}") from exc

        alg = str(header.get("alg", ""))
        if alg not in ALLOWED_JWT_ALGORITHMS:
            raise JwtValidationError(f"Unsupported JWT algorithm '{alg}'.")

        try:
            if alg == "HS256":
                if not self.settings.supabase_jwt_secret:
                    raise JwtValidationError("HS256 token received but SUPABASE_JWT_SECRET unset.")
                key: Any = self.settings.supabase_jwt_secret
            else:
                jwk_client = self._get_jwk_client()
                if jwk_client is None:
                    raise JwtValidationError("Asymmetric JWT received but SUPABASE_URL unset.")
                key = jwk_client.get_signing_key_from_jwt(token).key

            decode_kwargs: dict[str, Any] = {
                "algorithms": [alg],
                "audience": self.settings.supabase_jwt_audience,
                "options": {"require": ["exp", "sub", "aud"]},
            }
            if self._issuer:
                decode_kwargs["issuer"] = self._issuer
            payload = jwt.decode(token, key, **decode_kwargs)
        except jwt.PyJWTError as exc:
            raise JwtValidationError(f"Invalid JWT: {exc}") from exc

        sub = str(payload.get("sub", "")).strip()
        if not sub:
            raise JwtValidationError("JWT missing 'sub' claim.")
        email = str(payload.get("email", "")).strip()
        role = str(payload.get("role", "authenticated")).strip()
        iss = str(payload.get("iss", ""))
        aud = str(payload.get("aud", ""))
        return VerifiedJwtClaims(sub=sub, email=email, role=role, iss=iss, aud=aud)
