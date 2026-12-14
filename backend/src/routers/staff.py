"""Staff roles: who is internal, and which role each person holds.

Only the admin role can read or change this list. A person with no internal
row, or with an unknown role, reads as viewer (view only) in the app.
"""

import httpx
from fastapi import APIRouter, Depends, HTTPException

from .. import settings
from ..auth import require_write_access
from ..schemas import StaffIn, StaffPatchIn
from ..services import contacts

router = APIRouter(prefix="/staff", tags=["staff"])

LOCAL_ACTORS = ("local", "api-key")

# A Worker allows about 50 outbound calls per run, and one new person costs
# two of them. Sync stops at this count; press the button again for the rest.
SYNC_LIMIT = 20


def require_admin(actor: str = Depends(require_write_access)) -> str:
    """Allow the admin role, and the local or API-key session."""
    if actor in LOCAL_ACTORS:
        return actor
    if contacts.role_for_email(actor) != "admin":
        raise HTTPException(
            status_code=403,
            detail="Only an admin can change staff roles.",
        )
    return actor


def _sign_in_users() -> list[dict]:
    """Accounts from Supabase Authentication (the sign-in users)."""
    if not settings.supabase_configured():
        raise HTTPException(status_code=503, detail="Supabase is not configured.")
    try:
        response = httpx.get(
            f"{settings.SUPABASE_URL}/auth/v1/admin/users",
            headers={
                "apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
                "Authorization": f"Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}",
            },
            params={"per_page": 200},
            timeout=10.0,
        )
    except httpx.HTTPError as error:
        raise HTTPException(
            status_code=503,
            detail="Could not reach Supabase Authentication.",
        ) from error
    if response.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail="Could not read the sign-in users. Check the service key.",
        )
    data = response.json()
    return data.get("users", []) if isinstance(data, dict) else []


def _display_name(user: dict, email: str) -> str:
    metadata = user.get("user_metadata") or {}
    name = str(metadata.get("full_name") or metadata.get("name") or "").strip()
    if name:
        return name
    local = email.split("@")[0]
    parts = [part for part in local.replace(".", " ").replace("_", " ").split() if part]
    return " ".join(part.capitalize() for part in parts) or local


@router.get("")
def list_staff(_actor: str = Depends(require_admin)) -> dict:
    return {"roles": list(contacts.STAFF_ROLES), "people": contacts.list_staff()}


@router.post("/sync")
def sync_staff(_actor: str = Depends(require_admin)) -> dict:
    """Add a viewer row for each sign-in user that has no row yet."""
    users = _sign_in_users()
    known = {person["email"] for person in contacts.list_staff()}
    added: list[str] = []
    skipped = 0
    failed: list[dict] = []
    for user in users:
        email = str(user.get("email") or "").strip().lower()
        if not email:
            continue
        if len(added) >= SYNC_LIMIT:
            skipped += 1
            continue
        if email in known or contacts.profile_for_email(email):
            skipped += 1
            continue
        try:
            contacts.add_staff(
                email,
                contact_name=_display_name(user, email),
                role=contacts.DEFAULT_STAFF_ROLE,
            )
            added.append(email)
            known.add(email)
        except Exception as error:  # noqa: BLE001 - report, do not stop the loop
            failed.append({"email": email, "reason": str(error)[:200]})
    return {
        "added": added,
        "skipped": skipped,
        "failed": failed,
        "limit": SYNC_LIMIT,
    }


@router.patch("/{contact_id}")
def update_staff(
    contact_id: str,
    payload: StaffPatchIn,
    _actor: str = Depends(require_admin),
) -> dict:
    try:
        return contacts.update_staff(
            contact_id,
            role=payload.role,
            contact_name=payload.contact_name,
            department=payload.department,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("")
def add_staff(payload: StaffIn, _actor: str = Depends(require_admin)) -> dict:
    try:
        return contacts.add_staff(
            payload.email,
            contact_name=payload.contact_name,
            department=payload.department,
            role=payload.role,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
