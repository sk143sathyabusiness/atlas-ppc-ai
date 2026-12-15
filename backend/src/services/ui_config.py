"""Shared UI settings (sidebar order) stored in the app_settings table.

Exactly one row is used (key = 'sidebar_order', about 1 KB). Reads are
cached in memory for a few minutes so the free Supabase tier sees one tiny
request per Worker isolate per window, not one per page load. When the
table does not exist yet, reads return an empty order and the frontend
keeps its per-browser order; nothing breaks.
"""

import json
import time
from typing import Any

from .. import supabase
from ..supabase import SupabaseError

TABLE = "app_settings"
KEY = "sidebar_order"
CACHE_SECONDS = 300
MAX_ITEMS = 100
MAX_ITEM_LEN = 64
MAX_BYTES = 2048

_cache: dict[str, Any] | None = None
_cache_at = 0.0


def _clean(values: Any) -> list[str]:
    if not isinstance(values, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for value in values:
        if not isinstance(value, str):
            continue
        item = value.strip()[:MAX_ITEM_LEN]
        if not item or item in seen:
            continue
        seen.add(item)
        out.append(item)
        if len(out) >= MAX_ITEMS:
            break
    return out


def clean_order(groups: Any, links: Any) -> dict[str, list[str]]:
    """Validate and cap a sidebar order so the stored row stays tiny."""
    order = {"groups": _clean(groups), "links": _clean(links)}
    if len(json.dumps(order, separators=(",", ":")).encode()) > MAX_BYTES:
        raise ValueError("Sidebar order is too large.")
    return order


def _empty() -> dict[str, Any]:
    return {"groups": [], "links": [], "updated_at": None, "updated_by": "", "shared": False}


def read_sidebar_order() -> dict[str, Any]:
    """Return the shared sidebar order, or an empty order if none is saved."""
    global _cache, _cache_at
    if _cache is not None and time.monotonic() - _cache_at < CACHE_SECONDS:
        return dict(_cache)
    try:
        rows = supabase.select(
            TABLE,
            params={"key": f"eq.{KEY}"},
            limit=1,
        )
    except SupabaseError:
        # Table not created yet (dashboard step still owed): the frontend
        # falls back to its per-browser order instead of an error.
        return _empty()
    if not rows:
        _cache = _empty()
        _cache_at = time.monotonic()
        return dict(_cache)
    row = rows[0]
    value = row.get("value") if isinstance(row.get("value"), dict) else {}
    _cache = {
        "groups": _clean(value.get("groups")),
        "links": _clean(value.get("links")),
        "updated_at": row.get("updated_at"),
        "updated_by": str(row.get("updated_by") or ""),
        "shared": True,
    }
    _cache_at = time.monotonic()
    return dict(_cache)


def save_sidebar_order(groups: Any, links: Any, actor: str) -> dict[str, Any]:
    """Save the shared sidebar order (one upsert, one row)."""
    global _cache, _cache_at
    order = clean_order(groups, links)
    try:
        rows = supabase.upsert(
            TABLE,
            {
                "key": KEY,
                "value": order,
                "updated_by": actor,
            },
            on_conflict="key",
            returning=True,
        )
    except SupabaseError as error:
        raise RuntimeError(
            "Shared sidebar order is not available yet. "
            "Create the app_settings table in the Supabase Table Editor."
        ) from error
    row = rows[0] if rows else {}
    _cache = {
        **order,
        "updated_at": row.get("updated_at"),
        "updated_by": str(row.get("updated_by") or actor),
        "shared": True,
    }
    _cache_at = time.monotonic()
    return dict(_cache)


def reset_sidebar_order(actor: str) -> dict[str, Any]:
    """Clear the shared order so every user gets the default menu again."""
    return save_sidebar_order([], [], actor)
