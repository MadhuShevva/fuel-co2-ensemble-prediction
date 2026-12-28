"""Verify the access token that the browser got from Supabase. The user id is the token's `sub`; nothing else is trusted."""
from __future__ import annotations

import re

from typing import Protocol

import jwt

from .errors import ApiError


class Verifier(Protocol):
    def user_id(self, token: str) -> str: ...


def _unauthorised() -> ApiError:
    return ApiError("unauthorised", "Please sign in again to continue.")


class JwtVerifier:
    """Checks signature, expiry and audience. `key` is a secret (HS256), a PEM public key, or an object with get_signing_key_from_jwt (JWKS)."""

    def __init__(self, key, algorithms: list[str], audience: str = "authenticated", issuer: str | None = None, leeway_s: int = 10):
        self.key, self.algorithms, self.audience, self.issuer, self.leeway = key, algorithms, audience, issuer, leeway_s

    def user_id(self, token: str) -> str:
        try:
            key = self.key.get_signing_key_from_jwt(token).key if hasattr(self.key, "get_signing_key_from_jwt") else self.key
            claims = jwt.decode(token, key, algorithms=self.algorithms, audience=self.audience, issuer=self.issuer, leeway=self.leeway,
                                options={"require": ["exp", "sub"]})
        except Exception:                                          # bad signature, expired, wrong audience, unknown key, malformed: all the same to the caller
            raise _unauthorised() from None
        sub = claims.get("sub")
        if not isinstance(sub, str) or not sub or len(sub) > 64:
            raise _unauthorised()
        return sub


class DevVerifier:
    """Development only ("Bearer dev:<user>"); Settings refuses AUTH_MODE=dev in production."""

    def user_id(self, token: str) -> str:
        if not token.startswith("dev:") or not (1 < len(token) < 70):
            raise _unauthorised()
        return token[4:]


class LocalVerifier:
    """A personal install ("Bearer local:<name>"): there are no passwords, the name only keeps one person's cars apart from another's on the same computer.
    Settings refuses it in production unless ALLOW_LOCAL_AUTH=1, and the compose file publishes the port on 127.0.0.1 only."""

    def user_id(self, token: str) -> str:
        name = token[6:] if token.startswith("local:") else ""
        if not re.fullmatch(r"[a-z0-9_-]{1,32}", name):
            raise _unauthorised()
        return name


def from_settings(s) -> Verifier:
    if s.auth_mode == "dev":
        return DevVerifier()
    if s.auth_mode == "local":
        return LocalVerifier()
    if s.auth_mode == "secret":
        if not s.jwt_secret:
            raise RuntimeError("AUTH_MODE=secret needs SUPABASE_JWT_SECRET")
        return JwtVerifier(s.jwt_secret, ["HS256"], s.jwt_audience)
    if s.auth_mode == "jwks":
        if not s.supabase_url:
            raise RuntimeError("AUTH_MODE=jwks needs SUPABASE_URL")
        base = s.supabase_url.rstrip("/")
        return JwtVerifier(jwt.PyJWKClient(f"{base}/auth/v1/.well-known/jwks.json", cache_keys=True), ["ES256", "RS256"], s.jwt_audience, issuer=f"{base}/auth/v1")
    raise RuntimeError(f"unknown AUTH_MODE {s.auth_mode!r}")
