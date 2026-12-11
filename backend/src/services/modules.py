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

from datetime import date, datetime
from typing import Any, Callable

from .. import supabase
from . import fact_cache, response_cache
from . import tna_workspace as ws
from .normalise import normalize_order_number, normalize_text

PROCESS_ROWS = fact_cache.PROCESS_PAYLOAD_COLUMNS
MASTER_ROWS = fact_cache.MASTER_PAYLOAD_COLUMNS

SOURCE_LABELS = {
    "YARN": "Yarn",
    "YD": "Yarn dyeing",
    "YD_WVG": "YD weaving",
    "GREIGE": "Greige",
    "FDFP": "FDFP",
}


def _rows(table: str, columns: str) -> list[dict[str, Any]]:
    key = f"rows:{table}:{columns}"
    cached = response_cache.get(key)
    if cached is not None:
        return cached
    # Prefer the warmed payload page set: a live paginated scan of
    # fact_process exceeds the Worker subrequest cap (1102). The payload
    # column sets are supersets of what the builders read.
    variant = {
        "fact_master": "fact_master_payload",
        "fact_process": "fact_process_payload",
    }.get(table)
    rows = fact_cache.read_table(variant) if variant else None
    if rows is None:
        rows = supabase.select(table, columns=columns, paginate=True)
    response_cache.set(key, rows)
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


def _sheet_name(row: dict[str, Any]) -> str:
    columns = ws._payload_columns(row.get("payload"))
    return str(columns.get("_sheet") or "").strip().lower()


