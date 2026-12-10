"""Minimal Supabase (PostgREST) client built on httpx.

Why not supabase-py: this only needs GET/INSERT/UPSERT, and httpx works in
Cloudflare Python Workers as well as in a normal container. The service-role
key is used server-side only and never sent to the browser.
"""

import threading
from typing import Any, Iterable

import httpx

from . import settings


class SupabaseError(RuntimeError):
    """Raised when PostgREST returns a non-2xx response."""


PAGE_SIZE = 1000

# One pooled client per process: TLS handshakes and connections are reused,
# which removes most of the per-request latency when a dashboard fires several
# calls at once. httpx clients are thread-safe, so the threadpool can share it.
_CLIENT: httpx.Client | None = None
_CLIENT_LOCK = threading.Lock()


def _client() -> httpx.Client:
    global _CLIENT
    if _CLIENT is None or _CLIENT.is_closed:
        with _CLIENT_LOCK:
            if _CLIENT is None or _CLIENT.is_closed:
                _CLIENT = httpx.Client(
                    timeout=httpx.Timeout(30.0, connect=8.0),
                    limits=httpx.Limits(
                        max_connections=40,
                        max_keepalive_connections=20,
                        keepalive_expiry=60.0,
                    ),
                    headers={"Accept-Encoding": "gzip, deflate"},
                )
    return _CLIENT


def close() -> None:
    """Release pooled connections (tests and worker teardown)."""
    global _CLIENT
    if _CLIENT is not None and not _CLIENT.is_closed:
        _CLIENT.close()
    _CLIENT = None


def _base_url() -> str:
    if not settings.supabase_configured():
        raise SupabaseError(
            "Supabase is not configured. Set SUPABASE_URL and "
            "SUPABASE_SERVICE_ROLE_KEY in the backend environment."
        )
    return f"{settings.SUPABASE_URL}/rest/v1"


def _headers(prefer: str | None = None) -> dict[str, str]:
    headers = {
        "apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}",
        "Content-Type": "application/json",
    }
    if prefer:
        headers["Prefer"] = prefer
    return headers


def _request(
    method: str,
    table: str,
    *,
    params: dict[str, str] | None = None,
    json: Any = None,
    prefer: str | None = None,
) -> Any:
    url = f"{_base_url()}/{table}"
    try:
        response = _client().request(
            method,
            url,
            params=params,
            json=json,
            headers=_headers(prefer),
        )
    except httpx.HTTPError as error:
        raise SupabaseError(
            f"Could not reach Supabase ({method} {table}): {error}"
        ) from error
    if response.status_code >= 400:
        raise SupabaseError(
            f"{method} {table} failed ({response.status_code}): {response.text[:500]}"
        )
    if not response.content:
        return None
    return response.json()


def select(
    table: str,
    *,
    columns: str = "*",
    params: dict[str, str] | None = None,
    order: str | None = None,
    limit: int | None = None,
    offset: int | None = None,
    paginate: bool = False,
) -> list[dict[str, Any]]:
    """Select rows. With paginate=True, walks the table in 1000-row pages."""
    query: dict[str, str] = {"select": columns}
    if order:
        query["order"] = order
    if params:
        query.update(params)

    if not paginate:
        query["limit"] = str(limit or PAGE_SIZE)
        if offset is not None:
            query["offset"] = str(offset)
        return _request("GET", table, params=query) or []

    rows: list[dict[str, Any]] = []
    offset = 0
    while True:
        query["limit"] = str(PAGE_SIZE)
        query["offset"] = str(offset)
        page = _request("GET", table, params=query) or []
        rows.extend(page)
        if len(page) < PAGE_SIZE:
            break
        offset += PAGE_SIZE
        if limit is not None and len(rows) >= limit:
            break
    return rows[:limit] if limit is not None else rows


def insert(
    table: str,
    rows: dict[str, Any] | Iterable[dict[str, Any]],
    *,
    returning: bool = False,
) -> list[dict[str, Any]]:
    payload = [rows] if isinstance(rows, dict) else list(rows)
    if not payload:
        return []
    prefer = "return=representation" if returning else "return=minimal"
    result = _request("POST", table, json=payload, prefer=prefer)
    return result or []


def upsert(
    table: str,
    rows: dict[str, Any] | Iterable[dict[str, Any]],
    *,
    on_conflict: str,
    returning: bool = False,
) -> list[dict[str, Any]]:
    payload = [rows] if isinstance(rows, dict) else list(rows)
    if not payload:
        return []
    prefer = "resolution=merge-duplicates,return=representation"
    if not returning:
        prefer = "resolution=merge-duplicates,return=minimal"
    result = _request(
        "POST",
        table,
        params={"on_conflict": on_conflict},
        json=payload,
        prefer=prefer,
    )
    return result or []


def update(
    table: str,
    values: dict[str, Any],
    *,
    params: dict[str, str],
    returning: bool = True,
) -> list[dict[str, Any]]:
    prefer = "return=representation" if returning else "return=minimal"
    result = _request("PATCH", table, params=params, json=values, prefer=prefer)
    return result or []


def delete(table: str, *, params: dict[str, str]) -> None:
    _request("DELETE", table, params=params, prefer="return=minimal")


def count(table: str, *, params: dict[str, str] | None = None) -> int:
    query = dict(params or {})
    query["select"] = "id"
    query["limit"] = "1"
    url = f"{_base_url()}/{table}"
    headers = _headers()
    headers["Prefer"] = "count=exact"
    headers["Range-Unit"] = "items"
    headers["Range"] = "0-0"
    try:
        response = _client().get(url, params=query, headers=headers)
    except httpx.HTTPError as error:
        raise SupabaseError(f"Could not reach Supabase (count {table}): {error}") from error
    if response.status_code >= 400:
        raise SupabaseError(f"count {table} failed: {response.text[:300]}")
    content_range = response.headers.get("content-range", "")
    total = content_range.rsplit("/", 1)[-1]
    try:
        return int(total)
    except ValueError:
        return len(response.json() or [])
