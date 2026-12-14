"""Department Support Ticket System with optional deadline & official tagging."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any

from .. import settings, supabase
from ..schemas import TicketCreate, TicketOfficial, TicketTagIn, TicketTransition
from ..supabase import SupabaseError
from .mailer import send_email, smtp_configured
from .normalise import normalize_order_number, to_iso_date

DEPARTMENTS = (
    "PPC",
    "YARN",
    "YD",
    "YD WEAVING",
    "GREIGE",
    "FDFP",
    "WASHING / SANFO",
    "CUT TO PACK",
    "STITCHING",
    "FINISHING",
    "QUALITY",
    "STORES",
    "MAINTENANCE",
    "MERCHANDISING",
    "DISPATCH",
)

TICKET_COLUMNS = (
    "ticket_id,ticket_code,from_department,to_department,department_email,"
    "order_no,order_key,buyer,subject,details,priority,status,has_deadline,"
    "deadline,tagged_officials,created_by,assigned_to,created_at,updated_at,"
    "resolved_at,closed_at"
)

TRANSITIONS: dict[str, set[str]] = {
    "Open": {"In Progress", "Escalated", "Resolved", "Closed"},
    "In Progress": {"Open", "Escalated", "Resolved", "Closed"},
    "Escalated": {"In Progress", "Resolved", "Closed"},
    "Resolved": {"Closed", "Open", "In Progress"},
    "Closed": {"Open"},
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _is_missing_table(err: SupabaseError) -> bool:
    text = str(err).lower()
    return "support_tickets" in text and (
        "404" in text or "not found" in text or "schema cache" in text
    )


def _deadline_state(row: dict[str, Any]) -> str:
    if not row.get("has_deadline") or not row.get("deadline"):
        return "no_deadline"
    if row.get("status") in ("Resolved", "Closed"):
        return "completed"
    try:
        due = date.fromisoformat(str(row["deadline"])[:10])
    except ValueError:
        return "no_deadline"
    today = date.today()
    if due < today:
        return "overdue"
    if (due - today).days <= 2:
        return "due_soon"
    return "on_track"


def _decorate(row: dict[str, Any]) -> dict[str, Any]:
    officials = row.get("tagged_officials")
    if not isinstance(officials, list):
        officials = []
    return {
        **row,
        "tagged_officials": officials,
        "deadline_state": _deadline_state(row),
        "is_open": row.get("status") not in ("Resolved", "Closed"),
    }


def ticket_meta() -> dict[str, Any]:
    return {
        "departments": list(DEPARTMENTS),
        "department_emails": settings.DEPARTMENT_EMAILS,
        "officials": settings.QUERY_OFFICIALS,
        "mail_configured": smtp_configured(),
        "sender_email": settings.SMTP_FROM,
    }


def list_tickets(
    *,
    status: str | None = None,
    to_department: str | None = None,
    deadline_state: str | None = None,
    search: str | None = None,
) -> dict[str, Any]:
    params: dict[str, str] = {}
    if status:
        params["status"] = f"eq.{status}"
    if to_department:
        params["to_department"] = f"eq.{to_department}"

    try:
        raw = supabase.select(
            "support_tickets",
            columns=TICKET_COLUMNS,
            params=params,
            order="created_at.desc",
            limit=500,
        )
    except SupabaseError as err:
        if _is_missing_table(err):
            return {
                "table_ready": False,
                "kpis": {
                    "total": 0,
                    "open": 0,
                    "in_progress": 0,
                    "escalated": 0,
                    "overdue": 0,
                    "no_deadline": 0,
                    "resolved": 0,
                },
                "tickets": [],
            }
        raise

    tickets = [_decorate(r) for r in raw]
    if search:
        q = search.strip().lower()
        tickets = [
            t
            for t in tickets
            if q in (t.get("ticket_code") or "").lower()
            or q in (t.get("subject") or "").lower()
            or q in (t.get("order_no") or "").lower()
            or q in (t.get("buyer") or "").lower()
            or q in (t.get("to_department") or "").lower()
            or q in (t.get("from_department") or "").lower()
        ]
    if deadline_state:
        tickets = [t for t in tickets if t.get("deadline_state") == deadline_state]

    kpis = {
        "total": len(tickets),
        "open": sum(1 for t in tickets if t.get("status") == "Open"),
        "in_progress": sum(1 for t in tickets if t.get("status") == "In Progress"),
        "escalated": sum(1 for t in tickets if t.get("status") == "Escalated"),
        "overdue": sum(1 for t in tickets if t.get("deadline_state") == "overdue"),
        "no_deadline": sum(1 for t in tickets if t.get("deadline_state") == "no_deadline"),
        "resolved": sum(1 for t in tickets if t.get("status") in ("Resolved", "Closed")),
    }
    return {
        "table_ready": True,
        "kpis": kpis,
        "tickets": tickets,
    }


def _add_event(
    ticket_id: str,
    event_type: str,
    actor: str,
    *,
    old_value: str = "",
    new_value: str = "",
    details: str = "",
) -> None:
    supabase.insert(
        "support_ticket_events",
        {
            "ticket_id": ticket_id,
            "event_type": event_type,
            "actor": actor,
            "old_value": old_value,
            "new_value": new_value,
            "details": details[:2000],
            "created_at": _now(),
        },
    )


def list_events(ticket_id: str) -> list[dict[str, Any]]:
    return supabase.select(
        "support_ticket_events",
        params={"ticket_id": f"eq.{ticket_id}"},
        order="created_at.desc",
        limit=200,
    )


def _ticket_recipients(
    ticket: dict[str, Any],
    extra_officials: list[dict[str, str]] | None = None,
) -> list[tuple[str, str]]:
    """Mail recipients for a ticket: department first, then tagged officials.

    The same address is listed only once. If there is no department mail,
    the tagged officials are the only recipients.
    """
    dept_email = (ticket.get("department_email") or "").strip()
    if not dept_email:
        dept_email = settings.DEPARTMENT_EMAILS.get(
            (ticket.get("to_department") or "").strip().upper(), ""
        )
    officials = extra_officials if extra_officials is not None else (ticket.get("tagged_officials") or [])
    recipients: list[tuple[str, str]] = []
    seen: set[str] = set()
    if dept_email:
        recipients.append((dept_email, ticket.get("to_department") or "Department"))
        seen.add(dept_email.lower())
    for official in officials:
        addr = str(official.get("email") or "").strip()
        if addr and addr.lower() not in seen:
            recipients.append((addr, str(official.get("name") or addr.split("@")[0])))
            seen.add(addr.lower())
    return recipients


def _send_ticket_emails(
    ticket: dict[str, Any],
    *,
    headline: str,
    extra_note: str = "",
    extra_officials: list[dict[str, str]] | None = None,
) -> list[dict[str, Any]]:
    recipients = _ticket_recipients(ticket, extra_officials)
    if not recipients:
        return []

    deadline_line = (
        f"Deadline       : {ticket['deadline']}"
        if ticket.get("has_deadline") and ticket.get("deadline")
        else "Deadline       : No deadline"
    )
    official_names = ", ".join(
        f"{o.get('name') or 'Official'} <{o.get('email')}>"
        for o in (ticket.get("tagged_officials") or [])
        if o.get("email")
    ) or "None"

    subject = (
        f"[ATLAS Ticket {ticket['ticket_code']}] [{ticket['priority']}] "
        f"{ticket['from_department']} -> {ticket['to_department']}: {ticket['subject']}"
    )
    base_body = "\n".join(
        [
            f"Ticket Code    : {ticket['ticket_code']}",
            f"Status         : {ticket['status']}",
            f"Priority       : {ticket['priority']}",
            f"From Dept      : {ticket['from_department']}",
            f"To Dept        : {ticket['to_department']}",
            f"Order / Buyer  : {ticket.get('order_no') or '-'} / {ticket.get('buyer') or '-'}",
            deadline_line,
            f"Tagged Officials: {official_names}",
            f"Raised By      : {ticket.get('created_by') or '-'}",
            "",
            "Details:",
            ticket.get("details") or "(No additional details)",
            *(["", f"Note: {extra_note}"] if extra_note else []),
        ]
    )
    # Old mail stays the same: first recipient is To, tagged people are in CC.
    # Extra mail: each tagged person gets a direct mail of their own too.
    # No duplicate: the first person already got the old mail as To.
    dept_email = (ticket.get("department_email") or "").strip()
    if not dept_email:
        dept_email = settings.DEPARTMENT_EMAILS.get(
            (ticket.get("to_department") or "").strip().upper(), ""
        )
    if dept_email:
        tagged = [
            (addr, name)
            for addr, name in recipients[1:]
            if addr.lower() != dept_email.lower()
        ]
    else:
        tagged = list(recipients[1:])
    to_addr = recipients[0][0]
    cc_rest = [addr for addr, _name in recipients[1:]]
    old_body = "\n".join([headline, "", base_body])
    results: list[dict[str, Any]] = [send_email(to_addr, subject, old_body, cc=cc_rest)]
    for addr, name in tagged:
        direct_body = "\n".join(
            [
                headline,
                "",
                f"Hello {name}, you are tagged on this ticket.",
                "Please help address this issue.",
                "",
                base_body,
            ]
        )
        results.append(send_email(addr, subject, direct_body))
    return results


def _normalize_officials(items: list[TicketOfficial]) -> list[dict[str, str]]:
    seen: set[str] = set()
    cleaned: list[dict[str, str]] = []
    for item in items:
        email = item.email.strip()
        if not email or "@" not in email:
            continue
        key = email.lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append({"name": item.name.strip() or email.split("@")[0], "email": email})
    return cleaned


def _send_ticket_mails_background(ticket: dict[str, Any], *, headline: str, actor: str, extra_note: str = "", extra_officials: list[dict[str, str]] | None = None) -> None:
    """Send ticket mail after the response; a Worker timeout here must never lose the saved ticket."""
    try:
        results = _send_ticket_emails(ticket, headline=headline, extra_note=extra_note, extra_officials=extra_officials)
    except Exception as error:  # noqa: BLE001 - background path; log and stop
        try:
            _add_event(ticket["ticket_id"], "email_failed", actor, details=str(error)[:2000])
        except Exception:
            pass
        return
    if results:
        statuses = ", ".join(f"{r.get('recipient')}: {r.get('status')}" for r in results)
        try:
            _add_event(ticket["ticket_id"], "email_sent", actor, details=statuses)
        except Exception:
            pass


def mail_pending_results(
    ticket: dict[str, Any],
    extra_officials: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    return [
        {"recipient": addr, "status": "sending"}
        for addr, _name in _ticket_recipients(ticket, extra_officials)
    ]


def create_ticket(payload: TicketCreate, actor: str) -> dict[str, Any]:
    now = _now()
    ticket_id = str(uuid.uuid4())
    code = f"TKT-{uuid.uuid4().hex[:6].upper()}"
    has_deadline = bool(payload.has_deadline and payload.deadline)
    deadline_iso = to_iso_date(payload.deadline) if has_deadline else None
    if has_deadline and not deadline_iso:
        raise ValueError("Invalid deadline date format. Expected YYYY-MM-DD.")

    dept_email = payload.department_email.strip() or settings.DEPARTMENT_EMAILS.get(
        payload.to_department.strip().upper(), ""
    )
    officials = _normalize_officials(payload.tagged_officials)

    record = {
        "ticket_id": ticket_id,
        "ticket_code": code,
        "from_department": payload.from_department.strip(),
        "to_department": payload.to_department.strip(),
        "department_email": dept_email,
        "order_no": payload.order_no.strip(),
        "order_key": normalize_order_number(payload.order_no),
        "buyer": payload.buyer.strip(),
        "subject": payload.subject.strip(),
        "details": payload.details.strip(),
        "priority": payload.priority,
        "status": "Open",
        "has_deadline": has_deadline,
        "deadline": deadline_iso,
        "tagged_officials": officials,
        "created_by": actor,
        "assigned_to": payload.assigned_to.strip(),
        "created_at": now,
        "updated_at": now,
    }
    created = supabase.insert("support_tickets", record, returning=True)[0]
    _add_event(
        ticket_id,
        "created",
        actor,
        new_value="Open",
        details=(
            f"{record['from_department']} -> {record['to_department']}"
            + (f" · due {deadline_iso}" if deadline_iso else " · no deadline")
            + (f" · tagged {len(officials)} official(s)" if officials else "")
        ),
    )
    return {**_decorate(created), "email_results": mail_pending_results(created)}


def _get_ticket(ticket_id: str) -> dict[str, Any]:
    rows = supabase.select(
        "support_tickets",
        columns=TICKET_COLUMNS,
        params={"ticket_id": f"eq.{ticket_id}"},
        limit=1,
    )
    if not rows:
        raise LookupError("Support ticket not found.")
    return rows[0]


def tag_officials(ticket_id: str, payload: TicketTagIn, actor: str) -> dict[str, Any]:
    current = _get_ticket(ticket_id)
    existing = current.get("tagged_officials") or []
    existing_emails = {str(o.get("email") or "").lower() for o in existing}
    incoming = _normalize_officials(payload.officials)
    added = [o for o in incoming if o["email"].lower() not in existing_emails]
    merged = [*existing, *added]

    updated = supabase.update(
        "support_tickets",
        {"tagged_officials": merged, "updated_at": _now()},
        params={"ticket_id": f"eq.{ticket_id}"},
        returning=True,
    )[0]

    names = ", ".join(f"{o['name']} ({o['email']})" for o in incoming)
    _add_event(
        ticket_id,
        "tagged",
        actor,
        new_value=names,
        details=payload.note.strip(),
    )
    return {
        **_decorate(updated),
        "email_results": mail_pending_results(updated, incoming),
    }


def transition_ticket(
    ticket_id: str, payload: TicketTransition, actor: str
) -> dict[str, Any]:
    current = _get_ticket(ticket_id)
    old_status = current["status"]
    new_status = payload.status
    if new_status != old_status and new_status not in TRANSITIONS.get(old_status, set()):
        raise ValueError(f"Cannot move ticket from '{old_status}' to '{new_status}'.")

    now = _now()
    patch: dict[str, Any] = {"status": new_status, "updated_at": now}
    if new_status == "Resolved":
        patch["resolved_at"] = now
    if new_status == "Closed":
        patch["closed_at"] = now
    if payload.assigned_to is not None:
        patch["assigned_to"] = payload.assigned_to.strip()
    if payload.has_deadline is not None:
        if payload.has_deadline and payload.deadline:
            due = to_iso_date(payload.deadline)
            if not due:
                raise ValueError("Invalid deadline date format.")
            patch["has_deadline"] = True
            patch["deadline"] = due
        elif not payload.has_deadline:
            patch["has_deadline"] = False
            patch["deadline"] = None

    updated = supabase.update(
        "support_tickets",
        patch,
        params={"ticket_id": f"eq.{ticket_id}"},
        returning=True,
    )[0]

    _add_event(
        ticket_id,
        "status_changed" if new_status != old_status else "comment",
        actor,
        old_value=old_status if new_status != old_status else "",
        new_value=new_status if new_status != old_status else "",
        details=payload.notes.strip(),
    )
    return {**_decorate(updated), "email_results": mail_pending_results(updated) if new_status in ("Escalated", "Resolved") and new_status != old_status else []}
