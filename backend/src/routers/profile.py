"""Signed-in staff profile: display name and role from the people table.

The frontend asks for this once after sign-in. The role on the row decides the
menu and write access, so a signed-in user cannot switch it in the browser.
A user with no row (or no role yet) reads as "buyer" — view only.
"""

from fastapi import APIRouter, Depends

from ..auth import require_write_access
from ..services import contacts

router = APIRouter(prefix="/profile", tags=["profile"])

DEFAULT_ROLE = "buyer"
LOCAL_ACTORS = ("local", "api-key")


def _name_from_email(email: str) -> str:
    local = email.split("@")[0] if "@" in email else email
    parts = [part for part in local.replace(".", " ").replace("_", " ").split() if part]
    return " ".join(part.capitalize() for part in parts) or local


@router.get("")
def read_profile(actor: str = Depends(require_write_access)) -> dict:
    """Return the caller's name, role and department."""
    if actor in LOCAL_ACTORS:
        return {
            "email": "",
            "full_name": "Local session",
            "role": "coordinator",
            "department": "",
            "found": False,
            "source": "local",
        }

    profile = contacts.profile_for_email(actor)
    if not profile:
        return {
            "email": actor,
            "full_name": _name_from_email(actor),
            "role": DEFAULT_ROLE,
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