def yd_payload() -> dict[str, Any]:
    all_rows = _source_rows("YD") + _source_rows("YD_WVG")
    extra_sheets = {"short", "shortage", "tough", "roll"}
    rows = [r for r in all_rows if _sheet_name(r) not in extra_sheets]
    short_rows = [r for r in all_rows if _sheet_name(r) in {"short", "shortage"}]
    tough_rows = [r for r in all_rows if _sheet_name(r) == "tough"]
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
        unit = _payload_group(
            row,
            ("Dyeing Unit", "Unit", "YD Unit", "Dyeing unit", "Dyed By", "Weaving unit"),
        ) or "Unassigned"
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
    tables = [
        _table("Month-wise balance", [
            {"key": "month", "label": "Commitment month"},
            {"key": "ordered", "label": "Ordered", "align": "right"},
            {"key": "delivered", "label": "Delivered", "align": "right"},
            {"key": "balance", "label": "Balance", "align": "right"},
        ], month_rows),
        _table("Dyeing & weaving unit summary", [
            {"key": "unit", "label": "Unit"},
            {"key": "ordered", "label": "Ordered", "align": "right"},
            {"key": "delivered", "label": "Delivered", "align": "right"},
            {"key": "balance", "label": "Balance", "align": "right"},
        ], unit_rows),
    ]
    if short_rows:
        tables.append(
            _table(
                f"Weaving & process shortages ({len(short_rows):,})",
                [
                    {"key": "buyer", "label": "Buyer"},
                    {"key": "order_no", "label": "Order"},
                    {"key": "design_no", "label": "Design"},
                    {"key": "unit", "label": "Weaving unit"},
                    {"key": "ordered", "label": "Order qty", "align": "right"},
                    {"key": "balance", "label": "Balance", "align": "right"},
                    {"key": "status", "label": "Remarks"},
                ],
                [
                    {
                        "buyer": r.get("buyer") or "—",
                        "order_no": r.get("order_no") or "—",
                        "design_no": (r.get("design_no") or "—")[:40],
                        "unit": _payload_group(r, ("Weaving unit", "Controller")) or "—",
                        "ordered": _fmt(_num(r.get("order_qty"))),
                        "balance": _fmt(_num(r.get("balance_qty"))),
                        "status": (r.get("status") or _payload_group(r, ("PPC Remarks", "Weaving remarks")) or "—")[:50],
                    }
                    for r in short_rows[:200]
                ],
            )
        )
    if tough_rows:
        tables.append(
            _table(
                f"Tough weaving orders ({len(tough_rows):,})",
                [
                    {"key": "buyer", "label": "Buyer"},
                    {"key": "order_no", "label": "Order"},
                    {"key": "design_no", "label": "Design"},
                    {"key": "product", "label": "Product"},
                    {"key": "loom", "label": "Loom / Shafts"},
                ],
                [
                    {
                        "buyer": r.get("buyer") or "—",
                        "order_no": r.get("order_no") or "—",
                        "design_no": (r.get("design_no") or "—")[:40],
                        "product": r.get("product") or "—",
                        "loom": " / ".join(
                            part for part in (
                                _payload_group(r, ("Loom type",)),
                                _payload_group(r, ("No of shafts",)),
                            ) if part
                        ) or "—",
                    }
                    for r in tough_rows[:200]
                ],
            )
        )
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
        "tables": tables,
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
    all_rows = _source_rows("FDFP")
    sub_sheets = {"washing", "gada", "yd-fdfp", "ocr"}
    main_rows = [r for r in all_rows if _sheet_name(r) not in sub_sheets]
    washing_rows = [r for r in all_rows if _sheet_name(r) == "washing"]
    gada_rows = [r for r in all_rows if _sheet_name(r) == "gada"]
    yd_fdfp_rows = [r for r in all_rows if _sheet_name(r) == "yd-fdfp"]
    ocr_rows = [r for r in all_rows if _sheet_name(r) == "ocr"]

    totals = _totals(main_rows)
    completion = round(totals["delivered"] / totals["ordered"] * 100, 1) if totals["ordered"] else 0.0

    months: dict[str, dict[str, float]] = {}
    suppliers: dict[str, dict[str, float]] = {}
    for row in main_rows:
        commitment, _, _ = _row_dates(row)
        key = _month(commitment) or "No date"
        bucket = months.setdefault(key, {"ordered": 0.0, "delivered": 0.0, "balance": 0.0})
        bucket["ordered"] += _num(row.get("order_qty"))
        bucket["delivered"] += _num(row.get("delivered_qty"))
        bucket["balance"] += _num(row.get("balance_qty"))
        sup = _payload_group(row, ("SUPPLIER", "Supplier", "PROCESS UNIT")) or "Unassigned"
        sb = suppliers.setdefault(sup, {"ordered": 0.0, "delivered": 0.0, "balance": 0.0})
        sb["ordered"] += _num(row.get("order_qty"))
        sb["delivered"] += _num(row.get("delivered_qty"))
        sb["balance"] += _num(row.get("balance_qty"))

    month_rows = [
        {
            "month": _month_label(key),
            "ordered": _fmt(bucket["ordered"]),
            "delivered": _fmt(bucket["delivered"]),
            "balance": _fmt(bucket["balance"]),
        }
        for key, bucket in sorted(months.items(), key=lambda item: str(item[0]))
    ]
    sup_rows = [
        {
            "supplier": sup,
            "ordered": _fmt(b["ordered"]),
            "delivered": _fmt(b["delivered"]),
            "balance": _fmt(b["balance"]),
        }
        for sup, b in sorted(suppliers.items(), key=lambda item: -item[1]["balance"])
    ]
    tables = [
        _table("Month-wise balance (FDFP)", [
            {"key": "month", "label": "Commitment month"},
            {"key": "ordered", "label": "Ordered", "align": "right"},
            {"key": "delivered", "label": "Delivered", "align": "right"},
            {"key": "balance", "label": "Balance", "align": "right"},
        ], month_rows),
        _table("Supplier summary", [
            {"key": "supplier", "label": "Supplier"},
            {"key": "ordered", "label": "Ordered", "align": "right"},
            {"key": "delivered", "label": "Delivered", "align": "right"},
            {"key": "balance", "label": "Balance", "align": "right"},
        ], sup_rows[:50]),
    ]
    if washing_rows:
        tables.append(
            _table(
                f"Washing & desizing ({len(washing_rows):,})",
                [
                    {"key": "buyer", "label": "Buyer"},
                    {"key": "order_no", "label": "Order"},
                    {"key": "design_no", "label": "Design"},
                    {"key": "product", "label": "Product"},
                    {"key": "process", "label": "Process / Unit"},
                    {"key": "ordered", "label": "Qty mtrs", "align": "right"},
                    {"key": "delivered", "label": "Recd / Del", "align": "right"},
                ],
                [
                    {
                        "buyer": r.get("buyer") or "—",
                        "order_no": r.get("order_no") or "—",
                        "design_no": r.get("design_no") or "—",
                        "product": r.get("product") or "—",
                        "process": " · ".join(
                            p for p in (r.get("process_name"), _payload_group(r, ("PROCESS UNIT",))) if p
                        ) or "—",
                        "ordered": _fmt(_num(r.get("order_qty"))),
                        "delivered": _fmt(_num(r.get("delivered_qty"))),
                    }
                    for r in washing_rows[:200]
                ],
            )
        )
    if gada_rows:
        tables.append(
            _table(
                f"GADA / Kora material ({len(gada_rows):,})",
                [
                    {"key": "buyer", "label": "Buyer"},
                    {"key": "order_no", "label": "Order"},
                    {"key": "design_no", "label": "Design"},
                    {"key": "material", "label": "Material"},
                    {"key": "ordered", "label": "Order mts", "align": "right"},
                    {"key": "status", "label": "WH / Status"},
                ],
                [
                    {
                        "buyer": r.get("buyer") or "—",
                        "order_no": r.get("order_no") or "—",
                        "design_no": (r.get("design_no") or "—")[:35],
                        "material": _payload_group(r, ("Material", "Material Detail")) or "—",
                        "ordered": _fmt(_num(r.get("order_qty"))),
                        "status": r.get("status") or _payload_group(r, ("WH Status",)) or "—",
                    }
                    for r in gada_rows[:200]
                ],
            )
        )
    if yd_fdfp_rows:
        tables.append(
            _table(
                f"YD-FDFP combined ({len(yd_fdfp_rows):,})",
                [
                    {"key": "buyer", "label": "Buyer"},
                    {"key": "order_no", "label": "Order"},
                    {"key": "design_no", "label": "Design"},
                    {"key": "product", "label": "Product"},
                    {"key": "colour", "label": "Colour"},
                    {"key": "ordered", "label": "Qty mtrs", "align": "right"},
                ],
                [
                    {
                        "buyer": r.get("buyer") or "—",
                        "order_no": r.get("order_no") or "—",
                        "design_no": r.get("design_no") or "—",
                        "product": r.get("product") or "—",
                        "colour": r.get("colour") or "—",
                        "ordered": _fmt(_num(r.get("order_qty"))),
                    }
                    for r in yd_fdfp_rows
                ],
            )
        )
    if ocr_rows:
        tables.append(
            _table(
                f"OCR & ageing ({len(ocr_rows):,})",
                [
                    {"key": "buyer", "label": "Buyer"},
                    {"key": "order_no", "label": "Order"},
                    {"key": "date", "label": "Completion"},
                    {"key": "ageing", "label": "Ageing", "align": "right"},
                    {"key": "remarks", "label": "Remarks"},
                    {"key": "status", "label": "Status"},
                ],
                [
                    {
                        "buyer": r.get("buyer") or "—",
                        "order_no": r.get("order_no") or "—",
                        "date": r.get("commitment_date") or r.get("actual_date") or "—",
                        "ageing": _payload_group(r, ("Ageing",)) or "—",
                        "remarks": _payload_group(r, ("Remarks",)) or "—",
                        "status": r.get("status") or "—",
                    }
                    for r in ocr_rows[:200]
                ],
            )
        )

    return {
        "title": "FDFP (dyeing / printing / washing)",
        "subtitle": (
            f"{len(main_rows):,} FDFP rows · {len(washing_rows):,} Washing · "
            f"{len(gada_rows):,} GADA · {len(ocr_rows):,} OCR"
        ),
        "kpis": [
            _kpi("FDFP rows", f"{len(main_rows):,}"),
            _kpi("Ordered", _fmt(totals["ordered"])),
            _kpi("Delivered", _fmt(totals["delivered"])),
            _kpi("Balance", _fmt(totals["balance"]), tone="warn" if totals["balance"] else "default"),
            _kpi("Completion", f"{completion}%", tone="good" if completion >= 90 else "warn"),
        ],
        "series": [{"title": "On-time delivery % by month", "points": _otd(main_rows)}],
        "tables": tables,
        "notes": [],
    }


