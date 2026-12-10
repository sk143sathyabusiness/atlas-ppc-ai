"""The remaining Streamlit dashboards, exposed as one payload shape.

Each builder returns the same structure so the console renders every module
with a single view: KPI strip, optional series (month/week points) and tables.
Formulas follow `ATLAS PPCAI optimize.py`:

* source KPIs      -> build_source_kpis (rows, buyers, orders, designs)
* OTD              -> completed date <= commitment date, grouped by period
* balance/month    -> balance_qty grouped by commitment month
* flow             -> ordered / delivered / balance per process
"""

from __future__ import annotations

import time
from datetime import date, datetime
from typing import Any, Callable

from .. import supabase
from . import response_cache
from . import tna_workspace as ws
from .normalise import normalize_order_number, normalize_text

PROCESS_ROWS = (
    "order_no,order_key,design_no,buyer,source,process_name,order_qty,"
    "received_qty,issue_qty,delivered_qty,balance_qty,commitment_date,"
    "actual_date,status,payload"
)
MASTER_ROWS = "order_no,order_key,design_no,buyer,po_qty,shipped_qty,ex_factory,processes,payload"

SOURCE_LABELS = {
    "YARN": "Yarn",
    "YD": "Yarn dyeing",
    "YD_WVG": "YD weaving",
    "GREIGE": "Greige",
    "FDFP": "FDFP",
}


_ROWS_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}


def _rows(table: str, columns: str) -> list[dict[str, Any]]:
    key = f"{table}:{columns}"
    entry = _ROWS_CACHE.get(key)
    now = time.time()
    if entry and now - entry[0] < 300:
        return entry[1]
    rows = supabase.select(table, columns=columns, paginate=True)
    _ROWS_CACHE[key] = (now, rows)
    return rows


