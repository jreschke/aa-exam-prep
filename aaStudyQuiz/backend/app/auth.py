"""
Verifies Supabase Auth JWTs on incoming requests and resolves a `user_id`,
per FR-020: every quiz/dispute/mastery operation requires a resolved user
identity. This module does NOT implement sign-up/login itself (Supabase
Auth handles that on the frontend) - it only verifies the token Supabase
issues.

Newer Supabase projects sign tokens with asymmetric "JWT Signing Keys"
(ES256/RS256), verified via a JWKS endpoint - NOT the legacy shared HS256
secret. This checks the token's header for a `kid`: if present, it's a
JWKS-signed token, verified against a key fetched from Supabase's JWKS
endpoint (cached in memory, keyed by `kid`, since these rotate
infrequently - a `kid` miss re-fetches at most once every 30 seconds, to
pick up a freshly rotated key without letting made-up `kid`s hammer
Supabase); if absent,
it falls back to the legacy shared-secret HS256 path for projects that
haven't migrated. Supporting both means this doesn't silently break for
either generation of Supabase project.
"""
import time
from typing import Any

import httpx
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import jwt
from jose.exceptions import JOSEError

from app.config import settings

bearer_scheme = HTTPBearer()

_JWKS_CACHE_TTL_SECONDS = 3600
_JWKS_MIN_REFETCH_SECONDS = 30
# -inf, not 0.0: a freshly booted machine's monotonic clock can read under 30 seconds.
_jwks_cache: dict[str, Any] = {"keys": [], "fetched_at": float("-inf")}


async def _fetch_jwks() -> list[dict]:
    async with httpx.AsyncClient(timeout=5.0) as client:
        response = await client.get(f"{settings.supabase_url}/auth/v1/.well-known/jwks.json")
        response.raise_for_status()
    return response.json().get("keys", [])


async def _get_jwk_for_kid(kid: str) -> dict | None:
    now = time.monotonic()
    cache_age = now - _jwks_cache["fetched_at"]

    if cache_age < _JWKS_CACHE_TTL_SECONDS:
        cached = next((k for k in _jwks_cache["keys"] if k.get("kid") == kid), None)
        if cached is not None or cache_age < _JWKS_MIN_REFETCH_SECONDS:
            return cached

    # Cache stale, or a kid we don't know - possibly a freshly rotated key.
    keys = await _fetch_jwks()
    _jwks_cache["keys"] = keys
    _jwks_cache["fetched_at"] = now
    return next((k for k in keys if k.get("kid") == kid), None)


async def get_current_user_id(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
) -> str:
    token = credentials.credentials

    try:
        header = jwt.get_unverified_header(token)
    except JOSEError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        ) from exc

    kid = header.get("kid")

    try:
        if kid:
            try:
                jwk = await _get_jwk_for_kid(kid)
            except httpx.HTTPError as exc:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Could not verify token right now"
                ) from exc
            if jwk is None:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
            payload = jwt.decode(token, jwk, algorithms=["ES256", "RS256"], audience="authenticated")
        else:
            # An empty HS256 key would let anyone sign a valid token.
            if not settings.supabase_jwt_secret.strip():
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
            payload = jwt.decode(
                token,
                settings.supabase_jwt_secret,
                algorithms=["HS256"],
                audience="authenticated",
            )
    except JOSEError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        ) from exc

    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token missing subject claim",
        )
    return user_id


def is_admin(user_id: str) -> bool:
    """True for ids listed in ADMIN_USER_IDS. If the setting is blank, nobody is an admin."""
    return user_id in {admin_id.strip() for admin_id in settings.admin_user_ids.split(",") if admin_id.strip()}


async def require_admin(user_id: str = Depends(get_current_user_id)) -> str:
    if not is_admin(user_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    return user_id
