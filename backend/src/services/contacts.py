"""Buyer contacts and revocable share links for the client portal."""

from datetime import datetime, timedelta, timezone
from typing import Any

from .. import settings, supabase
from .mailer import send_email
from .normalise import normalize_order_number


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


def share_url(token: str) -> str:
    base = settings.PORTAL_BASE_URL or "http://localhost:5173"
    return f"{base}/portal/{token}"


# --- contacts -----------------------------------------------------------------

def list_contacts(buyer: str | None = None) -> list[dict[str, Any]]:
    params: dict[str, str] = {}
    if buyer:
        params["buyer"] = f"ilike.%{buyer}%"
    return supabase.select(
        "buyer_contacts",
        params=params,
        order="buyer,created_at",
        limit=500,
    )


def create_contact(payload: dict[str, Any]) -> dict[str, Any]:
    record = {
        "buyer": payload["buyer"].strip(),
        "contact_name": payload.get("contact_name", "").strip(),
        "email": payload["email"].strip().lower(),
        "created_by": payload.get("created_by", ""),
    }
    created = supabase.insert("buyer_contacts", record, returning=True)
    return created[0] if created else record


def delete_contact(contact_id: str) -> None:
    supabase.delete("buyer_contacts", params={"id": f"eq.{contact_id}"})


# --- share links ---------------------------------------------------------------

def list_share_links(order_key: str | None = None) -> list[dict[str, Any]]:
    params: dict[str, str] = {}
    if order_key:
        params["order_key"] = f"eq.{normalize_order_number(order_key)}"
    rows = supabase.select(
        "share_links",
        params=params,
        order="created_at.desc",
        limit=200,
    )
    return [_decorate_link(row) for row in rows]


def _decorate_link(row: dict[str, Any]) -> dict[str, Any]:
    expired = False
    if row.get("expires_at"):
        try:
            expires = datetime.fromisoformat(str(row["expires_at"]).replace("Z", "+00:00"))
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
            expired = expires < _now()
        except ValueError:
            expired = False
    active = not row.get("revoked") and not expired
    return {**row, "url": share_url(str(row["token"])), "expired": expired, "active": active}


def generate_share_link(
    order_key: str,
    order_no: str,
    buyer: str,
    created_by: str,
) -> dict[str, Any]:
    # Reuse the newest still-active link for this order so repeated clicks
    # do not litter the buyer with dead URLs.
    existing = [
        row
        for row in list_share_links(order_key)
        if row["active"]
    ]
    if existing:
        return existing[0]

    expires_at = _iso(_now() + timedelta(days=settings.SHARE_LINK_DAYS))
    record = {
        "order_key": normalize_order_number(order_key),
        "order_no": order_no,
        "buyer": buyer,
        "created_by": created_by,
        "revoked": False,
        "expires_at": expires_at,
    }
    created = supabase.insert("share_links", record, returning=True)
    row = created[0] if created else record
    return _decorate_link(row)


def revoke_share_link(token: str) -> dict[str, Any]:
    supabase.update(
        "share_links",
        {"revoked": True},
        params={"token": f"eq.{token}"},
        returning=False,
    )
    rows = supabase.select("share_links", params={"token": f"eq.{token}"}, limit=1)
    if not rows:
        raise LookupError("Share link not found.")
    return _decorate_link(rows[0])


def resolve_token(token: str) -> dict[str, Any] | None:
    rows = supabase.select("share_links", params={"token": f"eq.{token}"}, limit=1)
    if not rows:
        return None
    link = _decorate_link(rows[0])
    return link if link["active"] else None


def send_share_link(token: str, emails: list[str]) -> dict[str, Any]:
    link = resolve_token(token)
    if link is None:
        raise LookupError("This share link is revoked, expired or unknown.")
    url = link["url"]
    order_label = link.get("order_no") or link["order_key"]
    buyer_label = link.get("buyer") or ""
    subject = f"ATLAS order status — {order_label}"
    buyer_part = f" ({buyer_label})" if buyer_label else ""
    expires = str(link.get("expires_at") or "")[:10]
    body = (
        "Hello,\n\n"
        f"Follow the live status of order {order_label}{buyer_part}:\n\n"
        f"  {url}\n\n"
        f"This link expires on {expires} and can be revoked at any time.\n\n"
        "— ATLAS PPC control\n"
    )
    results = [
        send_email(email, subject, body)
        for email in emails
        if email.strip()
    ]
    counts = {"sent": 0, "failed": 0, "skipped": 0}
    for result in results:
        counts[result["status"]] = counts.get(result["status"], 0) + 1
    return {"url": url, "results": results, **counts}
