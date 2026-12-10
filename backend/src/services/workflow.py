"""Curated production workflow tree with live figures from cached dashboards."""

from typing import Any

from . import analytics, response_cache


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
    dashboard = analytics.dashboard()
    stages = {
        str(row.get("source")): row
        for row in (dashboard.get("stages") or {}).get("stages") or []
    }
    cut = (dashboard.get("stages") or {}).get("cut_to_pack") or {}
    watchlist = dashboard.get("watchlist") or []
    overview = dashboard.get("overview") or {}

    yarn = _stage_node("yarn", "Yarn buying", "sky", stages.get("YARN"), "/stages/YARN")
    yarn["children"] = [
        _leaf("yarn-po", "Supplier & purchase orders", "Raise PO, confirm yarn count and grey width", "sky"),
        _leaf("yarn-in", "Yarn received", "Gate-in quantity against the purchase order", "sky"),
        _leaf("yarn-test", "Yarn testing", "Count, strength and moisture before dyeing", "sky"),
    ]

    dye = _stage_node("dye", "Dyeing & weaving", "violet", stages.get("YD"), "/stages/YD")
    weave = _stage_node("weave", "Weaving / washing", "indigo", stages.get("YD_WVG"), "/stages/YD_WVG")
    dye["children"] = [
        weave,
        _leaf("dye-shade", "Shade approval", "Lab dip sign-off before bulk dyeing", "violet"),
        _leaf("dye-lot", "Lot planning", "Group shades into dye lots and machine slots", "violet"),
    ]

    greige = _stage_node("greige", "Greige", "amber", stages.get("GREIGE"), "/stages/GREIGE")
    greige["children"] = [
        _leaf("greige-inspect", "Grey inspection", "Record grey faults and warn before processing", "amber"),
        _leaf("greige-issue", "Issue to process", "Release approved grey fabric to FDFP", "amber"),
    ]

    fdfp = _stage_node("fdfp", "FDFP", "emerald", stages.get("FDFP"), "/stages/FDFP")
    fdfp["children"] = [
        _leaf("fdfp-finish", "Finishing", "Dye, print and finish to the approved hand feel", "emerald"),
        _leaf("fdfp-check", "Fabric check", "Shade, width and shrinkage before cutting", "emerald"),
    ]

    cut_node = _stage_node("cut", "Cut to pack", "rose", cut, "/cut-to-pack")
    cut_node["children"] = [
        _leaf("cut-marker", "Marker & cutting", "Plan markers, lay fabric and cut panels", "rose"),
        _leaf("cut-sew", "Sewing", "Stitch panels and record line output", "rose"),
        _leaf("cut-pack", "Packing", "Pack, label and carton by buyer and size", "rose"),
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
