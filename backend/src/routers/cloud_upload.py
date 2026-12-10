"""Cloud storage router: OAuth, file listing and ingestion from cloud drives.

Providers are Google Drive, Dropbox and OneDrive. Tokens are stored per Supabase
user in `cloud_tokens`; `cloud_sync` remembers which cloud file was ingested last
so `/sync` only re-ingests files that changed.
"""

import base64
import hashlib
import hmac
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import settings, supabase
from ..auth import require_user_id, require_write_access
from ..services.cloud_sync import (
    CloudProviderError,
    exchange_code_for_token,
    get_valid_access_token,
    ingest_cloud_file,
    list_files,
    sync_user_files,
)

router = APIRouter(prefix="/cloud", tags=["cloud"])

# Mega has no drive listing or download API in this workspace yet.
PROVIDERS = ("google", "dropbox", "onedrive")

STATE_TTL_SECONDS = 600


def _state_secret() -> str:
    secret = settings.CLOUD_STATE_SECRET
    if not secret:
        raise HTTPException(
            status_code=500,
            detail="Set CLOUD_STATE_SECRET (or API_KEY) to connect a cloud drive.",
        )
    return secret


def _sign_state(user_id: str) -> str:
    """Bind the OAuth round-trip to a user so the callback needs no bearer token."""
    issued = str(int(time.time()))
    payload = f"{user_id}|{issued}"
    signature = hmac.new(
        _state_secret().encode(), payload.encode(), hashlib.sha256
    ).hexdigest()[:32]
    return base64.urlsafe_b64encode(f"{payload}|{signature}".encode()).decode()


def _verify_state(state: str | None) -> str:
    if not state:
        raise HTTPException(status_code=400, detail="Missing OAuth state.")
    try:
        raw = base64.urlsafe_b64decode(state.encode()).decode()
        user_id, issued, signature = raw.rsplit("|", 2)
        timestamp = int(issued)
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="Invalid OAuth state.")

    payload = f"{user_id}|{issued}"
    expected = hmac.new(
        _state_secret().encode(), payload.encode(), hashlib.sha256
    ).hexdigest()[:32]
    if not hmac.compare_digest(signature, expected):
        raise HTTPException(status_code=400, detail="Invalid OAuth state.")
    if time.time() - timestamp > STATE_TTL_SECONDS:
        raise HTTPException(status_code=400, detail="OAuth state expired; start again.")
    return user_id


def _redirect_uri(provider: str) -> str:
    base = settings.CLOUD_CALLBACK_URL or ""
    if not base:
        raise HTTPException(status_code=500, detail="CLOUD_CALLBACK_URL not configured.")
    return f"{base}/api/cloud/auth/{provider}/callback"


def _provider_config(provider: str) -> dict[str, str]:
    if provider not in PROVIDERS:
        raise HTTPException(status_code=404, detail="Unknown provider.")
    cfg = settings.CLOUD_PROVIDERS.get(provider) or {}
    if not cfg.get("client_id") or not cfg.get("client_secret"):
        raise HTTPException(
            status_code=400, detail=f"Provider {provider} is not configured."
        )
    return cfg


@router.get("/providers")
def list_providers() -> list[dict[str, Any]]:
    """Which drives this deployment can connect."""
    return [
        {
            "id": name,
            "configured": bool(
                cfg.get("client_id") and cfg.get("client_secret")
            ),
        }
        for name in PROVIDERS
        for cfg in [settings.CLOUD_PROVIDERS.get(name) or {}]
    ]


@router.get("/auth/{provider}")
def auth_initiate(
    provider: str,
    user_id: str = Depends(require_user_id),
) -> dict[str, str]:
    """Return the provider's consent URL; `state` carries the signed user id."""
    cfg = _provider_config(provider)
    params = {
        "client_id": cfg["client_id"],
        "redirect_uri": _redirect_uri(provider),
        "response_type": "code",
        "scope": cfg.get("scope", ""),
        "state": _sign_state(user_id),
    }
    if provider == "google":
        params["access_type"] = "offline"
        params["prompt"] = "consent"
    return {"auth_url": f"{cfg['auth_url']}?{urlencode(params)}"}


