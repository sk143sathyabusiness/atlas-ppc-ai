"""Merchandiser client view: handled buyers, their orders and
portal-access emails. The merchandiser is identified by the logged-in
Supabase email matched against merchandiser contacts."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import settings, supabase
from ..auth import require_write_access
from ..schemas import MerchandiserSendAccessIn
from ..services import contacts, orders as order_service
from ..services import mailer

router = APIRouter(tags=["merchandiser"])


def _merchandiser_rows() -> list[dict[str, Any]]:
    rows = supabase.select(
        "buyer_contacts",
        params={"person_type": "eq.merchandiser"},
        limit=500,
    )
    return rows


def _contacts_for_actor(actor: str) -> list[dict[str, Any]]:
    rows = _merchandiser_rows()
    return [
        row
        for row in rows
        if (row.get("email") or "").lower() == (actor or "").lower()
    ]


def _handled_buyer_keys(contacts: list[dict[str, Any]]) -> list[str]:
    keys: list[str] = []
    for row in contacts:
        for key in contacts.list_contact_buyers(str(row["id"])):
            if key not in keys:
                keys.append(key)
    return keys


def _require_merchandiser(actor: str) -> list[dict[str, Any]]:
    found = _contacts_for_actor(actor)
    if not found:
        raise HTTPException(
            status_code=404,
            detail="Not a merchandiser contact.",
        )
    return found


@router.get("/merchandiser/context")
def merchandiser_context(
    actor: str = Depends(require_write_access),
) -> dict:
    found = _contacts_for_actor(actor)
    contacts_payload = [
        {
            "name": row.get("contact_name") or "",
            "email": row.get("email") or "",
            "department": row.get("department") or "",
            "buyers": contacts.list_contact_buyers(str(row["id"])),
        }
        for row in found
    ]
    buyers: list[str] = []
    for row in found:
        for key in contacts.list_contact_buyers(str(row["id"])):
            if key not in buyers:
                buyers.append(key)
    return {
        "merchandiser": bool(found),
        "contacts": contacts_payload,
        "buyers": buyers,
    }


@router.get("/merchandiser/orders")
def merchandiser_orders(
    buyer_key: str = Query(...),
    actor: str = Depends(require_write_access),
) -> dict:
    found = _require_merchandiser(actor)
    buyer_keys = _handled_buyer_keys(found)
    if buyer_key not in buyer_keys:
        raise HTTPException(
            status_code=404,
            detail="Buyer not handled by this merchandiser.",
        )
    return {"orders": order_service.buyer_order_list(buyer_key)}


@router.post("/merchandiser/send-access")
def send_access(
    payload: MerchandiserSendAccessIn,
    actor: str = Depends(require_write_access),
) -> dict:
    found = _require_merchandiser(actor)
    buyer_keys = _handled_buyer_keys(found)
    if payload.buyer_key not in buyer_keys:
        raise HTTPException(
            status_code=404,
            detail="Buyer not handled by this merchandiser.",
        )
    # Client contacts for this buyer: contacts with person_type=client
    # whose buyer mapping includes the buyer_key.
    client_rows = supabase.select(
        "buyer_contacts",
        params={"person_type": "eq.client"},
        limit=500,
    )
    emails: list[str] = []
    for row in client_rows:
        if payload.buyer_key in contacts.list_contact_buyers(str(row["id"])):
            email = str(row.get("email") or "")
            if email and email not in emails:
                emails.append(email)
    if not emails:
        return {"sent": 0, "failed": 0, "skipped": 0, "results": [], "buyer_key": payload.buyer_key}
    base = settings.PORTAL_BASE_URL or "http://localhost:5173"
    url = f"{base}/portal"
    subject = "ATLAS portal access"
    body = (
        "Hello,\n\n"
        "A merchandiser has sent you access to the ATLAS order status portal.\n\n"
        f"Open this page:\n  {url}\n\n"
        "Enter your PO number and this email to see your orders.\n\n"
        "— ATLAS PPC control\n"
    )
    results = [mailer.send_email(email, subject, body) for email in emails]
    counts = {"sent": 0, "failed": 0, "skipped": 0}
    for result in results:
        counts[result["status"]] = counts.get(result["status"], 0) + 1
    return {
        "sent": counts["sent"],
        "failed": counts["failed"],
        "skipped": counts["skipped"],
        "results": results,
        "buyer_key": payload.buyer_key,
    }
