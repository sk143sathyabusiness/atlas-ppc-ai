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
# Payload variants: the module dashboards and the TNA workspace read grouping
# and owner/date fields out of the raw `payload` jsonb, which the lean column
# sets above deliberately omit. Gzipped payload pages are still small
# (~10-60 KB per 1000 rows), so they get their own warmed page sets.
PROCESS_PAYLOAD_COLUMNS = (
    "order_no,order_key,design_no,buyer,source,process_name,order_qty,"
    "received_qty,issue_qty,delivered_qty,balance_qty,commitment_date,"
    "actual_date,status,payload"
)
MASTER_PAYLOAD_COLUMNS = (
    "order_no,order_key,design_no,buyer,product,size,colour,po_qty,"
    "shipped_qty,ex_factory,pp_meeting_date,process_raw,processes,"
    "delivery_week,payload"
)

READY_KEY = "atlas:facts:v1:ready"
MASTER_PREFIX = "atlas:facts:v1:m:"
PROCESS_PREFIX = "atlas:facts:v1:p:"
MASTER_PAYLOAD_PREFIX = "atlas:facts:v1:mp:"
PROCESS_PAYLOAD_PREFIX = "atlas:facts:v1:pp:"
MAX_WARM_PAGES = 25

# name -> (page prefix, columns, database table, ready-marker field, rows/page)
# Payload pages are capped at 250 rows: FDFP payload pages at 1000 rows gzip
# to ~95 KB, and SETs above ~64 KB get the connection closed by Redis from
# the Worker; lean pages stay at the PostgREST page size.
_TABLES = {
    "fact_master": (MASTER_PREFIX, MASTER_COLUMNS, "fact_master", "master", 1000),
    "fact_process": (PROCESS_PREFIX, PROCESS_COLUMNS, "fact_process", "process", 1000),
    "fact_master_payload": (
        MASTER_PAYLOAD_PREFIX,
        MASTER_PAYLOAD_COLUMNS,
        "fact_master",
        "master_payload",
        250,
    ),
    "fact_process_payload": (
        PROCESS_PAYLOAD_PREFIX,
        PROCESS_PAYLOAD_COLUMNS,
        "fact_process",
        "process_payload",
        250,
    ),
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
        "master_payload_pages": 0,
        "process_payload_pages": 0,
        "age_seconds": None,
    }
    if not result["enabled"]:
        return result
    try:
        result["connected"] = redis_cache.ping()
        ready = redis_cache.get_json(READY_KEY) or {}
        result["master_pages"] = int(ready.get("master", 0))
        result["process_pages"] = int(ready.get("process", 0))
        result["master_payload_pages"] = int(ready.get("master_payload", 0))
        result["process_payload_pages"] = int(ready.get("process_payload", 0))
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
        prefix, _columns, _db_table, marker_field, _page_rows = _TABLES[table]
        count = int(ready.get(marker_field, 0))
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


def invalidate() -> None:
    """Drop the ready marker so reads fall back to live PostgREST.

    Pages are left to expire by TTL; a later warm overwrites the same keys.
    Called after an ingest replaces fact rows.
    """
    if not redis_cache.configured():
        return
    try:
        redis_cache.delete(READY_KEY)
    except Exception:
        pass


# In-Worker master rewarm budget. Every warmed page costs TWO subrequests
# (one PostgREST fetch + one Redis SET connection), and payload pages at
# 250 rows/page would blow the 50-subrequest Worker cap outright (measured:
# finish returned 1102 with the full payload rewarm). So the in-Worker
# rewarm rebuilds only the lean master pages; the payload count is zeroed
# and the master modules fall back to live paginated reads (a few thousand
# rows = a handful of fetches) until the scheduled rewarm restores the
# payload pages. Guard: 2*lean_pages + caller fetches must stay ≤ 35,
# leaving room for the finish bookkeeping (~9 ops) under the cap.
_REWARM_PAGE_BUDGET = 35


def rewarm_master(extra_fetches: int = 0) -> bool:
    """Rebuild the lean master fact pages inside this invocation.

    The master plan is a few thousand rows, so its lean pages (1000
    rows/page, fetch+SET each) fit the Worker subrequest cap — a master
    ingest can then leave the cache ready (process pages untouched)
    instead of breaking every heavy view until someone runs the warm
    script. The ready marker is swapped only after every lean page was
    rewritten, with the master-payload count zeroed (see budget note
    above). On any failure the marker is dropped (the old invalidate
    behaviour) and False is returned. Also False — without touching
    pages — when there is no warmed process set to preserve or the
    master table has outgrown the budget.
    """
    if not redis_cache.configured():
        return False
    try:
        ready = redis_cache.get_json(READY_KEY) or {}
        process_pages = int(ready.get("process", 0))
        process_payload_pages = int(ready.get("process_payload", 0))
        if process_pages < 1:
            return False
        total = supabase.count("fact_master")
        lean_pages = max(1, -(-total // 1000))
        if 2 * lean_pages + extra_fetches > _REWARM_PAGE_BUDGET:
            return False

        offset = 0
        master_pages = 0
        while True:
            result = warm("fact_master", offset, MAX_WARM_PAGES)
            master_pages += result["pages_saved"]
            offset = result["offset"]
            if result["done"]:
                break
        finalize(
            master_pages=master_pages,
            process_pages=process_pages,
            master_payload_pages=0,
            process_payload_pages=process_payload_pages,
        )
        return True
    except Exception:
        # Pages may be half-rewritten; never serve the mix.
        invalidate()
        return False


def warm(table: str, offset: int, pages: int) -> dict[str, Any]:
    if table not in _TABLES:
        raise ValueError(f"unknown table {table}")
    prefix, columns, db_table, _marker, page_rows = _TABLES[table]
    count = max(1, min(pages, MAX_WARM_PAGES))
    saved = 0
    for index in range(count):
        position = offset + index
        # `offset`/`position` are page indexes; PostgREST offset is in rows.
        rows = supabase.select(
            db_table,
            columns=columns,
            limit=page_rows,
            offset=position * page_rows,
        )
        redis_cache.set_json(
            f"{prefix}{position}", rows, settings.REDIS_PAGE_TTL_SECONDS
        )
        saved += len(rows)
        if len(rows) < page_rows:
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


def finalize(
    master_pages: int,
    process_pages: int,
    master_payload_pages: int = 0,
    process_payload_pages: int = 0,
) -> dict[str, Any]:
    if master_pages < 1 or process_pages < 1:
        raise ValueError("page counts must be positive")
    if master_payload_pages < 0 or process_payload_pages < 0:
        raise ValueError("payload page counts must be non-negative")
    marker = {
        "master": master_pages,
        "process": process_pages,
        "master_payload": master_payload_pages,
        "process_payload": process_payload_pages,
        "at": time.time(),
    }
    # The marker must outlive its pages, otherwise read_table() flips back
    # to live PostgREST while pages are still valid (the 1102 failure mode).
    redis_cache.set_json(
        READY_KEY, marker, settings.REDIS_PAGE_TTL_SECONDS
    )
    return {**marker, "ready": True}
