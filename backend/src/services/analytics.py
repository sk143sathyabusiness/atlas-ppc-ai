"""Analytics aggregations over the Supabase fact tables.

The factory dataset is small (thousands of rows per status file), so rows are
fetched and aggregated in Python. A short TTL cache keeps dashboard refreshes
from hammering PostgREST; writes call clear_cache().
"""

import threading
import time
from datetime import date, timedelta
from typing import Any, Callable

from .. import supabase
from ..settings import CACHE_TTL_SECONDS
from . import fact_cache, response_cache
from .normalise import iso_week, normalize_order_number, normalize_text, to_number

_cache: dict[str, tuple[float, Any]] = {}
# Serialises cold loads so four dashboard calls arriving together do not each
# pull the same tables from PostgREST.
_load_lock = threading.RLock()
TASK_COLUMNS = (
    "task_id,entity_key,order_no,design_no,buyer,source_process,"
    "assigned_process,created_by_process,task_type,title,details,priority,"
    "due_at,status,created_at,completed_at,completed_by_process,completion_notes"
)
# Never select `*` on the fact tables: the jsonb payload is many times larger
# than the columns the dashboards read, and the service-key response is not
# compressed when it is fetched page by page.
MASTER_COLUMNS = fact_cache.MASTER_COLUMNS
PROCESS_COLUMNS = fact_cache.PROCESS_COLUMNS


def _cached(key: str, loader: Callable[[], Any]) -> Any:
    now = time.time()
    entry = _cache.get(key)
    if entry and now - entry[0] < CACHE_TTL_SECONDS:
        return entry[1]
    with _load_lock:
        entry = _cache.get(key)
        if entry and time.time() - entry[0] < CACHE_TTL_SECONDS:
            return entry[1]
        value = loader()
        _cache[key] = (time.time(), value)
        return value


def clear_cache(*, master_only: bool = False) -> None:
    _cache.clear()
    if master_only:
        # Master-plan ingest: drop the master-derived payloads that can
        # recompute cold inside the Worker (verified live). The very first
        # cold hit on a fresh isolate can still flake 1101; the client's
        # retry lands on a warm isolate, succeeds, and re-caches in Redis.
        # "workflow" is the exception: its cold compute exceeds the Worker
        # CPU cap even warm, so its previous precomputed payload keeps
        # serving until the scheduled cache-rewarm workflow's off-Worker
        # precompute refreshes it. fact_process-only payloads (TNA
        # workspace, per-source modules) are unaffected either way.
        response_cache.invalidate(
            only=(
                "filters",
                "dashboard",
                "stage-summary",
                "workflow:pos:*",
                "module:master",
                "module:flow",
            )
        )
    else:
        response_cache.invalidate()


def _facts() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    def load() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        cached = fact_cache.read()
        if cached is not None:
            return cached
        master = supabase.select(
            "fact_master", columns=MASTER_COLUMNS, paginate=True
        )
        process = supabase.select(
            "fact_process", columns=PROCESS_COLUMNS, paginate=True
        )
        return master, process

    return _cached("facts", load)


def _master() -> list[dict[str, Any]]:
    def load() -> list[dict[str, Any]]:
        cached = fact_cache.read_table("fact_master")
        if cached is not None:
            return cached
        return supabase.select(
            "fact_master", columns=MASTER_COLUMNS, paginate=True
        )

    return _cached("master", load)


def _round(value: float, digits: int = 1) -> float:
    return round(float(value), digits)


def _groups() -> dict[str, dict[str, Any]]:
    return _cached("ordered-groups", lambda: _ordered_groups(_master()))


