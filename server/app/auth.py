"""Shared-secret authentication for the local Hub HTTP API.

The Hub is a single-store process, not a multi-user identity system. One
Bearer token gates session, confirmation, report, hook, duty, and handover
routes. `/api/health` stays public so process supervisors can probe liveness
without holding the secret.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import stat
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

from . import config

COOKIE_NAME = "cg_hub_token"
TOKEN_ENV = "CG_API_TOKEN"
MIN_TOKEN_LENGTH = 16
PUBLIC_API_PATHS = frozenset({"/api/health", "/api/auth/login", "/api/auth/status"})

_cached_token: str | None = None


def token_path() -> Path:
    return Path(os.getenv("CG_TOKEN_FILE", str(config.RUNS_DIR / config.TOKEN_FILENAME)))


def reset_token_cache() -> None:
    """Drop the in-process token so tests can rotate CG_API_TOKEN."""
    global _cached_token
    _cached_token = None


def _normalize(value: str | None) -> str:
    return (value or "").strip()


def _read_token_file(path: Path) -> str:
    try:
        return _normalize(path.read_text(encoding="utf-8"))
    except OSError:
        return ""


def _write_token_file(path: Path, token: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(token + "\n", encoding="utf-8")
    try:
        path.chmod(stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass


def current_token() -> str:
    """Return the active Hub token, generating and persisting one if needed."""
    global _cached_token
    if _cached_token:
        return _cached_token

    env_token = _normalize(os.getenv(TOKEN_ENV))
    if env_token:
        if len(env_token) < MIN_TOKEN_LENGTH:
            raise RuntimeError(f"{TOKEN_ENV} must be at least {MIN_TOKEN_LENGTH} characters")
        _cached_token = env_token
        _write_token_file(token_path(), env_token)
        return _cached_token

    path = token_path()
    stored = _read_token_file(path)
    if len(stored) >= MIN_TOKEN_LENGTH:
        _cached_token = stored
        return _cached_token

    generated = secrets.token_urlsafe(32)
    _write_token_file(path, generated)
    _cached_token = generated
    return _cached_token


def tokens_match(provided: str, expected: str) -> bool:
    if not provided or not expected:
        return False
    return hmac.compare_digest(
        hashlib.sha256(provided.encode("utf-8")).digest(),
        hashlib.sha256(expected.encode("utf-8")).digest(),
    )


def extract_token(request: Request) -> str:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return _normalize(request.cookies.get(COOKIE_NAME))


def request_is_authenticated(request: Request) -> bool:
    return tokens_match(extract_token(request), current_token())


def requires_auth(path: str) -> bool:
    return path.startswith("/api/") and path not in PUBLIC_API_PATHS


def unauthorized() -> JSONResponse:
    return JSONResponse(
        {"detail": "unauthorized"},
        status_code=401,
        headers={"WWW-Authenticate": 'Bearer realm="closing-guard-hub"'},
    )


class HubAuthMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)

    async def dispatch(self, request: Request, call_next):
        if request.method == "OPTIONS" or not requires_auth(request.url.path):
            return await call_next(request)
        if request_is_authenticated(request):
            return await call_next(request)
        return unauthorized()


def announce_startup() -> None:
    token = current_token()
    source = TOKEN_ENV if _normalize(os.getenv(TOKEN_ENV)) else str(token_path())
    host = config.hub_bind_host()
    print(f"Closing Guard Hub auth token source: {source}", flush=True)
    if not _normalize(os.getenv(TOKEN_ENV)):
        print(f"Closing Guard Hub API token: {token}", flush=True)
    print(
        "Send Authorization: Bearer <token> on Hub API calls. "
        "The web UI asks for this token once and stores a browser cookie.",
        flush=True,
    )
    if not config.is_loopback_host(host):
        print(
            f"WARNING: Hub bind host is {host}. Keep the API token secret and "
            "do not expose this port to the public internet.",
            flush=True,
        )
