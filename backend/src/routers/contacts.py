"""Buyer contacts and portal share links."""

from fastapi import APIRouter, Depends, HTTPException

from ..auth import require_write_access
from ..schemas import ContactIn, ShareLinkIn, ShareSendIn
from ..services import contacts

router = APIRouter(prefix="/contacts", tags=["contacts"])


@router.get("")
def list_contacts(
    buyer: str | None = None,
    _actor: str = Depends(require_write_access),
) -> list[dict]:
    return contacts.list_contacts(buyer)


@router.post("")
def create_contact(
    payload: ContactIn,
    actor: str = Depends(require_write_access),
) -> dict:
    if actor not in ("local", "api-key"):
        payload = payload.model_copy(update={"created_by": actor})
    return contacts.create_contact(payload.model_dump())


@router.delete("/{contact_id}")
def delete_contact(
    contact_id: str,
    _actor: str = Depends(require_write_access),
) -> dict:
    try:
        contacts.delete_contact(contact_id)
    except Exception as error:  # noqa: BLE001 - surface as404/400
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {"deleted": contact_id}


@router.get("/share-links")
def list_share_links(
    order_key: str | None = None,
    _actor: str = Depends(require_write_access),
) -> list[dict]:
    return contacts.list_share_links(order_key)


@router.post("/share-links")
def generate_share_link(
    payload: ShareLinkIn,
    actor: str = Depends(require_write_access),
) -> dict:
    return contacts.generate_share_link(
        payload.order_key,
        payload.order_no,
        payload.buyer,
        actor,
    )


@router.post("/share-links/{token}/revoke")
def revoke_share_link(
    token: str,
    _actor: str = Depends(require_write_access),
) -> dict:
    try:
        return contacts.revoke_share_link(token)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/share-links/{token}/send")
def send_share_link(
    token: str,
    payload: ShareSendIn,
    _actor: str = Depends(require_write_access),
) -> dict:
    try:
        return contacts.send_share_link(token, payload.emails)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
