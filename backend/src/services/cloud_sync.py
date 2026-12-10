"""Cloud storage synchronization service.

Downloads files from cloud providers and ingests them via the existing pipeline.
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from .. import settings, supabase
from ..services.ingest import ingest_workbook, source_from_filename


class CloudProviderError(Exception):
    pass


async def exchange_code_for_token(provider: str, code: str, redirect_uri: str) -> dict[str, Any]:
    cfg = settings.CLOUD_PROVIDERS.get(provider)
    if not cfg or not cfg.get("client_id") or not cfg.get("client_secret"):
        raise CloudProviderError(f"Provider {provider} not configured")

    data = {
        "code": code,
        "client_id": cfg["client_id"],
        "client_secret": cfg["client_secret"],
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(cfg["token_url"], data=data)
        resp.raise_for_status()
        return resp.json()


async def refresh_access_token(provider: str, refresh_token: str) -> dict[str, Any]:
    cfg = settings.CLOUD_PROVIDERS.get(provider)
    if not cfg or not cfg.get("client_id") or not cfg.get("client_secret"):
        raise CloudProviderError(f"Provider {provider} not configured")

    data = {
        "refresh_token": refresh_token,
        "client_id": cfg["client_id"],
        "client_secret": cfg["client_secret"],
        "grant_type": "refresh_token",
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(cfg["token_url"], data=data)
        resp.raise_for_status()
        return resp.json()


async def get_valid_access_token(provider: str, user_id: str) -> str:
    """Get a valid access token for the user, refreshing if needed."""
    tokens = supabase.select(
        "cloud_tokens",
        columns="*",
        params={"provider": f"eq.{provider}", "user_id": f"eq.{user_id}"},
        limit=1,
    )
    if not tokens:
        raise CloudProviderError("No token found for user")

    token_row = tokens[0]
    access_token = token_row["access_token"]
    refresh_token = token_row["refresh_token"]
    expires_at = token_row.get("expires_at")

    if expires_at and datetime.fromisoformat(expires_at.replace("Z", "+00:00")) > datetime.now(timezone.utc):
        return access_token

    if not refresh_token:
        raise CloudProviderError("Token expired and no refresh token available")

    new_tokens = await refresh_access_token(provider, refresh_token)
    new_access = new_tokens["access_token"]
    new_refresh = new_tokens.get("refresh_token", refresh_token)
    new_expires = datetime.now(timezone.utc).timestamp() + new_tokens.get("expires_in", 3600)

    supabase.update(
        "cloud_tokens",
        {
            "access_token": new_access,
            "refresh_token": new_refresh,
            "expires_at": datetime.fromtimestamp(new_expires, tz=timezone.utc).isoformat(),
        },
        params={"id": f"eq.{token_row['id']}"},
    )

    return new_access


async def list_files_google(access_token: str, folder_id: str | None = None) -> list[dict[str, Any]]:
    params = {
        "q": "mimeType='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' or mimeType='application/vnd.ms-excel.sheet.binary.macroEnabled.12' or mimeType='application/vnd.ms-excel'",
        "fields": "files(id,name,modifiedTime,size,parents)",
        "pageSize": 100,
    }
    if folder_id:
        params["q"] += f" and '{folder_id}' in parents"

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(
            "https://www.googleapis.com/drive/v3/files",
            headers={"Authorization": f"Bearer {access_token}"},
            params=params,
        )
        resp.raise_for_status()
        data = resp.json()
        return data.get("files", [])


async def list_files_dropbox(access_token: str, path: str = "") -> list[dict[str, Any]]:
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            "https://api.dropboxapi.com/2/files/list_folder",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
            json={"path": path, "recursive": False},
        )
        resp.raise_for_status()
        data = resp.json()
        entries = data.get("entries", [])
        return [
            {
                "id": entry["id"],
                "name": entry["name"],
                "modifiedTime": entry["server_modified"],
                "size": entry["size"],
            }
            for entry in entries
            if entry.get(".tag") == "file"
            and entry["name"].lower().endswith((".xlsx", ".xlsm", ".xlsb"))
        ]


async def list_files_onedrive(access_token: str, item_id: str = "root") -> list[dict[str, Any]]:
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(
            f"https://graph.microsoft.com/v1.0/me/drive/items/{item_id}/children",
            headers={"Authorization": f"Bearer {access_token}"},
            params={
                "$filter": "file ne null",
                "$select": "id,name,lastModifiedDateTime,size,file",
            },
        )
        resp.raise_for_status()
        data = resp.json()
        return [
            {
                "id": item["id"],
                "name": item["name"],
                "modifiedTime": item["lastModifiedDateTime"],
                "size": item["size"],
            }
            for item in data.get("value", [])
            if item.get("file") and item["name"].lower().endswith((".xlsx", ".xlsm", ".xlsb"))
        ]


async def download_file_google(access_token: str, file_id: str) -> bytes:
    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.get(
            f"https://www.googleapis.com/drive/v3/files/{file_id}?alt=media",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        resp.raise_for_status()
        return resp.content


async def download_file_dropbox(access_token: str, file_id: str) -> bytes:
    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.post(
            "https://content.dropboxapi.com/2/files/download",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Dropbox-API-Arg": json.dumps({"path": file_id}),
            },
        )
        resp.raise_for_status()
        return resp.content


async def download_file_onedrive(access_token: str, file_id: str) -> bytes:
    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.get(
            f"https://graph.microsoft.com/v1.0/me/drive/items/{file_id}/content",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        resp.raise_for_status()
        return resp.content


async def download_file(provider: str, access_token: str, file_id: str) -> bytes:
    downloaders = {
        "google": download_file_google,
        "dropbox": download_file_dropbox,
        "onedrive": download_file_onedrive,
    }
    downloader = downloaders.get(provider)
    if not downloader:
        raise CloudProviderError(f"No downloader for provider {provider}")
    return await downloader(access_token, file_id)


async def list_files(
    provider: str, access_token: str, folder_id: str | None = None
) -> list[dict[str, Any]]:
    """List workbooks in one folder; each provider names its folder argument differently."""
    if provider == "google":
        return await list_files_google(access_token, folder_id)
    if provider == "dropbox":
        return await list_files_dropbox(access_token, folder_id or "")
    if provider == "onedrive":
        return await list_files_onedrive(access_token, folder_id or "root")
    raise CloudProviderError(f"No lister for provider {provider}")


async def ingest_cloud_file(
    provider: str,
    file_id: str,
    file_name: str,
    user_id: str,
    replace: bool = True,
) -> dict[str, Any]:
    """Download a cloud file and ingest it."""
    access_token = await get_valid_access_token(provider, user_id)
    data = await download_file(provider, access_token, file_id)

    detected = source_from_filename(Path(file_name))
    if not detected:
        raise CloudProviderError(
            f"Could not detect source from filename '{file_name}'. "
            "Include Yarn, YD, WVG, Greige, FDFP, Factory Plan or Meeting in the file name."
        )

    return ingest_workbook(data, file_name=file_name, source=detected, replace=replace)


async def sync_user_files(user_id: str) -> list[dict[str, Any]]:
    """Poll all configured providers for file changes and re-ingest if modified."""
    tokens = supabase.select(
        "cloud_tokens",
        columns="*",
        params={"user_id": f"eq.{user_id}"},
    )

    results = []
    for token_row in tokens:
        provider = token_row["provider"]
        try:
            access_token = await get_valid_access_token(provider, user_id)
            files = await list_files(provider, access_token)

            for file_info in files:
                cloud_file_id = file_info["id"]
                last_modified = file_info.get("modifiedTime")
                file_name = file_info["name"]

                if not last_modified:
                    continue

                existing = supabase.select(
                    "cloud_sync",
                    columns="*",
                    params={
                        "user_id": f"eq.{user_id}",
                        "provider": f"eq.{provider}",
                        "cloud_file_id": f"eq.{cloud_file_id}",
                    },
                    limit=1,
                )

                if existing:
                    stored_modified = existing[0].get("last_modified")
                    if stored_modified and stored_modified >= last_modified:
                        continue

                result = await ingest_cloud_file(provider, cloud_file_id, file_name, user_id)
                results.append(result)

                supabase.upsert(
                    "cloud_sync",
                    {
                        "user_id": user_id,
                        "provider": provider,
                        "cloud_file_id": cloud_file_id,
                        "last_modified": last_modified,
                        "last_ingested": datetime.now(timezone.utc).isoformat(),
                        "upload_batch_id": result["upload_id"],
                    },
                    on_conflict="user_id,provider,cloud_file_id",
                )

        except Exception as e:
            results.append({"provider": provider, "error": str(e)})

    return results