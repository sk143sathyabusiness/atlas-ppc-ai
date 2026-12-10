"""Write access control: a Supabase user token, or the legacy API key."""

import httpx
from fastapi import Header, HTTPException, status

from . import settings


def _bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def _supabase_user(token: str) -> dict:
    if not settings.supabase_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase is not configured on the backend.",
        )
    try:
        response = httpx.get(
            f"{settings.SUPABASE_URL}/auth/v1/user",
            headers={
                "apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
                "Authorization": f"Bearer {token}",
            },
            timeout=8.0,
        )
    except httpx.HTTPError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not verify the session with Supabase.",
        ) from error
    if response.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Your session has expired. Sign in again.",
        )
    return response.json()


def require_user_id(
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None),
) -> str:
    """Return the Supabase user id for per-user data (cloud tokens).

    Local development (AUTH_REQUIRED=false) and the API key have no user, so
    they resolve to a shared "local" bucket.
    """
    if not settings.AUTH_REQUIRED:
        return "local"
    if settings.API_KEY and x_api_key == settings.API_KEY:
        return "local"

    token = _bearer_token(authorization)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sign in to change production data.",
        )
    user = _supabase_user(token)
    return str(user.get("id") or user.get("email") or "user")


def require_write_access(
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None),
) -> str:
    """Return the actor recorded on writes.

    Local development (AUTH_REQUIRED=false) is open. In production a valid
    Supabase bearer token is required; an API key remains accepted for scripts.
    """
    if not settings.AUTH_REQUIRED:
        return "local"
    if settings.API_KEY and x_api_key == settings.API_KEY:
        return "api-key"

    token = _bearer_token(authorization)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sign in to change production data.",
        )
    user = _supabase_user(token)
    return str(user.get("email") or user.get("id") or "user")
