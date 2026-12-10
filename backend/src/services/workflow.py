"""Curated production workflow tree with live figures from cached dashboards."""

from datetime import datetime, timezone
from typing import Any

from .. import redis_cache, supabase
from . import analytics, fact_cache, response_cache

STAGE_ORDER = ["yarn", "dye", "weave", "greige", "fdfp", "cut", "shipping"]
FLOW_STAGES = STAGE_ORDER
STAGE_LABELS = {
    "yarn": "Yarn buying",
    "dye": "Dyeing",
    "weave": "Weaving / washing",
    "greige": "Greige",
    "fdfp": "FDFP",
    "cut": "Cut to pack",
    "shipping": "Shipping",
}
SOURCE_STAGE = {
    "YARN": "yarn",
    "YD": "dye",
    "YD_WVG": "weave",
    "GREIGE": "greige",
    "FDFP": "fdfp",
}
POS_PREFIX = "workflow:pos:"
LIVE_SOURCES = ("YARN", "YD", "YD_WVG", "GREIGE", "FDFP")


def _facts_for_workflow() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Use cached facts when available, otherwise bounded per-stage queries.

    A local backend without Redis must not walk the whole fact_process table;
    the free Workers plan cannot afford that CPU cost either.
    """
    cached = fact_cache.read()
    if cached is not None:
        return cached
    master = supabase.select(
        "fact_master", columns=fact_cache.MASTER_COLUMNS, limit=500
    )
    process: list[dict[str, Any]] = []
    for source in LIVE_SOURCES:
        process.extend(
            supabase.select(
                "fact_process",
                columns=fact_cache.PROCESS_COLUMNS,
                params={"source": f"eq.{source}"},
                limit=500,
            )
        )
    return master, process


def _dashboard_for_workflow() -> dict[str, Any]:
    """Small dashboard substitute for local runs without the Redis cache."""
    if redis_cache.configured() and fact_cache.read() is not None:
        return analytics.dashboard()
    master, process = _facts_for_workflow()
    totals = analytics._stage_totals(process)
    stages = []
    for source, bucket in sorted(totals.items()):
        ordered = _number(bucket.get("ordered"))
        stages.append(
            {
                "source": source,
                "rows": int(bucket.get("rows") or 0),
                "ordered_qty": round(ordered, 0),
                "delivered_qty": round(_number(bucket.get("delivered")), 0),
                "balance_qty": round(_number(bucket.get("balance")), 0),
                "completion_pct": _pct(_number(bucket.get("delivered")), ordered),
            }
        )
    cut_rows = [row for row in master if "CUT TO PACK" in (row.get("processes") or [])]
    cut_qty = sum(_number(row.get("po_qty")) for row in cut_rows)
    cut_shipped = sum(_number(row.get("shipped_qty")) for row in cut_rows)
    po_qty = sum(_number(row.get("po_qty")) for row in master)
    shipped_qty = sum(_number(row.get("shipped_qty")) for row in master)
    return {
        "stages": {
            "stages": stages,
            "cut_to_pack": {
                "ordered_qty": round(cut_qty, 0),
                "delivered_qty": round(cut_shipped, 0),
                "balance_qty": round(max(cut_qty - cut_shipped, 0), 0),
                "rows": len(cut_rows),
                "completion_pct": _pct(cut_shipped, cut_qty),
            },
        },
        "overview": {
            "po_qty": round(po_qty, 0),
            "shipped_qty": round(shipped_qty, 0),
            "balance_qty": round(max(po_qty - shipped_qty, 0), 0),
        },
        "watchlist": [],
        "generated_at": None,
    }


def _number(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _qty(value: float) -> str:
    return f"{int(round(value)):,}"


def _stage_node(
    node_id: str,
    label: str,
    tone: str,
    bucket: dict[str, Any] | None,
    route: str | None,
) -> dict[str, Any]:
    bucket = bucket or {}
    ordered = _number(bucket.get("ordered_qty"))
    delivered = _number(bucket.get("delivered_qty"))
    balance = _number(bucket.get("balance_qty"))
    node: dict[str, Any] = {
        "id": node_id,
        "label": label,
        "tone": tone,
        "metric": _qty(ordered),
        "detail": f"{_qty(balance)} balance · {int(round(_number(bucket.get('rows')))):,} rows",
        "completion": round(_number(bucket.get("completion_pct")), 1),
        "children": [],
    }
    if route:
        node["route"] = route
    return node


def _leaf(node_id: str, label: str, detail: str, tone: str) -> dict[str, Any]:
    return {
        "id": node_id,
        "label": label,
        "tone": tone,
        "detail": detail,
        "children": [],
    }


def _build() -> dict[str, Any]:
    dashboard = _dashboard_for_workflow()
    stages = {
        str(row.get("source")): row
        for row in (dashboard.get("stages") or {}).get("stages") or []
    }
    cut = (dashboard.get("stages") or {}).get("cut_to_pack") or {}
    watchlist = dashboard.get("watchlist") or []
    overview = dashboard.get("overview") or {}

    yarn = _stage_node("yarn", "Yarn buying", "sky", stages.get("YARN"), "/stages/YARN")
    yarn["children"] = [
        _leaf("yarn-po", "Supplier & purchase orders", "Raise PO, confirm count, grey width and delivery terms", "sky"),
        _leaf("yarn-in", "Yarn received", "Gate-in quantity against the purchase order", "sky"),
        _leaf("yarn-test", "Yarn testing", "Count, strength and moisture before dyeing", "sky"),
    ]

    dye = _stage_node("dye", "Dyeing & weaving", "violet", stages.get("YD"), "/stages/YD")
    weave = _stage_node("weave", "Weaving / washing", "indigo", stages.get("YD_WVG"), "/stages/YD_WVG")
    dye["children"] = [
        weave,
        _leaf("dye-dip", "Lab dip approval", "Approve lab dip against the buyer shade standard", "violet"),
        _leaf("dye-lot", "Dye lot planning", "Group shades into lots and machine slots", "violet"),
        _leaf("dye-bulk", "Bulk dyeing", "Dye the approved lot and record machine output", "violet"),
        _leaf("dye-check", "Shade & fastness check", "Compare bulk shade, wash and rub fastness", "violet"),
    ]
    weave["children"] = [
        _leaf("weave-warp", "Warping", "Prepare warper beams for weaving", "indigo"),
        _leaf("weave-run", "Weaving", "Weave grey fabric to the approved construction", "indigo"),
        _leaf("weave-wash", "Washing", "Wash down and record grey width", "indigo"),
    ]

    greige = _stage_node("greige", "Greige", "amber", stages.get("GREIGE"), "/stages/GREIGE")
    greige["children"] = [
        _leaf("greige-inspect", "Grey inspection", "Inspect greige and record faults per roll", "amber"),
        _leaf("greige-mark", "Fault marking", "Mark and segregate rolls needing repair", "amber"),
        _leaf("greige-issue", "Issue to process", "Release approved grey fabric to FDFP", "amber"),
    ]

    fdfp = _stage_node("fdfp", "FDFP", "emerald", stages.get("FDFP"), "/stages/FDFP")
    fdfp["children"] = [
        _leaf("fdfp-finish", "Finishing", "Dye, print and finish to the approved hand feel", "emerald"),
        _leaf("fdfp-shade", "Shade & width check", "Verify shade, width and shrinkage before cutting", "emerald"),
        _leaf("fdfp-release", "Fabric release", "Release inspected fabric to the cutting floor", "emerald"),
    ]

    cut_node = _stage_node("cut", "Cut to pack", "rose", cut, "/cut-to-pack")
    cut_node["children"] = [
        _leaf("cut-marker", "Marker planning", "Plan markers for the approved fabric width", "rose"),
        _leaf("cut-cut", "Cutting", "Lay fabric and cut panels to the marker", "rose"),
        _leaf("cut-sew", "Sewing", "Stitch panels and record line output", "rose"),
        _leaf("cut-pack", "Packing", "Pack and label by buyer, style and size", "rose"),
        _leaf("cut-carton", "Carton & audit", "Carton count and pre-dispatch audit", "rose"),
    ]

    shipping = _stage_node(
        "shipping",
        "Shipping",
        "slate",
        {
            "ordered_qty": overview.get("po_qty"),
            "delivered_qty": overview.get("shipped_qty"),
            "balance_qty": overview.get("balance_qty"),
            "rows": len(watchlist),
        },
        "/orders",
    )
    shipping["children"] = [
        _leaf("ship-ex", "Ex-factory", "Confirm ex-factory date and final carton count", "slate"),
        _leaf("ship-docs", "Dispatch documents", "Invoice, packing list and buyer delivery note", "slate"),
        _leaf("ship-watch", "Delivery watchlist", f"{len(watchlist)} orders need attention", "slate"),
        _leaf("ship-close", "Order closure", "Archive the PO with final shipment evidence", "slate"),
    ]

    return {
        "root": {
            "id": "production",
            "label": "Textile production",
            "tone": "ink",
            "detail": "Yarn buying to cut to pack and shipping",
            "children": [yarn, dye, greige, fdfp, cut_node, shipping],
        },
        "generated_at": dashboard.get("generated_at"),
    }


def tree() -> dict[str, Any]:
    cached = response_cache.get("workflow")
    if cached is not None:
        return cached
    payload = _build()
    response_cache.set("workflow", payload)
    return payload


def _pct(delivered: float, ordered: float) -> float:
    return round(min(delivered / ordered * 100, 100) if ordered else 0, 1)


def _pos_payloads() -> dict[str, dict[str, Any]]:
    """Aggregate PO progress once from the cached fact tables.

    Called by the local warmer, never on a Worker request: walking the full
    process table would exceed the free plan's CPU budget.
    """
    master, process = _facts_for_workflow()
    plans: dict[str, dict[str, Any]] = {}
    for row in master:
        key = row.get("order_key")
        if not key:
            continue
        plan = plans.setdefault(
            key,
            {
                "order_no": row.get("order_no") or "",
                "buyer": row.get("buyer") or "",
                "po_qty": 0.0,
                "shipped_qty": 0.0,
                "processes": set(),
            },
        )
        plan["po_qty"] += _number(row.get("po_qty"))
        plan["shipped_qty"] += _number(row.get("shipped_qty"))
        plan["processes"].update(row.get("processes") or [])

    stages: dict[str, dict[str, dict[str, Any]]] = {}
    for row in process:
        key = row.get("order_key")
        stage = SOURCE_STAGE.get(str(row.get("source") or ""))
        if not key or not stage:
            continue
        bucket = stages.setdefault(stage, {}).setdefault(
            key,
            {
                "ordered_qty": 0.0,
                "delivered_qty": 0.0,
                "balance_qty": 0.0,
                "order_no": row.get("order_no") or "",
                "buyer": row.get("buyer") or "",
            },
        )
        bucket["ordered_qty"] += _number(row.get("order_qty"))
        bucket["delivered_qty"] += _number(row.get("delivered_qty"))
        bucket["balance_qty"] += _number(row.get("balance_qty"))

    generated_at = datetime.now(timezone.utc).isoformat()
    orders: list[dict[str, Any]] = []
    for key in sorted(set(plans) | {k for rows in stages.values() for k in rows}):
        plan = plans.get(key, {})
        po_qty = _number(plan.get("po_qty"))
        shipped = _number(plan.get("shipped_qty"))
        tags = plan.get("processes") or set()
        progress: dict[str, dict[str, Any]] = {}
        for stage, rows in stages.items():
            bucket = rows.get(key)
            if not bucket:
                continue
            progress[stage] = {
                "ordered_qty": round(bucket["ordered_qty"], 0),
                "delivered_qty": round(bucket["delivered_qty"], 0),
                "balance_qty": round(bucket["balance_qty"], 0),
                "completion_pct": _pct(bucket["delivered_qty"], bucket["ordered_qty"]),
            }

        current = "yarn"
        for stage in reversed(STAGE_ORDER[:5]):
            bucket = progress.get(stage)
            if bucket and (bucket["balance_qty"] > 0 or bucket["delivered_qty"] > 0):
                current = stage
                break
        if "CUT TO PACK" in tags and (not po_qty or shipped < po_qty):
            current = "cut"
        if po_qty and shipped >= po_qty:
            current = "shipping"

        shipment = _pct(shipped, po_qty) if po_qty else 0.0
        current_index = FLOW_STAGES.index(current)
        weight = 0.0
        for index, stage in enumerate(FLOW_STAGES):
            if index < current_index:
                weight += 1.0
            elif index == current_index:
                if stage in ("cut", "shipping"):
                    weight += shipment / 100
                else:
                    bucket = progress.get(stage)
                    weight += (bucket["completion_pct"] / 100) if bucket else 0.0
        flow_pct = round(min(weight / len(FLOW_STAGES) * 100, 100), 1)
        orders.append(
            {
                "order_key": key,
                "order_no": plan.get("order_no")
                or next(
                    (rows[key]["order_no"] for rows in stages.values() if key in rows and rows[key]["order_no"]),
                    key,
                ),
                "buyer": plan.get("buyer")
                or next(
                    (rows[key]["buyer"] for rows in stages.values() if key in rows and rows[key]["buyer"]),
                    "",
                ),
                "current_stage": current,
                "current_stage_label": STAGE_LABELS[current],
                "completion_pct": flow_pct,
                "shipment_pct": shipment,
                "stages": progress,
            }
        )

    orders.sort(key=lambda row: (row["buyer"], row["order_no"]))
    payloads: dict[str, dict[str, Any]] = {
        "all": {"stage": "all", "generated_at": generated_at, "orders": orders}
    }
    for stage in STAGE_ORDER:
        selected = [
            {
                **order,
                "stage_completion_pct": order["stages"].get(stage, {}).get(
                    "completion_pct", 0
                ),
            }
            for order in orders
            if stage in order["stages"] or order["current_stage"] == stage
        ]
        payloads[stage] = {
            "stage": stage,
            "generated_at": generated_at,
            "orders": selected,
        }
    return payloads


def stage_positions() -> dict[str, dict[str, Any]]:
    payloads = _pos_payloads()
    for stage, payload in payloads.items():
        response_cache.set(POS_PREFIX + stage, payload)
    return payloads


def pos(stage: str) -> dict[str, Any]:
    if stage not in STAGE_ORDER and stage != "all":
        raise ValueError("unknown workflow stage")
    cached = response_cache.get(POS_PREFIX + stage)
    if cached is not None:
        return cached
    if not redis_cache.configured():
        payloads = _pos_payloads()
        return payloads.get(
            stage,
            {"stage": stage, "generated_at": None, "orders": []},
        )
    return {
        "stage": stage,
        "generated_at": None,
        "orders": [],
        "stale": True,
        "hint": "Run scripts/warm_redis.py to precompute PO progress.",
    }
