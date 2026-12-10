"""Redis-backed fact page cache.

Keeps the large fact tables in gzipped pages in Redis so a dashboard request
reads them with a single MGET instead of 60 paginated Supabase fetches.
"""

import time
from typing import Any

from .. import redis_cache, settings, supabase

MASTER_COLUMNS = (
    "id,order_no,order_key,design_no,design_key,buyer,product,size,colour,"
    "po_qty,shipped_qty,ex_factory,pp_meeting_date,process_raw,processes,"
    "delivery_week"
)
PROCESS_COLUMNS = (
    "id,source,order_no,order_key,design_no,design_key,buyer,product,size,"
    "colour,process_name,order_qty,received_qty,issue_qty,delivered_qty,"
    "balance_qty,commitment_date,actual_date,status"
)

READY_KEY = "atlas:facts:v1:ready"
MASTER_PREFIX = "atlas:facts:v1:m:"
PROCESS_PREFIX = "atlas:facts:v1:p:"
MAX_WARM_PAGES = 25

_TABLES = {
    "fact_master": (MASTER_PREFIX, MASTER_COLUMNS),
    "fact_process": (PROCESS_PREFIX, PROCESS_COLUMNS),
}


def _keys(prefix: str, count: int) -> list[str]:
    return [f"{prefix}{index}" for index in range(count)]


def status() -> dict[str, Any]:
    result: dict[str, Any] = {
        "enabled": redis_cache.configured(),
        "connected": False,
        "ready": False,
        "stale": False,
        "master_pages": 0,
        "process_pages": 0,
        "age_seconds": None,
    }
    if not result["enabled"]:
        return result
    try:
        result["connected"] = redis_cache.ping()
        ready = redis_cache.get_json(READY_KEY) or {}
        result["master_pages"] = int(ready.get("master", 0))
        result["process_pages"] = int(ready.get("process", 0))
        updated = float(ready.get("at", 0))
        result["age_seconds"] = int(time.time() - updated) if updated else None
        result["ready"] = bool(
            updated and result["master_pages"] > 0 and result["process_pages"] > 0
        )
        result["stale"] = bool(
            updated and time.time() - updated > settings.REDIS_READY_TTL_SECONDS
        )
    except Exception as error:
        result["error"] = str(error)
    return result


def read_table(table: str) -> list[dict] | None:
    if table not in _TABLES or not redis_cache.configured():
        return None
    try:
        ready = redis_cache.get_json(READY_KEY)
        if not ready:
            return None
        prefix = _TABLES[table][0]
        count = int(ready["master"] if table == "fact_master" else ready["process"])
        if count < 1:
            return None
        pages = redis_cache.mget(_keys(prefix, count))
        return [
            row
            for page in redis_cache.decode_json_pages(pages)
            for row in page
        ]
    except Exception:
        return None


def read() -> tuple[list[dict], list[dict]] | None:
    if not redis_cache.configured():
        return None
    master = read_table("fact_master")
    process = read_table("fact_process")
    if master is None or process is None:
        return None
    return master, process


def warm(table: str, offset: int, pages: int) -> dict[str, Any]:
    if table not in _TABLES:
        raise ValueError(f"unknown table {table}")
    prefix, columns = _TABLES[table]
    count = max(1, min(pages, MAX_WARM_PAGES))
    saved = 0
    for index in range(count):
        position = offset + index
        rows = supabase.select(
            table,
            columns=columns,
            limit=supabase.PAGE_SIZE,
            offset=position,
        )
        redis_cache.set_json(
            f"{prefix}{position}", rows, settings.REDIS_PAGE_TTL_SECONDS
        )
        saved += len(rows)
        if len(rows) < supabase.PAGE_SIZE:
            return {
                "table": table,
                "offset": position + 1,
                "pages_saved": index + 1,
                "rows_saved": saved,
                "done": True,
            }
    return {
        "table": table,
        "offset": offset + count,
        "pages_saved": count,
        "rows_saved": saved,
        "done": False,
    }


def finalize(master_pages: int, process_pages: int) -> dict[str, Any]:
    if master_pages < 1 or process_pages < 1:
        raise ValueError("page counts must be positive")
    marker = {
        "master": master_pages,
        "process": process_pages,
        "at": time.time(),
    }
    # The marker must outlive its pages, otherwise read_table() flips back
    # to live PostgREST while pages are still valid (the 1102 failure mode).
    redis_cache.set_json(
        READY_KEY, marker, settings.REDIS_PAGE_TTL_SECONDS
    )
    return {**marker, "ready": True}
