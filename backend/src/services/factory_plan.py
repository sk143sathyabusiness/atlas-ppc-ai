"""Factory line-by-line plan analytics over fact_factory_plan."""

from __future__ import annotations

from typing import Any

from .. import supabase
from ..supabase import SupabaseError
from . import response_cache

FACTORY_PLAN_COLUMNS = (
    "id,unit,line,plan_date,yd_status,fdfp_status,trims_status,buyer,"
    "order_no,order_key,design_no,product,size,colour,qty,sam,operators,"
    "prod_per_operator,target_qty,remarks"
)


def _num(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _all_rows() -> tuple[list[dict[str, Any]], bool]:
    cached = response_cache.get("factory_plan:rows")
    if cached is not None:
        return cached, True
    try:
        rows = supabase.select(
            "fact_factory_plan", columns=FACTORY_PLAN_COLUMNS, paginate=True
        )
    except SupabaseError as err:
        text = str(err).lower()
        if "fact_factory_plan" in text and ("404" in text or "not found" in text or "schema cache" in text):
            return [], False
        raise
    response_cache.set("factory_plan:rows", rows)
    return rows, True


def _is_ready(flag: str) -> bool:
    code = (flag or "").strip().upper()
    return code in {"R", "RS", "READY", "OK", "REC", "RECEIVED", "YES"}


def _is_pending(flag: str) -> bool:
    code = (flag or "").strip().upper()
    return bool(code) and code not in {"NA", "N/A", "-"} and not _is_ready(code)


def get_factory_plan(
    *,
    unit: str | None = None,
    buyer: str | None = None,
    search: str | None = None,
    limit: int = 250,
) -> dict[str, Any]:
    all_rows, table_ready = _all_rows()

    units_all = sorted({r.get("unit") or "" for r in all_rows if r.get("unit")})
    buyers_all = sorted({r.get("buyer") or "" for r in all_rows if r.get("buyer")})

    filtered = all_rows
    if unit:
        u = unit.strip().lower()
        filtered = [r for r in filtered if (r.get("unit") or "").strip().lower() == u]
    if buyer:
        b = buyer.strip().lower()
        filtered = [r for r in filtered if (r.get("buyer") or "").strip().lower() == b]
    if search:
        q = search.strip().lower()
        filtered = [
            r
            for r in filtered
            if q in (r.get("order_no") or "").lower()
            or q in (r.get("design_no") or "").lower()
            or q in (r.get("product") or "").lower()
            or q in (r.get("buyer") or "").lower()
            or q in (r.get("unit") or "").lower()
            or q in (r.get("line") or "").lower()
        ]

    unit_map: dict[str, dict[str, Any]] = {}
    yd_ready = yd_pending = fdfp_ready = fdfp_pending = trims_ready = trims_pending = 0
    total_qty = 0.0
    total_target = 0.0
    total_operators = 0.0
    lines_set: set[tuple[str, str]] = set()

    for row in filtered:
        u_name = row.get("unit") or "Unassigned"
        l_name = row.get("line") or ""
        if l_name:
            lines_set.add((u_name, l_name))
        qty = _num(row.get("qty"))
        target = _num(row.get("target_qty"))
        ops = _num(row.get("operators"))
        total_qty += qty
        total_target += target
        total_operators += ops

        bucket = unit_map.setdefault(
            u_name,
            {
                "unit": u_name,
                "lines": set(),
                "rows": 0,
                "qty": 0.0,
                "target": 0.0,
                "yd_ready": 0,
                "fdfp_ready": 0,
                "trims_ready": 0,
            },
        )
        if l_name:
            bucket["lines"].add(l_name)
        bucket["rows"] += 1
        bucket["qty"] += qty
        bucket["target"] += target

        yd = row.get("yd_status") or ""
        fdfp = row.get("fdfp_status") or ""
        trims = row.get("trims_status") or ""
        if _is_ready(yd):
            yd_ready += 1
            bucket["yd_ready"] += 1
        elif _is_pending(yd):
            yd_pending += 1
        if _is_ready(fdfp):
            fdfp_ready += 1
            bucket["fdfp_ready"] += 1
        elif _is_pending(fdfp):
            fdfp_pending += 1
        if _is_ready(trims):
            trims_ready += 1
            bucket["trims_ready"] += 1
        elif _is_pending(trims):
            trims_pending += 1

    unit_summary = [
        {
            "unit": b["unit"],
            "lines": len(b["lines"]),
            "rows": b["rows"],
            "qty": round(b["qty"], 1),
            "target": round(b["target"], 1),
            "yd_ready": b["yd_ready"],
            "fdfp_ready": b["fdfp_ready"],
            "trims_ready": b["trims_ready"],
        }
        for b in sorted(unit_map.values(), key=lambda x: -x["qty"])
    ]

    return {
        "table_ready": table_ready,
        "total_rows": len(filtered),
        "units": units_all,
        "buyers": buyers_all,
        "kpis": {
            "units": len(unit_map),
            "lines": len(lines_set),
            "rows": len(filtered),
            "planned_qty": round(total_qty, 1),
            "daily_target": round(total_target, 1),
            "operators": round(total_operators, 1),
            "yd_ready": yd_ready,
            "yd_pending": yd_pending,
            "fdfp_ready": fdfp_ready,
            "fdfp_pending": fdfp_pending,
            "trims_ready": trims_ready,
            "trims_pending": trims_pending,
        },
        "unit_summary": unit_summary,
        "rows": filtered[:limit],
    }