def _washing_keys() -> set[str]:
    """order_keys of YD weaving rows whose payload Process is washing/sanfo.

    Only YD_WVG rows need the payload lookup (every other source buckets by
    its lean process_name); fetching just those rows keeps the cold flow
    compute off the full payload column set.
    """
    keys: set[str] = set()
    rows = supabase.select(
        "fact_process",
        columns="order_key,process_name,payload",
        params={"source": "eq.YD_WVG"},
        paginate=True,
    )
    for row in rows:
        columns = ws._payload_columns(row.get("payload"))
        joined = f"{row.get('process_name') or ''} {ws._payload_value(columns, ('Process',)) or ''}".upper()
        if any(k in joined for k in ws.WASHING_KEYWORDS):
            key = row.get("order_key")
            if key:
                keys.add(key)
    return keys


def flow_payload() -> dict[str, Any]:
    """Process delivery buckets: ordered vs delivered vs balance per process.

    Reads the lean fact pages when warmed: every field used here is a lean
    column except the YD_WVG washing split, which _washing_keys() resolves
    from a targeted payload fetch. The previous payload-page scan (65k rows
    with per-row payload normalisation) exceeded the Worker CPU cap cold.
    """
    rows = fact_cache.read_table("fact_process")
    lean = rows is not None
    if not lean:
        rows = _rows("fact_process", PROCESS_ROWS)
    master = fact_cache.read_table("fact_master")
    if master is None:
        master = _rows("fact_master", MASTER_ROWS)

    washing: set[str] | None = None
    processes: dict[str, dict[str, float]] = {}
    for row in rows:
        source = (row.get("source") or "").upper()
        name = (row.get("process_name") or "").strip() or ws.SOURCE_PROCESS.get(source, source)
        if source == "YD_WVG":
            if lean:
                if washing is None:
                    washing = _washing_keys()
                name = "WASHING / SANFO" if (row.get("order_key") in washing) else "YD WEAVING"
            else:
                columns = ws._payload_columns(row.get("payload"))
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
