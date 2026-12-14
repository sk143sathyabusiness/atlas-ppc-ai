"""Buyer contacts and revocable share links for the client portal."""

import csv
import io
from datetime import datetime, timedelta, timezone
from typing import Any

from .. import settings, supabase
from .mailer import send_email
from .normalise import normalize_order_number, normalize_text


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


def share_url(token: str) -> str:
    base = settings.PORTAL_BASE_URL or "http://localhost:5173"
    return f"{base}/portal/{token}"


# --- contacts -----------------------------------------------------------------

PERSON_TYPES = ("internal", "client", "merchandiser")

# Staff roles, in the order of access. The admin sees every section and is
# the only role that can change the role of another person. viewer is the
# default for a person who signs in but has no role set yet.
STAFF_ROLES = (
    "admin",
    "ppc_general_manager",
    "ppc_senior_manager",
    "management",
    "ppc_manager",
    "ppc_executive",
    "merchandiser",
    "buyer",
    "client",
    "viewer",
)

# Read-only role for a new user and for a row with an empty role.
DEFAULT_STAFF_ROLE = "viewer"


def role_for_email(email: str) -> str:
    """Role of a signed-in email; an unlisted person reads as viewer."""
    profile = profile_for_email(email)
    return (profile or {}).get("role") or DEFAULT_STAFF_ROLE


def profile_for_email(email: str) -> dict[str, Any] | None:
    """Internal staff row for a signed-in email, or None when not listed.

    Only person_type = 'internal' rows can carry a role; a missing role is
    returned as '' so the caller decides the safe default.
    """
    address = (email or "").strip().lower()
    if not address or "@" not in address:
        return None
    try:
        rows = supabase.select(
            "buyer_contacts",
            params={"person_type": "eq.internal", "email": f"ilike.{address}"},
            limit=1,
        )
    except Exception:
        # A database created before person_type existed has no such column.
        # Read by email alone so the header still shows a name and a safe role
        # until backend/sql/staff_roles.sql has run.
        try:
            rows = supabase.select(
                "buyer_contacts",
                params={"email": f"ilike.{address}"},
                limit=1,
            )
        except Exception:
            return None
    if not rows:
        return None
    row = rows[0]
    role = str(row.get("role") or "").strip().lower()
    return {
        "email": str(row.get("email") or address),
        "full_name": str(row.get("contact_name") or "").strip(),
        "department": str(row.get("department") or "").strip(),
        "role": role if role in STAFF_ROLES else "",
    }


def list_staff() -> list[dict[str, Any]]:
    """Internal people with their role, for the admin page."""
    rows = supabase.select(
        "buyer_contacts",
        params={"person_type": "eq.internal"},
        order="email",
        limit=1000,
    )
    return [
        {
            "id": str(row.get("id") or ""),
            "contact_name": str(row.get("contact_name") or "").strip(),
            "email": str(row.get("email") or "").strip().lower(),
            "department": str(row.get("department") or "").strip(),
            "role": str(row.get("role") or "").strip().lower(),
        }
        for row in rows
    ]


def update_staff(
    contact_id: str,
    role: str | None = None,
    contact_name: str | None = None,
    department: str | None = None,
) -> dict[str, Any]:
    """Change the role, name or department of one internal person."""
    values: dict[str, Any] = {}
    if role is not None:
        if role not in STAFF_ROLES:
            raise ValueError(f"Unknown role '{role}'.")
        values["role"] = role
    if contact_name is not None:
        values["contact_name"] = contact_name.strip()
    if department is not None:
        values["department"] = department.strip()
    if not values:
        raise ValueError("Nothing to change.")
    # person_type is set again so a client row can be promoted to internal.
    values["person_type"] = "internal"
    updated = supabase.update(
        "buyer_contacts",
        values,
        params={"id": f"eq.{contact_id}"},
        returning=True,
    )
    if not updated:
        raise LookupError("Staff member not found.")
    return updated[0]


