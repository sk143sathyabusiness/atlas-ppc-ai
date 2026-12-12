"""Buyer contacts and portal share links."""

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile

from .. import settings
from ..auth import require_write_access
from ..schemas import ContactIn, ShareLinkIn, ShareSendIn
from ..services import contacts

router = APIRouter(prefix="/contacts", tags=["contacts"])


@router.get("")
def list_contacts(
    buyer: str | None = None,
    person_type: str | None = None,
    _actor: str = Depends(require_write_access),
) -> list[dict]:
    return contacts.list_contacts(person_type=person_type, buyer=buyer)


@router.post("")
def create_contact(
    payload: ContactIn,
    actor: str = Depends(require_write_access),
) -> dict:
    if payload.person_type in ("client", "merchandiser") and not payload.buyer:
        raise HTTPException(
            status_code=422,
            detail="Buyer is required for client and merchandiser contacts.",
        )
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


@router.post("/import")
async def import_contacts(
    type: str = Query(..., description="internal|client|merchandiser"),
    file: UploadFile = File(...),
    actor: str = Depends(require_write_access),
) -> dict:
    if type not in contacts.PERSON_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown contact type '{type}'. Use internal, client or merchandiser.",
        )
    size = getattr(file, "size", None)
    if size is not None and size > settings.MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="CSV files are capped at 45 MB.")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    if len(data) > settings.MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="CSV files are capped at 45 MB.")
    try:
        return contacts.import_contacts_csv(type, data, actor=actor)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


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