@router.get("/auth/{provider}/callback")
async def auth_callback(
    provider: str,
    code: str | None = Query(None),
    state: str | None = Query(None),
    error: str | None = Query(None),
) -> dict[str, Any]:
    """OAuth redirect target: exchange the code and store the tokens."""
    if error:
        raise HTTPException(status_code=400, detail=f"OAuth error: {error}")
    user_id = _verify_state(state)
    _provider_config(provider)
    if not code:
        raise HTTPException(status_code=400, detail="Missing OAuth code.")

    try:
        tokens = await exchange_code_for_token(provider, code, _redirect_uri(provider))
    except CloudProviderError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    access_token = tokens.get("access_token")
    if not access_token:
        raise HTTPException(status_code=400, detail="Provider returned no access token.")

    expires_in = int(tokens.get("expires_in") or 3600)
    supabase.upsert(
        "cloud_tokens",
        {
            "user_id": user_id,
            "provider": provider,
            "access_token": access_token,
            "refresh_token": tokens.get("refresh_token") or "",
            "expires_at": datetime.fromtimestamp(
                time.time() + expires_in, tz=timezone.utc
            ).isoformat(),
        },
        on_conflict="user_id,provider",
    )
    return {"status": "connected", "provider": provider}


@router.get("/tokens")
def list_tokens(user_id: str = Depends(require_user_id)) -> list[dict[str, Any]]:
    """Which drives this user has already connected."""
    try:
        rows = supabase.select(
            "cloud_tokens",
            columns="provider,expires_at",
            params={"user_id": f"eq.{user_id}"},
            order="provider.asc",
        )
    except Exception:
        return []
    return rows


@router.get("/files/{provider}")
async def list_provider_files(
    provider: str,
    folder: str | None = Query(None),
    user_id: str = Depends(require_user_id),
) -> list[dict[str, Any]]:
    """Workbooks in a folder of the connected drive."""
    try:
        access_token = await get_valid_access_token(provider, user_id)
        return await list_files(provider, access_token, folder_id=folder)
    except CloudProviderError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/ingest/{provider}/{file_id}")
async def ingest_provider_file(
    provider: str,
    file_id: str,
    name: str | None = Query(None, description="File name; detected from the drive when omitted."),
    replace: bool = Query(True),
    user_id: str = Depends(require_user_id),
    _actor: str = Depends(require_write_access),
) -> dict[str, Any]:
    """Download one cloud workbook and run it through the normal ingest pipeline."""
    try:
        file_name = name
        if not file_name:
            access_token = await get_valid_access_token(provider, user_id)
            files = await list_files(provider, access_token)
            match = next((row for row in files if row["id"] == file_id), None)
            if not match:
                raise HTTPException(status_code=404, detail="File not found in provider.")
            file_name = match["name"]
        return await ingest_cloud_file(provider, file_id, file_name, user_id, replace)
    except CloudProviderError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/sync")
async def sync_all(
    user_id: str = Depends(require_user_id),
    _actor: str = Depends(require_write_access),
) -> list[dict[str, Any]]:
    """Re-ingest every connected drive file whose modified time moved on."""
    return await sync_user_files(user_id)


@router.delete("/tokens/{provider}")
def disconnect_provider(
    provider: str,
    user_id: str = Depends(require_user_id),
    _actor: str = Depends(require_write_access),
) -> dict[str, str]:
    """Forget a connected drive (tokens and sync bookkeeping)."""
    if provider not in PROVIDERS:
        raise HTTPException(status_code=404, detail="Unknown provider.")
    supabase.delete("cloud_tokens", params={"user_id": f"eq.{user_id}", "provider": f"eq.{provider}"})
    supabase.delete("cloud_sync", params={"user_id": f"eq.{user_id}", "provider": f"eq.{provider}"})
    return {"status": "disconnected", "provider": provider}