def add_staff(
    email: str,
    contact_name: str = "",
    department: str = "",
    role: str = DEFAULT_STAFF_ROLE,
) -> dict[str, Any]:
    """Add an internal person, or update the row that already has the email."""
    address = email.strip().lower()
    if not _valid_email(address):
        raise ValueError("Enter a valid email address.")
    if role not in STAFF_ROLES:
        raise ValueError(f"Unknown role '{role}'.")
    existing = find_contact_by_email(address)
    if existing is not None:
        return update_staff(
            str(existing["id"]),
            role=role,
            contact_name=contact_name or None,
            department=department or None,
        )
    created = supabase.insert(
        "buyer_contacts",
        {
            "buyer": "",
            "contact_name": contact_name.strip(),
            "email": address,
            "created_by": "admin",
            "person_type": "internal",
            "department": department.strip(),
            "role": role,
        },
        returning=True,
    )
    if not created:
        raise RuntimeError("The staff row was not saved.")
    return created[0]


def buyer_key_for(buyer: str) -> str:
    """buyer_key = upper(normalize_text(buyer)); shared with the DDL."""
    return normalize_text(buyer).upper()


def _valid_email(value: str) -> bool:
    return bool(value) and "@" in value and len(value) <= 320 and not any(
        character.isspace() for character in value
    )


def find_contact_by_email(email: str, person_type: str | None = None) -> dict[str, Any] | None:
    rows = supabase.select(
        "buyer_contacts",
        params={"email": f"eq.{email.strip().lower()}"},
        limit=1,
    )
    if not rows:
        return None
    row = rows[0]
    if person_type and row.get("person_type") != person_type:
        return None
    return row


def list_contact_buyers(contact_id: str) -> list[str]:
    rows = supabase.select(
        "contact_buyers",
        params={"contact_id": f"eq.{contact_id}"},
        limit=100,
    )
    return [str(row["buyer_key"]) for row in rows]


def set_contact_buyers(contact_id: str, buyer_keys: list[str]) -> None:
    supabase.delete(
        "contact_buyers",
        params={"contact_id": f"eq.{contact_id}"},
    )
    keys = sorted({key for key in buyer_keys if key})
    if keys:
        supabase.insert(
            "contact_buyers",
            [{"contact_id": contact_id, "buyer_key": key} for key in keys],
        )


def _contact_has_buyer(contact: dict[str, Any], buyer: str) -> bool:
    target = normalize_text(buyer)
    for key in contact.get("buyers") or []:
        if str(key).lower() == target:
            return True
    return normalize_text(contact.get("buyer") or "") == target


def list_contacts(
    person_type: str | None = None,
    buyer: str | None = None,
) -> list[dict[str, Any]]:
    params: dict[str, str] = {}
    if person_type:
        params["person_type"] = f"eq.{person_type}"
    rows = supabase.select(
        "buyer_contacts",
        params=params,
        order="buyer,created_at",
        limit=500,
    )
    result: list[dict[str, Any]] = []
    for row in rows:
        contact = dict(row)
        contact["buyers"] = list_contact_buyers(str(contact["id"]))
        if buyer is not None and not _contact_has_buyer(contact, buyer):
            continue
        result.append(contact)
    return result


def buyer_keys_for_payload(payload: dict[str, Any]) -> list[str]:
    person_type = payload.get("person_type", "client")
    buyer = (payload.get("buyer") or "").strip()
    if person_type not in ("client", "merchandiser") or not buyer:
        return []
    return buyer_keys_for_buys(buyer)


def buyer_keys_for_buys(buyer: str) -> list[str]:
    return [buyer_key_for(part) for part in buyer.split(";") if part.strip()]


def create_contact(payload: dict[str, Any]) -> dict[str, Any]:
    person_type = payload.get("person_type", "client")
    buyer = (payload.get("buyer") or "").strip()
    record = {
        "buyer": buyer,
        "contact_name": payload.get("contact_name", "").strip(),
        "email": payload["email"].strip().lower(),
        "created_by": payload.get("created_by", ""),
        "person_type": person_type,
        "department": payload.get("department", ""),
    }
    created = supabase.insert("buyer_contacts", record, returning=True)
    row = created[0] if created else record
    if row.get("id"):
        set_contact_buyers(str(row["id"]), buyer_keys_for_payload(payload))
    return row


def delete_contact(contact_id: str) -> None:
    supabase.delete("buyer_contacts", params={"id": f"eq.{contact_id}"})


