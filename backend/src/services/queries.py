"""Query / escalation workflow: raise, acknowledge, escalate, resolve, close."""

from datetime import datetime, timezone
from typing import Any

from .. import settings, supabase
from ..schemas import QueryCreate, QueryTransition
from .mailer import send_email
from .normalise import normalize_order_number

QUERY_COLUMNS = (
    "query_id,order_key,order_no,buyer,raised_by,raised_via,subject,details,"
    "severity,status,assigned_to,escalation_level,created_at,updated_at,"
    "resolved_at,closed_at"
)

# Legal status moves. Anything not listed is rejected with409.
TRANSITIONS: dict[str, set[str]] = {
    "Open": {"Acknowledged", "Escalated", "Resolved", "Closed"},
    "Acknowledged": {"Escalated", "Resolved", "Closed"},
    "Escalated": {"Acknowledged", "Resolved", "Closed"},
    "Resolved": {"Closed", "Acknowledged"},
    "Closed": set(),
}

ALLOWED_STATUSES = frozenset(TRANSITIONS)

# A portal token is unauthenticated; cap how many open queries one order
# can accumulate so a leaked link cannot be used to flood the inbox.
PORTAL_OPEN_QUERY_CAP = 20


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def list_queries(status: str | None = None, buyer: str | None = None) -> list[dict[str, Any]]:
    params: dict[str, str] = {}
    if status:
        if status not in ALLOWED_STATUSES:
            raise ValueError(f"Unknown status filter: {status}")
        params["status"] = f"eq.{status}"
    if buyer:
        params["buyer"] = f"ilike.%{buyer}%"
    rows = supabase.select(
        "queries",
        columns=QUERY_COLUMNS,
        params=params,
        order="created_at.desc",
        limit=500,
    )
    return [_decorate(row) for row in rows]


def _decorate(row: dict[str, Any]) -> dict[str, Any]:
    return {**row, "is_open": row.get("status") not in ("Resolved", "Closed")}


def get_query(query_id: str) -> dict[str, Any]:
    rows = supabase.select(
        "queries",
        columns=QUERY_COLUMNS,
        params={"query_id": f"eq.{query_id}"},
        limit=1,
    )
    if not rows:
        raise LookupError("Query not found.")
    return _decorate(rows[0])


def list_events(query_id: str) -> list[dict[str, Any]]:
    return supabase.select(
        "query_events",
        params={"query_id": f"eq.{query_id}"},
        order="created_at.desc",
        limit=200,
    )


def _event(
    query_id: str,
    event_type: str,
    actor: str,
    *,
    old_value: str = "",
    new_value: str = "",
    details: str = "",
) -> None:
    supabase.insert(
        "query_events",
        {
            "query_id": query_id,
            "event_type": event_type,
            "actor": actor,
            "old_value": old_value,
            "new_value": new_value,
            "details": details[:2000],
            "created_at": _now(),
        },
    )


def _official(level: int) -> dict[str, str] | None:
    officials = settings.QUERY_OFFICIALS
    if not officials:
        return None
    index = max(0, min(level, len(officials) - 1))
    return officials[index]


def _notify(level: int, subject: str, body: str, query_id: str) -> None:
    target = _official(level)
    if target is None:
        return
    send_email(target["email"], subject, body, query_id=query_id)


def create_query(payload: QueryCreate, actor: str, *, via: str = "internal") -> dict[str, Any]:
    import uuid as _uuid

    query_id = str(_uuid.uuid4())
    now = _now()
    order_key = normalize_order_number(payload.order_no) if payload.order_no else ""
    if via == "portal" and order_key:
        open_rows = supabase.select(
            "queries",
            columns="query_id",
            params={
                "order_key": f"eq.{order_key}",
                "status": f"in.(Open,Acknowledged,Escalated)",
            },
            limit=PORTAL_OPEN_QUERY_CAP + 1,
        )
        if len(open_rows) >= PORTAL_OPEN_QUERY_CAP:
            raise LookupError(
                "This order already has the maximum number of open queries. "
                "Please wait for the current ones to be resolved."
            )
    level = 0
    target = _official(level)
    record = {
        "query_id": query_id,
        "order_key": order_key,
        "order_no": payload.order_no.strip(),
        "buyer": payload.buyer.strip(),
        "raised_by": actor or payload.raised_by or "buyer",
        "raised_via": via,
        "subject": payload.subject.strip(),
        "details": payload.details.strip(),
        "severity": payload.severity,
        "status": "Open",
        "assigned_to": target["label"] if target else "",
        "escalation_level": level,
        "created_at": now,
        "updated_at": now,
    }
    created = supabase.insert("queries", record, returning=True)
    row = created[0] if created else record
    _event(query_id, "Raised", record["raised_by"], new_value="Open",
           details=payload.subject.strip())
    _notify(
        level,
        f"[ATLAS Query] {payload.severity}: {payload.subject.strip()}",
        (
            f"A new query has been raised.\n\n"
            f"Order: {payload.order_no or '-'}\n"
            f"Buyer: {payload.buyer or '-'}\n"
            f"Severity: {payload.severity}\n"
            f"From: {record['raised_via']}\n\n"
            f"{payload.subject.strip()}\n\n{payload.details.strip()}\n"
        ),
        query_id,
    )
    return _decorate(row)


def transition(payload: QueryTransition, actor: str) -> dict[str, Any]:
    current = get_query(payload.query_id)
    old_status = current["status"]
    new_status = payload.status
    if new_status == old_status:
        raise ValueError(f"Query is already {new_status}.")
    if new_status not in TRANSITIONS.get(old_status, set()):
        raise ValueError(f"Cannot move a query from {old_status} to {new_status}.")

    now = _now()
    values: dict[str, Any] = {"status": new_status, "updated_at": now}
    if new_status == "Escalated":
        values["escalation_level"] = current.get("escalation_level", 0) + 1
    if new_status == "Resolved":
        values["resolved_at"] = now
    if new_status == "Closed":
        values["closed_at"] = now

    supabase.update(
        "queries",
        values,
        params={"query_id": f"eq.{payload.query_id}", "status": f"eq.{old_status}"},
        returning=False,
    )
    _event(
        payload.query_id,
        f"Status {new_status}",
        actor,
        old_value=old_status,
        new_value=new_status,
        details=payload.notes.strip(),
    )

    level = current.get("escalation_level", 0)
    if new_status == "Escalated":
        level = values["escalation_level"]
    subject = f"[ATLAS Query] {new_status}: {current['subject']}"
    body = (
        f"Query {new_status}.\n\n"
        f"Order: {current.get('order_no') or '-'}\n"
        f"Buyer: {current.get('buyer') or '-'}\n"
        f"From {old_status} to {new_status} by {actor}.\n\n"
        f"{payload.notes.strip() or current['subject']}\n"
    )
    if new_status == "Escalated":
        _notify(level, subject, body, payload.query_id)
    elif new_status in ("Resolved", "Closed"):
        # Keep the ladder informed; level 0 sees the outcome too.
        _notify(0, subject, body, payload.query_id)

    updated = get_query(payload.query_id)
    return updated
