"""Signed-in staff profile: display name and role from the people table.

The frontend asks for this once after sign-in. The role on the row decides the
menu and write access, so a signed-in user cannot switch it in the browser.
A user with no row (or no role yet) reads as "viewer" — view only.
"""

from fastapi import APIRouter, Depends

from ..auth import require_write_access
from ..services import contacts

router = APIRouter(prefix="/profile", tags=["profile"])

DEFAULT_ROLE = contacts.DEFAULT_STAFF_ROLE
LOCAL_ACTORS = ("local", "api-key")


def _name_from_email(email: str) -> str:
    local = email.split("@")[0] if "@" in email else email
    parts = [part for part in local.replace(".", " ").replace("_", " ").split() if part]
    return " ".join(part.capitalize() for part in parts) or local


def _register_first_sign_in(email: str) -> dict | None:
    """Add a viewer row for a person that has no row yet.

    A user created in Supabase Authentication has no row in buyer_contacts, so
    the table and the Staff & roles page would stay empty. The row is written
    once, on the first profile read, and its role is the safe view-only default.
    A failure here must not block sign-in, so every error returns None.
    """
    try:
        contacts.add_staff(
            email,
            contact_name=_name_from_email(email),
            role=DEFAULT_ROLE,
        )
    except Exception:  # noqa: BLE001 - old database or a write race
        return None
    return {
        "email": email.strip().lower(),
        "full_name": _name_from_email(email),
        "department": "",
        "role": DEFAULT_ROLE,
        "found": True,
        "source": "registered",
    }


@router.get("")
def read_profile(actor: str = Depends(require_write_access)) -> dict:
    """Return the caller's name, role and department."""
    if actor in LOCAL_ACTORS:
        return {
            "email": "",
            "full_name": "Local session",
            "role": "admin",
            "department": "",
            "found": False,
            "source": "local",
        }

    profile = contacts.profile_for_email(actor)
    if not profile:
        # First sign-in: write the viewer row so the admin can see this person
        # in the table and give a role.
        registered = _register_first_sign_in(actor)
        if registered:
            return registered
        return {
            "email": actor,
            "full_name": _name_from_email(actor),
            "role": DEFAULT_ROLE,  # viewer: a new sign-in starts read only
            "department": "",
            "found": False,
            "source": "default",
        }

    return {
        **profile,
        "full_name": profile["full_name"] or _name_from_email(profile["email"]),
        "role": profile["role"] or DEFAULT_ROLE,
        "found": True,
        "source": "contacts",
    }