# --- CSV import ----------------------------------------------------------------

CONTACT_HEADER_ALIASES = {
    "name": ("name", "contact_name", "person"),
    "email": ("email",),
    "buyer": ("buyer",),
    "department": ("department",),
}


def _fact_buyer_keys() -> set[str]:
    """Normalized buyer keys that exist in fact_master (for import warnings)."""
    rows = supabase.select("fact_master", params={"select": "buyer"}, limit=500)
    return {buyer_key_for(str(row["buyer"])) for row in rows if row.get("buyer")}


def import_contacts_csv(contact_type: str, data: bytes, actor: str = "") -> dict[str, Any]:
    if contact_type not in PERSON_TYPES:
        raise ValueError(f"Unknown contact type '{contact_type}'.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError("The CSV file is not valid UTF-8.") from error
    rows = [row for row in csv.reader(io.StringIO(text))]
    if not rows:
        raise ValueError("The CSV file is empty.")
    alias_index: dict[str, int] = {}
    for index, cell in enumerate(rows[0]):
        key = normalize_text(cell)
        if key in CONTACT_HEADER_ALIASES["name"]:
            alias_index.setdefault("name", index)
        elif key in CONTACT_HEADER_ALIASES["email"]:
            alias_index.setdefault("email", index)
        elif key in CONTACT_HEADER_ALIASES["buyer"]:
            alias_index.setdefault("buyer", index)
        elif key in CONTACT_HEADER_ALIASES["department"]:
            alias_index.setdefault("department", index)

    skipped: list[dict[str, Any]] = []
    parsed: list[dict[str, Any]] = []
    for offset, row in enumerate(rows[1:], start=2):
        if not row or all((cell or "").strip() == "" for cell in row):
            continue

        def cell(canonical: str) -> str:
            index = alias_index.get(canonical)
            if index is None or index >= len(row):
                return ""
            return (row[index] or "").strip()

        name = cell("name")
        email = cell("email")
        buyer_raw = cell("buyer")
        department = cell("department")
        reason = None
        if not name:
            reason = "missing name"
        elif not email:
            reason = "missing email"
        elif not _valid_email(email):
            reason = "invalid email"
        elif contact_type in ("client", "merchandiser") and not buyer_raw:
            reason = "missing buyer"
        if reason:
            skipped.append({"row": offset, "reason": reason})
            continue
        parsed.append(
            {
                "name": name,
                "email": email.strip().lower(),
                "buyer": buyer_raw if contact_type in ("client", "merchandiser") else "",
                "department": department,
                "person_type": contact_type,
            }
        )

    known_buyers = _fact_buyer_keys()
    imported = 0
    updated = 0
    warnings: list[dict[str, Any]] = []
    seen_warning_buyers: set[str] = set()

    for item in parsed:
        existing = find_contact_by_email(item["email"], item["person_type"])
        if existing is None:
            record = {
                "buyer": item["buyer"],
                "contact_name": item["name"],
                "email": item["email"],
                "created_by": actor,
                "person_type": item["person_type"],
                "department": item["department"],
            }
            created = supabase.insert("buyer_contacts", record, returning=True)
            row = created[0] if created else record
            imported += 1
        else:
            updated += 1
            values: dict[str, Any] = {
                "contact_name": item["name"],
                "department": item["department"],
            }
            if item["buyer"]:
                values["buyer"] = item["buyer"]
            supabase.update(
                "buyer_contacts",
                values,
                params={"id": f"eq.{existing['id']}"},
            )
            row = existing
        buyer_keys = buyer_keys_for_payload(
            {
                "buyer": item["buyer"],
                "person_type": item["person_type"],
            }
        )
        if row.get("id"):
            set_contact_buyers(str(row["id"]), buyer_keys)
        for key in buyer_keys:
            if key not in known_buyers and key not in seen_warning_buyers:
                seen_warning_buyers.add(key)
                warnings.append(
                    {
                        "buyer": key,
                        "reason": "No orders found in fact_master for this buyer.",
                    }
                )

    return {
        "imported": imported,
        "updated": updated,
        "skipped": skipped,
        "warnings": warnings,
    }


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