def _ordered_groups(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    groups: dict[str, dict[str, Any]] = {}
    for row in rows:
        key = row.get("order_key") or normalize_order_number(row.get("order_no"))
        if not key:
            continue
        group = groups.setdefault(
            key,
            {
                "order_key": key,
                "order_no": row.get("order_no") or "",
                "buyer": row.get("buyer") or "",
                "po_qty": 0.0,
                "shipped_qty": 0.0,
                "ex_factory": None,
                "designs": set(),
                "skus": 0,
                "processes": set(),
            },
        )
        group["po_qty"] += to_number(row.get("po_qty"))
        group["shipped_qty"] += to_number(row.get("shipped_qty"))
        group["skus"] += 1
        if row.get("design_key"):
            group["designs"].add(row["design_key"])
        if not group["buyer"] and row.get("buyer"):
            group["buyer"] = row["buyer"]
        for tag in row.get("processes") or []:
            group["processes"].add(tag)
        ex_factory = row.get("ex_factory")
        if ex_factory and (group["ex_factory"] is None or ex_factory < group["ex_factory"]):
            group["ex_factory"] = ex_factory
    return groups


def _stage_totals(rows: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    totals: dict[str, dict[str, float]] = {}
    for row in rows:
        source = row.get("source") or "OTHER"
        bucket = totals.setdefault(
            source,
            {"rows": 0, "orders": 0, "ordered": 0.0, "delivered": 0.0, "balance": 0.0},
        )
        bucket["rows"] += 1
        bucket["ordered"] += to_number(row.get("order_qty"))
        bucket["delivered"] += to_number(row.get("delivered_qty"))
        bucket["balance"] += to_number(row.get("balance_qty"))
    for row in rows:
        source = row.get("source") or "OTHER"
        key = row.get("order_key")
        if key:
            totals[source].setdefault("_order_keys", set())
            totals[source]["_order_keys"].add(key)  # type: ignore[union-attr]
    for bucket in totals.values():
        bucket["orders"] = len(bucket.pop("_order_keys", set()))  # type: ignore[arg-type]
    return totals


def overview() -> dict[str, Any]:
    master = _master()
    groups = _groups()
    today = date.today()
    soon = today + timedelta(days=7)

    po_qty = sum(group["po_qty"] for group in groups.values())
    shipped = sum(group["shipped_qty"] for group in groups.values())
    due_soon = 0
    overdue_orders = 0
    for group in groups.values():
        ex_factory = group["ex_factory"]
        if not ex_factory:
            continue
        balance = group["po_qty"] - group["shipped_qty"]
        try:
            due = date.fromisoformat(ex_factory)
        except ValueError:
            continue
        if due < today and balance > 0:
            overdue_orders += 1
        elif today <= due <= soon and balance > 0:
            due_soon += 1

    # Order-level completion comes from the master plan. Summing delivered_qty
    # across fact_process would count the same PO quantity once per stage.
    completion = (shipped / po_qty * 100) if po_qty else 0

    tasks = _cached("tasks_all", lambda: supabase.select("tna_tasks", columns=TASK_COLUMNS))
    now = date.today().isoformat()
    open_tasks = [task for task in tasks if task.get("status") == "Pending"]
    overdue_tasks = [
        task
        for task in open_tasks
        if task.get("due_at") and str(task["due_at"])[:10] < now
    ]

    buyers = {group["buyer"] for group in groups.values() if group["buyer"]}
    designs = {
        row.get("design_key") for row in master if row.get("design_key")
    }
    return {
        "orders": len(groups),
        "buyers": len(buyers),
        "designs": len(designs),
        "skus": len(master),
        "po_qty": _round(po_qty, 0),
        "shipped_qty": _round(shipped, 0),
        "balance_qty": _round(max(po_qty - shipped, 0), 0),
        "completion_pct": _round(completion),
        "due_in_7_days": due_soon,
        "overdue_orders": overdue_orders,
        "open_tasks": len(open_tasks),
        "overdue_tasks": len(overdue_tasks),
        "last_upload": _last_upload(),
    }


def _last_upload() -> dict[str, Any] | None:
    def load() -> dict[str, Any] | None:
        rows = supabase.select(
            "upload_batches",
            columns="id,file_name,source,status,row_counts,created_at,completed_at",
            order="created_at.desc",
            limit=1,
        )
        return rows[0] if rows else None

    return _cached("last-upload", load)


def stage_rows(source: str, limit: int = 200) -> list[dict[str, Any]]:
    """Raw stage rows for the Yarn/YD/Greige/FDFP drill-down tables."""
    rows = supabase.select(
        "fact_process",
        columns=PROCESS_COLUMNS,
        params={"source": f"eq.{source}"},
        limit=max(1, min(limit, 500)),
    )
    rows.sort(key=lambda row: (row.get("order_no") or "", row.get("design_no") or ""))
    capped = max(1, min(limit, 500))
    return rows[:capped]


def stage_summary() -> dict[str, Any]:
    cached = response_cache.get("stage-summary")
    if cached is not None:
        return cached
    value = _cached("stage-summary", _compute_stage_summary)
    response_cache.set("stage-summary", value)
    return value


def _compute_stage_summary() -> dict[str, Any]:
    master, process = _facts()
    totals = _stage_totals(process)
    stages = []
    for source, bucket in sorted(totals.items()):
        ordered = bucket["ordered"]
        stages.append(
            {
                "source": source,
                "rows": int(bucket["rows"]),
                "orders": int(bucket["orders"]),
                "ordered_qty": _round(ordered, 0),
                "delivered_qty": _round(bucket["delivered"], 0),
                "balance_qty": _round(bucket["balance"], 0),
                "completion_pct": _round(
                    min(bucket["delivered"] / ordered * 100, 100) if ordered else 0
                ),
            }
        )

    # CUT TO PACK has no separate status file: every master SKU belongs to it.
    cut_rows = [row for row in master if "CUT TO PACK" in (row.get("processes") or [])]
    cut_qty = sum(to_number(row.get("po_qty")) for row in cut_rows)
    cut_shipped = sum(to_number(row.get("shipped_qty")) for row in cut_rows)
    mix: dict[str, int] = {}
    for row in cut_rows:
        for tag in row.get("processes") or []:
            mix[tag] = mix.get(tag, 0) + 1
    cut_to_pack = {
        "source": "CUT_TO_PACK",
        "rows": len(cut_rows),
        "orders": len({row.get("order_key") for row in cut_rows if row.get("order_key")}),
        "ordered_qty": _round(cut_qty, 0),
        "delivered_qty": _round(cut_shipped, 0),
        "balance_qty": _round(max(cut_qty - cut_shipped, 0), 0),
        "completion_pct": _round(cut_shipped / cut_qty * 100 if cut_qty else 0),
        "process_mix": [
            {"process": name, "skus": count}
            for name, count in sorted(mix.items(), key=lambda item: -item[1])
            if name != "CUT TO PACK"
        ],
    }
    return {"stages": stages, "cut_to_pack": cut_to_pack}


def delivery_trend(weeks: int = 8) -> list[dict[str, Any]]:
    groups = _groups()
    today = date.today()
    start = today - timedelta(days=today.weekday())
    buckets: dict[str, dict[str, Any]] = {}
    for offset in range(-1, weeks):
        bucket_date = start + timedelta(weeks=offset)
        label = iso_week(bucket_date.isoformat())
        buckets[label] = {
            "week": label,
            "week_start": bucket_date.isoformat(),
            "qty": 0.0,
            "orders": 0,
            "overdue": offset < 0,
        }

    for group in groups.values():
        ex_factory = group["ex_factory"]
        if not ex_factory:
            continue
        label = iso_week(ex_factory)
        if label not in buckets:
            continue
        buckets[label]["qty"] += group["po_qty"]
        buckets[label]["orders"] += 1

    return [
        {**bucket, "qty": _round(bucket["qty"], 0)}
        for bucket in sorted(buckets.values(), key=lambda item: item["week_start"])
    ]


def buyer_mix(limit: int = 10) -> list[dict[str, Any]]:
    groups = _groups()
    by_buyer: dict[str, dict[str, Any]] = {}
    for group in groups.values():
        name = group["buyer"] or "Unassigned"
        bucket = by_buyer.setdefault(name, {"buyer": name, "qty": 0.0, "orders": 0})
        bucket["qty"] += group["po_qty"]
        bucket["orders"] += 1
    result = sorted(by_buyer.values(), key=lambda item: -item["qty"])[:limit]
    return [{**item, "qty": _round(item["qty"], 0)} for item in result]


def filters() -> dict[str, Any]:
    cached = response_cache.get("filters")
    if cached is not None:
        return cached
    value = _cached("filters", _compute_filters)
    response_cache.set("filters", value)
    return value


def _compute_filters() -> dict[str, Any]:
    master, process = _facts()
    buyers = sorted({row["buyer"] for row in master if row.get("buyer")})
    processes: set[str] = set()
    for row in master:
        processes.update(row.get("processes") or [])
    dates = [row["ex_factory"] for row in master if row.get("ex_factory")]
    uploads = supabase.select(
        "upload_batches",
        columns="id,file_name,source,status,row_counts,created_at,completed_at",
        order="created_at.desc",
        limit=20,
    )
    return {
        "buyers": buyers,
        "processes": sorted(processes),
        "sources": sorted({row.get("source") for row in process if row.get("source")}),
        "ex_factory_from": min(dates) if dates else None,
        "ex_factory_to": max(dates) if dates else None,
        "uploads": uploads,
    }


def watchlist(limit: int = 8) -> list[dict[str, Any]]:
    """Open balances closest to their ex-factory date, most urgent first."""
    groups = _groups()
    today = date.today()
    items: list[dict[str, Any]] = []
    for group in groups.values():
        qty = group["po_qty"] or 0
        done = group["shipped_qty"]
        balance = qty - done
        if balance <= 0 or not group["ex_factory"]:
            continue
        try:
            due = date.fromisoformat(group["ex_factory"])
        except ValueError:
            continue
        items.append(
            {
                "order_key": group["order_key"],
                "order_no": group["order_no"],
                "buyer": group["buyer"],
                "ex_factory": group["ex_factory"],
                "days_left": (due - today).days,
                "overdue": due < today,
                "po_qty": _round(qty, 0),
                "shipped_qty": _round(done, 0),
                "balance_qty": _round(balance, 0),
                "completion_pct": _round(min(done / qty * 100, 100) if qty else 0),
                "processes": sorted(group["processes"]),
            }
        )
    items.sort(key=lambda item: (item["days_left"], -item["balance_qty"]))
    return items[:limit]


def order_directory() -> list[dict[str, Any]]:
    """Compact one-row-per-order index used for search and the assistant."""
    rows = []
    for group in _groups().values():
        qty = group["po_qty"] or 0
        done = group["shipped_qty"]
        rows.append(
            {
                "order_key": group["order_key"],
                "order_no": group["order_no"],
                "buyer": group["buyer"],
                "ex_factory": group["ex_factory"],
                "po_qty": _round(qty, 0),
                "shipped_qty": _round(done, 0),
                "balance_qty": _round(max(qty - done, 0), 0),
                "completion_pct": _round(min(done / qty * 100, 100) if qty else 0),
                "processes": sorted(group["processes"]),
            }
        )
    rows.sort(key=lambda row: row["order_no"])
    return rows


def dashboard() -> dict[str, Any]:
    """Everything the overview screen needs, in one round trip."""
    cached = response_cache.get("dashboard")
    if cached is not None:
        return cached

    def load() -> dict[str, Any]:
        return {
            "overview": overview(),
            "stages": stage_summary(),
            "trend": delivery_trend(8),
            "buyers": buyer_mix(10),
            "watchlist": watchlist(8),
        }

    value = _cached("dashboard", load)
    response_cache.set("dashboard", value)
    return value


def list_orders(
    *,
    buyer: str | None = None,
    process: str | None = None,
    q: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    groups = _groups()

    needle = normalize_text(q) if q else ""
    rows = []
    for group in groups.values():
        if buyer and normalize_text(group["buyer"]) != normalize_text(buyer):
            continue
        if process and process not in group["processes"]:
            continue
        if needle:
            haystack = normalize_text(
                f"{group['order_no']} {group['buyer']} {' '.join(group['processes'])}"
            )
            if needle not in haystack:
                continue
        if date_from and (not group["ex_factory"] or group["ex_factory"] < date_from):
            continue
        if date_to and (not group["ex_factory"] or group["ex_factory"] > date_to):
            continue
        done = group["shipped_qty"]
        qty = group["po_qty"] or 0
        rows.append(
            {
                "order_key": group["order_key"],
                "order_no": group["order_no"],
                "buyer": group["buyer"],
                "designs": len(group["designs"]),
                "skus": group["skus"],
                "po_qty": _round(qty, 0),
                "delivered_qty": _round(done, 0),
                "balance_qty": _round(max(qty - done, 0), 0),
                "ex_factory": group["ex_factory"],
                "processes": sorted(group["processes"]),
                "completion_pct": _round(min(done / qty * 100, 100) if qty else 0),
            }
        )

    rows.sort(key=lambda row: (row["ex_factory"] or "9999-12-31", row["order_no"]))
    total = len(rows)
    page_size = max(1, min(page_size, 200))
    start = max(page - 1, 0) * page_size
    return {
        "items": rows[start:start + page_size],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": max(1, (total + page_size - 1) // page_size),
    }


def order_detail(order_key: str) -> dict[str, Any] | None:
    key = normalize_order_number(order_key)
    selector = (
        f"(order_key.eq.{key},order_no.eq.{key},"
        f"order_key.eq.{order_key},order_no.eq.{order_key})"
    )
    skus = supabase.select(
        "fact_master",
        columns=MASTER_COLUMNS,
        params={"or": selector},
        limit=200,
    )
    if not skus:
        return None
    stages = supabase.select(
        "fact_process",
        columns=PROCESS_COLUMNS,
        params={"or": selector},
        limit=500,
    )
    stages.sort(key=lambda row: (row.get("source") or "", row.get("design_no") or ""))

    tasks = supabase.select(
        "tna_tasks",
        columns=TASK_COLUMNS,
        params={"order_key": f"eq.{key}"},
        order="created_at.desc",
        limit=100,
    )
    commitments = supabase.select(
        "tna_commitments",
        params={"order_key": f"eq.{key}"},
        order="updated_at.desc",
        limit=100,
    )
    history = supabase.select(
        "tna_history",
        params={"order_key": f"eq.{key}"},
        order="created_at.desc",
        limit=100,
    )

    total_qty = sum(to_number(row.get("po_qty")) for row in skus)
    total_shipped = sum(to_number(row.get("shipped_qty")) for row in skus)
    # Delivered is the master plan's shipped quantity: stage rows repeat the
    # same order quantity for each process and must not be summed here.
    delivered = total_shipped
    return {
        "order_key": key,
        "order_no": skus[0].get("order_no") or "",
        "buyer": next((row.get("buyer") for row in skus if row.get("buyer")), ""),
        "po_qty": _round(total_qty, 0),
        "shipped_qty": _round(total_shipped, 0),
        "delivered_qty": _round(delivered, 0),
        "balance_qty": _round(max(total_qty - delivered, 0), 0),
        "ex_factory": min(
            (row["ex_factory"] for row in skus if row.get("ex_factory")),
            default=None,
        ),
        "processes": sorted({tag for row in skus for tag in (row.get("processes") or [])}),
        "skus": skus,
        "stages": stages,
        "tasks": tasks,
        "commitments": commitments,
        "history": history,
    }
