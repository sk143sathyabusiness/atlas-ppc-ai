"""Shared portal order payloads.

Used by the token-link portal (`/portal/{token}`), the client PO session
(`/portal/session/...`) and the merchandiser client preview. The payload
contains the order detail plus that order's queries; session callers pass
the token's buyer_key so an order that belongs to another buyer is denied.
"""

from typing import Any

from .. import supabase
from . import analytics
from . import queries as query_service
from .contacts import buyer_key_for
from .normalise import normalize_order_number, normalize_text, to_number


def find_order(order_no: str) -> dict[str, Any] | None:
    """Find one fact_master row by order number (normalized match)."""
    key = normalize_order_number(order_no)
    if not key:
        return None
    rows = supabase.select(
        "fact_master",
        params={"order_key": f"eq.{key}"},
        limit=1,
    )
    if rows:
        return rows[0]
    rows = supabase.select(
        "fact_master",
        params={"order_no": f"eq.{order_no.strip()}"},
        limit=1,
    )
    return rows[0] if rows else None


def order_queries_for(order_key: str) -> list[dict[str, Any]]:
    return [
        row
        for row in query_service.list_queries()
        if row.get("order_key") == order_key
    ]


def order_payload(
    order_key: str,
    *,
    buyer_key: str | None = None,
) -> dict[str, Any] | None:
    """Build {order, queries, buyer} for one order, optionally buyer-checked."""
    detail = analytics.order_detail(order_key)
    if detail is None:
        return None
    if buyer_key is not None:
        if normalize_text(detail.get("buyer") or "") != buyer_key.lower():
            return None
    return {
        "order": detail,
        "queries": order_queries_for(detail.get("order_key") or order_key),
        "buyer": detail.get("buyer") or "",
    }


def link_payload(link: dict[str, Any]) -> dict[str, Any] | None:
    """Payload for a share-link token: order + queries + buyer + expiry."""
    order_key = link.get("order_key") or ""
    payload = order_payload(order_key)
    if payload is None:
        return None
    payload["buyer"] = link.get("buyer") or payload["buyer"]
    payload["expires_at"] = link.get("expires_at")
    return payload


def buyer_order_list(buyer_key: str) -> list[dict[str, Any]]:
    """Compact order list (order_key, order_no, ex_factory, completion_pct)
    for every order of one buyer_key. Single-order lookups only for detail;
    the list itself is one select on fact_master by buyer."""
    rows = supabase.select(
        "fact_master",
        params={"select": "buyer"},
        limit=500,
    )
    raw_buyer = None
    for row in rows:
        if buyer_key_for(str(row.get("buyer") or "")) == buyer_key:
            raw_buyer = str(row["buyer"])
            break
    if raw_buyer is None:
        return []
    order_rows = supabase.select(
        "fact_master",
        columns="order_key,order_no,ex_factory,po_qty,shipped_qty",
        params={"buyer": f"eq.{raw_buyer}"},
        limit=500,
    )
    orders: dict[str, dict[str, Any]] = {}
    for row in order_rows:
        key = str(row.get("order_key") or "")
        if not key:
            continue
        bucket = orders.setdefault(
            key,
            {
                "order_key": key,
                "order_no": row.get("order_no") or "",
                "ex_factory": None,
                "po_qty": 0.0,
                "shipped_qty": 0.0,
            },
        )
        bucket["po_qty"] += to_number(row.get("po_qty"))
        bucket["shipped_qty"] += to_number(row.get("shipped_qty"))
        if not bucket["ex_factory"] and row.get("ex_factory"):
            bucket["ex_factory"] = row["ex_factory"]
    result: list[dict[str, Any]] = []
    for key in sorted(orders, key=lambda item: (orders[item]["order_no"], item)):
        bucket = orders[key]
        po = bucket["po_qty"]
        done = bucket["shipped_qty"]
        completion = min(done / po * 100, 100) if po > 0 else 0
        result.append(
            {
                "order_key": key,
                "order_no": bucket["order_no"],
                "ex_factory": bucket["ex_factory"],
                "completion_pct": round(completion),
            }
        )
    return result