def _num(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _month(value: date | None) -> str | None:
    return value.strftime("%Y-%m") if value else None


def _month_label(month: str | None) -> str:
    if not month:
        return "No date"
    try:
        return datetime.strptime(month, "%Y-%m").strftime("%b %Y")
    except ValueError:
        return month


def _row_dates(row: dict[str, Any]) -> tuple[date | None, date | None, date | None]:
    """commitment / completed / latest-revised using the per-source columns."""
    source = (row.get("source") or "").upper()
    columns = ws._payload_columns(row.get("payload"))
    if source == "YD_WVG":
        name = " ".join(
            str(part) for part in (row.get("process_name"), ws._payload_value(columns, ("Process",))) if part
        ).upper()
        process = "WASHING / SANFO" if any(k in name for k in ws.WASHING_KEYWORDS) else "YD WEAVING"
    else:
        process = ws.SOURCE_PROCESS.get(source)
    commitment_cols, completed_cols = ws.SOURCE_DATE_COLUMNS.get(process, ([], []))
    commitment = ws._first_date(columns, commitment_cols) or ws._as_date(row.get("commitment_date"))
    completed = ws._first_date(columns, completed_cols) or ws._as_date(row.get("actual_date"))
    revised = ws._first_date(columns, ws.REVISED_KEYS)
    return commitment, completed, revised


def _otd(rows: list[dict[str, Any]], grain: str = "month") -> list[dict[str, Any]]:
    buckets: dict[str, dict[str, int]] = {}
    for row in rows:
        commitment, completed, _ = _row_dates(row)
        if not commitment or not completed:
            continue
        key = completed.strftime("%Y-%m") if grain == "month" else completed.strftime("%Y-W%W")
        bucket = buckets.setdefault(key, {"completed": 0, "on_time": 0})
        bucket["completed"] += 1
        if completed <= commitment:
            bucket["on_time"] += 1
    points = []
    for key in sorted(buckets):
        bucket = buckets[key]
        pct = round(bucket["on_time"] / bucket["completed"] * 100, 1) if bucket["completed"] else 0.0
        label = _month_label(key) if grain == "month" else key
        points.append({"label": label, "value": pct, "hint": f"{bucket['on_time']}/{bucket['completed']}"})
    return points


def _payload_group(row: dict[str, Any], candidates: tuple[str, ...]) -> str:
    columns = ws._payload_columns(row.get("payload"))
    value = ws._payload_value(columns, candidates)
    return "" if value is None else str(value).strip()


def _totals(rows: list[dict[str, Any]], *, master: bool = False) -> dict[str, float]:
    if master:
        ordered = sum(_num(row.get("po_qty")) for row in rows)
        delivered = sum(_num(row.get("shipped_qty")) for row in rows)
    else:
        ordered = sum(_num(row.get("order_qty")) for row in rows)
        delivered = sum(_num(row.get("delivered_qty")) for row in rows)
    balance = sum(_num(row.get("balance_qty")) for row in rows) if not master else ordered - delivered
    if master:
        balance = max(ordered - delivered, 0)
    return {"ordered": ordered, "delivered": delivered, "balance": max(balance, 0)}


def _kpi(label: str, value: Any, hint: str | None = None, tone: str = "default") -> dict[str, Any]:
    return {"label": label, "value": value, "hint": hint, "tone": tone}


def _table(title: str, columns: list[dict[str, str]], rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {"title": title, "columns": columns, "rows": rows}


def _fmt(value: float | int | None) -> str:
    if value is None:
        return "—"
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return f"{value:,}" if isinstance(value, int) else f"{value:,.1f}"


def _source_rows(source: str) -> list[dict[str, Any]]:
    return [row for row in _rows("fact_process", PROCESS_ROWS) if (row.get("source") or "").upper() == source]


def _source_payload(source: str) -> dict[str, Any]:
    rows = _source_rows(source)
    label = SOURCE_LABELS.get(source, source)
    totals = _totals(rows)
    completion = round(totals["delivered"] / totals["ordered"] * 100, 1) if totals["ordered"] else 0.0
    orders = {row.get("order_key") or normalize_order_number(row.get("order_no")) for row in rows}
    designs = {normalize_text(row.get("design_no")) for row in rows if row.get("design_no")}
    buyers = {(row.get("buyer") or "").strip() for row in rows if (row.get("buyer") or "").strip()}

    dated = [row for row in rows if any(_row_dates(row))]
    status_counts: dict[str, int] = {}
    for row in dated:
        commitment, completed, _ = _row_dates(row)
        group = ws.status_group_for(commitment, completed, date.today())
        status_counts[group] = status_counts.get(group, 0) + 1
    overdue = status_counts.get("Pending over due", 0) + status_counts.get("Completed in delay", 0)

    top = sorted(rows, key=lambda row: _num(row.get("balance_qty")), reverse=True)[:25]
    table_rows = [
        {
            "order": row.get("order_no") or "—",
            "design": row.get("design_no") or "—",
            "buyer": row.get("buyer") or "—",
            "ordered": _fmt(_num(row.get("order_qty"))),
            "received": _fmt(_num(row.get("received_qty"))),
            "delivered": _fmt(_num(row.get("delivered_qty"))),
            "balance": _fmt(_num(row.get("balance_qty"))),
        }
        for row in top
    ]
    otd = _otd(rows)
    return {
        "title": f"{label} dashboard",
        "subtitle": f"{len(rows):,} rows · {len(orders):,} orders",
        "kpis": [
            _kpi("Rows", f"{len(rows):,}"),
            _kpi("Orders", f"{len(orders):,}"),
            _kpi("Designs", f"{len(designs):,}"),
            _kpi("Buyers", f"{len(buyers):,}"),
            _kpi("Ordered", _fmt(totals["ordered"])),
            _kpi("Delivered", _fmt(totals["delivered"])),
            _kpi("Balance", _fmt(totals["balance"]), tone="warn" if totals["balance"] else "default"),
            _kpi("Completion", f"{completion}%", tone="good" if completion >= 90 else "warn"),
            _kpi("Overdue", f"{overdue:,}", "rows past commitment", "bad" if overdue else "default"),
        ],
        "series": [{"title": "On-time delivery % by month", "points": otd}] if otd else [],
        "tables": [_table("Top balances", [
            {"key": "order", "label": "Order"},
            {"key": "design", "label": "Design"},
            {"key": "buyer", "label": "Buyer"},
            {"key": "ordered", "label": "Ordered", "align": "right"},
            {"key": "received", "label": "Received", "align": "right"},
            {"key": "delivered", "label": "Delivered", "align": "right"},
            {"key": "balance", "label": "Balance", "align": "right"},
        ], table_rows)],
        "notes": [],
    }


def yarn_payload() -> dict[str, Any]:
    payload = _source_payload("YARN")
    rows = _source_rows("YARN")
    buckets: dict[str, dict[str, float]] = {}
    for row in rows:
        commitment, completed, _ = _row_dates(row)
        if completed:
            continue
        key = _month(commitment) or "No date"
        bucket = buckets.setdefault(key, {"balance": 0.0, "lines": 0})
        bucket["balance"] += _num(row.get("balance_qty"))
        bucket["lines"] += 1
    open_rows = [
        {
            "month": _month_label(key),
            "lines": int(bucket["lines"]),
            "balance": _fmt(bucket["balance"]),
        }
        for key, bucket in sorted(buckets.items(), key=lambda item: str(item[0]))
    ]
    payload["title"] = "Yarn dashboard"
    payload["tables"].insert(
        0,
        _table(
            "Open yarn lines by commitment month",
            [
                {"key": "month", "label": "Commitment month"},
                {"key": "lines", "label": "Open lines", "align": "right"},
                {"key": "balance", "label": "Balance kgs", "align": "right"},
            ],
            open_rows,
        ),
    )
    return payload


def yd_payload() -> dict[str, Any]:
    rows = _source_rows("YD") + _source_rows("YD_WVG")
    label = "YD (dyeing / weaving)"
    totals = _totals(rows)
    completion = round(totals["delivered"] / totals["ordered"] * 100, 1) if totals["ordered"] else 0.0

    months: dict[str, dict[str, float]] = {}
    units: dict[str, dict[str, float]] = {}
    for row in rows:
        commitment, _, _ = _row_dates(row)
        key = _month(commitment) or "No date"
        bucket = months.setdefault(key, {"ordered": 0.0, "delivered": 0.0, "balance": 0.0})
        bucket["ordered"] += _num(row.get("order_qty"))
        bucket["delivered"] += _num(row.get("delivered_qty"))
        bucket["balance"] += _num(row.get("balance_qty")) or max(
            _num(row.get("order_qty")) - _num(row.get("delivered_qty")), 0
        )
        unit = _payload_group(row, ("Dyeing Unit", "Unit", "YD Unit", "Dyeing unit")) or "Unassigned"
        unit_bucket = units.setdefault(unit, {"ordered": 0.0, "delivered": 0.0, "balance": 0.0})
        unit_bucket["ordered"] += _num(row.get("order_qty"))
        unit_bucket["delivered"] += _num(row.get("delivered_qty"))
        unit_bucket["balance"] += _num(row.get("balance_qty"))

    month_rows = [
        {
            "month": _month_label(key),
            "ordered": _fmt(bucket["ordered"]),
            "delivered": _fmt(bucket["delivered"]),
            "balance": _fmt(bucket["balance"]),
        }
        for key, bucket in sorted(months.items(), key=lambda item: str(item[0]))
    ]
    unit_rows = [
        {
            "unit": unit,
            "ordered": _fmt(bucket["ordered"]),
            "delivered": _fmt(bucket["delivered"]),
            "balance": _fmt(bucket["balance"]),
        }
        for unit, bucket in sorted(units.items(), key=lambda item: -item[1]["balance"])
    ]
    return {
        "title": label,
        "subtitle": f"{len(rows):,} rows across YD and YD weaving",
        "kpis": [
            _kpi("Rows", f"{len(rows):,}"),
            _kpi("Ordered", _fmt(totals["ordered"])),
            _kpi("Delivered", _fmt(totals["delivered"])),
            _kpi("Balance", _fmt(totals["balance"]), tone="warn" if totals["balance"] else "default"),
            _kpi("Completion", f"{completion}%", tone="good" if completion >= 90 else "warn"),
        ],
        "series": [{"title": "On-time delivery % by month", "points": _otd(rows)}],
        "tables": [
            _table("Month-wise balance", [
                {"key": "month", "label": "Commitment month"},
                {"key": "ordered", "label": "Ordered", "align": "right"},
                {"key": "delivered", "label": "Delivered", "align": "right"},
                {"key": "balance", "label": "Balance", "align": "right"},
            ], month_rows),
            _table("Dyeing unit summary", [
                {"key": "unit", "label": "Unit"},
                {"key": "ordered", "label": "Ordered", "align": "right"},
                {"key": "delivered", "label": "Delivered", "align": "right"},
                {"key": "balance", "label": "Balance", "align": "right"},
            ], unit_rows),
        ],
        "notes": [],
    }


def greige_payload(source: str = "GREIGE") -> dict[str, Any]:
    payload = _source_payload(source)
    rows = _source_rows(source)
    months: dict[str, dict[str, float]] = {}
    for row in rows:
        commitment, _, _ = _row_dates(row)
        key = _month(commitment) or "No date"
        bucket = months.setdefault(key, {"ordered": 0.0, "delivered": 0.0, "balance": 0.0})
        bucket["ordered"] += _num(row.get("order_qty"))
        bucket["delivered"] += _num(row.get("delivered_qty"))
        bucket["balance"] += _num(row.get("balance_qty"))
    month_rows = [
        {
            "month": _month_label(key),
            "ordered": _fmt(bucket["ordered"]),
            "delivered": _fmt(bucket["delivered"]),
            "balance": _fmt(bucket["balance"]),
        }
        for key, bucket in sorted(months.items(), key=lambda item: str(item[0]))
    ]
    payload["tables"].insert(
        0,
        _table("Month-wise balance", [
            {"key": "month", "label": "Commitment month"},
            {"key": "ordered", "label": "Ordered", "align": "right"},
            {"key": "delivered", "label": "Delivered", "align": "right"},
            {"key": "balance", "label": "Balance", "align": "right"},
        ], month_rows),
    )
    return payload


def fdfp_payload() -> dict[str, Any]:
    return greige_payload("FDFP")


def flow_payload() -> dict[str, Any]:
    """Process delivery buckets: ordered vs delivered vs balance per process."""
    rows = _rows("fact_process", PROCESS_ROWS)
    master = _rows("fact_master", MASTER_ROWS)

    processes: dict[str, dict[str, float]] = {}
    for row in rows:
        source = (row.get("source") or "").upper()
        columns = ws._payload_columns(row.get("payload"))
        name = (row.get("process_name") or "").strip() or ws.SOURCE_PROCESS.get(source, source)
        if source == "YD_WVG":
            joined = f"{name} {ws._payload_value(columns, ('Process',)) or ''}".upper()
            name = "WASHING / SANFO" if any(k in joined for k in ws.WASHING_KEYWORDS) else "YD WEAVING"
        bucket = processes.setdefault(name.upper(), {"ordered": 0.0, "delivered": 0.0, "balance": 0.0, "rows": 0})
        bucket["ordered"] += _num(row.get("order_qty"))
        bucket["delivered"] += _num(row.get("delivered_qty"))
        bucket["balance"] += _num(row.get("balance_qty"))
        bucket["rows"] += 1

    master_wip = _totals(master, master=True)
    process_rows = [
        {
            "process": name.title(),
            "rows": int(bucket["rows"]),
            "ordered": _fmt(bucket["ordered"]),
            "delivered": _fmt(bucket["delivered"]),
            "balance": _fmt(bucket["balance"]),
            "wip": _fmt(bucket["ordered"] - bucket["delivered"]),
        }
        for name, bucket in sorted(processes.items(), key=lambda item: -item[1]["balance"])
    ]
    return {
        "title": "Production flow",
        "subtitle": "Ordered, delivered and work-in-progress per process",
        "kpis": [
            _kpi("Processes", f"{len(processes):,}"),
            _kpi("PO qty", _fmt(master_wip["ordered"])),
            _kpi("Shipped", _fmt(master_wip["delivered"])),
            _kpi("Factory balance", _fmt(master_wip["balance"]), tone="warn" if master_wip["balance"] else "default"),
        ],
        "series": [],
        "tables": [
            _table("Process delivery buckets", [
                {"key": "process", "label": "Process"},
                {"key": "rows", "label": "Rows", "align": "right"},
                {"key": "ordered", "label": "Ordered", "align": "right"},
                {"key": "delivered", "label": "Delivered", "align": "right"},
                {"key": "balance", "label": "Balance", "align": "right"},
                {"key": "wip", "label": "WIP", "align": "right"},
            ], process_rows),
        ],
        "notes": [
            "WIP is ordered minus delivered per process; the Streamlit app reads "
            "'BEFORE/AFTER VAD WIP' and 'Process WIP' columns where present.",
        ],
    }


def sources_payload() -> dict[str, Any]:
    """One row per source sheet, mirroring the source dashboard index."""
    table_rows: list[dict[str, Any]] = []
    grand_ordered = grand_delivered = grand_balance = 0.0
    total_rows = 0
    for source in ("YARN", "YD", "YD_WVG", "GREIGE", "FDFP"):
        rows = _source_rows(source)
        if not rows:
            continue
        totals = _totals(rows)
        completion = round(totals["delivered"] / totals["ordered"] * 100, 1) if totals["ordered"] else 0.0
        orders = {row.get("order_key") or normalize_order_number(row.get("order_no")) for row in rows}
        overdue = 0
        for row in rows:
            commitment, completed, _ = _row_dates(row)
            if ws.status_group_for(commitment, completed, date.today()) == "Pending over due":
                overdue += 1
        grand_ordered += totals["ordered"]
        grand_delivered += totals["delivered"]
        grand_balance += totals["balance"]
        total_rows += len(rows)
        table_rows.append(
            {
                "source": SOURCE_LABELS.get(source, source),
                "rows": f"{len(rows):,}",
                "orders": f"{len(orders):,}",
                "ordered": _fmt(totals["ordered"]),
                "delivered": _fmt(totals["delivered"]),
                "balance": _fmt(totals["balance"]),
                "completion": f"{completion}%",
                "overdue": f"{overdue:,}",
            }
        )
    return {
        "title": "Source dashboards",
        "subtitle": "Every uploaded stage sheet at a glance",
        "kpis": [
            _kpi("Sources", f"{len(table_rows):,}"),
            _kpi("Rows", f"{total_rows:,}"),
            _kpi("Ordered", _fmt(grand_ordered)),
            _kpi("Delivered", _fmt(grand_delivered)),
            _kpi("Balance", _fmt(grand_balance), tone="warn" if grand_balance else "default"),
        ],
        "series": [],
        "tables": [
            _table(
                "Source summary",
                [
                    {"key": "source", "label": "Source"},
                    {"key": "rows", "label": "Rows", "align": "right"},
                    {"key": "orders", "label": "Orders", "align": "right"},
                    {"key": "ordered", "label": "Ordered", "align": "right"},
                    {"key": "delivered", "label": "Delivered", "align": "right"},
                    {"key": "balance", "label": "Balance", "align": "right"},
                    {"key": "completion", "label": "Completion", "align": "right"},
                    {"key": "overdue", "label": "Overdue", "align": "right"},
                ],
                table_rows,
            )
        ],
        "notes": [],
    }


BUILDERS: dict[str, Callable[[], dict[str, Any]]] = {
    "sources": sources_payload,
    "yarn": yarn_payload,
    "yd": yd_payload,
    "greige": greige_payload,
    "fdfp": fdfp_payload,
    "flow": flow_payload,
    "master": flow_payload,
}


def build(name: str) -> dict[str, Any]:
    key = name.lower()
    builder = BUILDERS.get(key)
    if builder is None:
        raise KeyError(f"Unknown module '{name}'.")
    cached = response_cache.get(f"module:{key}")
    if cached is not None:
        return cached
    payload = builder()
    payload["module"] = key
    payload["generated_at"] = datetime.now().isoformat(timespec="seconds")
    response_cache.set(f"module:{key}", payload)
    return payload
