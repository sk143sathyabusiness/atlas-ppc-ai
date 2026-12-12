"""Client PO portal session (no login) + portal session-token auth.

The client entry proves possession of a PO number plus the registered
email; on success a stateless HMAC token (payload: email, buyer_key,
buyer, exp=+7d) is returned. Every session request re-checks that the
order belongs to the token's buyer.
"""

import base64
import hashlib
import hmac
import json
import time
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status

from .. import settings
from ..schemas import PortalAccessIn, QueryCreate
from ..services import abuse, contacts, orders as order_service
from ..services import queries as query_service

router = APIRouter(tags=["portal"])

PORTAL_SESSION_DAYS = 7


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64url(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def _session_secret() -> str:
    secret = settings.PORTAL_SESSION_SECRET
    if not secret:
        raise HTTPException(
            status_code=503,
            detail="Portal session secret is not configured.",
        )
    return secret


def create_portal_token(payload: dict[str, Any]) -> str:
    body = dict(payload)
    body["exp"] = time.time() + PORTAL_SESSION_DAYS * 24 * 60 * 60
    signing_input = _b64url(json.dumps(body, separators=(",", ":")).encode("utf-8"))
    signature = hmac.new(
        _session_secret().encode("utf-8"),
        signing_input.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    return f"{signing_input}.{_b64url(signature)}"


def verify_portal_token(token: str) -> dict[str, Any]:
    try:
        signing_input, signature = token.split(".", 1)
        expected = hmac.new(
            _session_secret().encode("utf-8"),
            signing_input.encode("utf-8"),
            hashlib.sha256,
        ).digest()
        if not hmac.compare_digest(_unb64url(signature), expected):
            raise ValueError("bad signature")
        body = json.loads(_unb64url(signing_input))
        exp = body.get("exp")
        if exp is None or exp < time.time():
            raise ValueError("expired")
        return body
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid portal session token.")


def require_portal_token(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing portal session token.")
    token = authorization.partition(" ")[2].strip()
    return verify_portal_token(token)


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _access_denied(request: Request, email: str) -> HTTPException:
    ip = _client_ip(request)
    if not abuse.record_failure(ip, (email or "").strip().lower()):
        raise HTTPException(
            status_code=429,
            detail="Too many failed attempts. Try again later.",
        )
    raise HTTPException(
        status_code=401,
        detail="We could not match that PO and email.",
    )


# --- client PO access (no login) ------------------------------------------------


@router.post("/portal/access")
def portal_access(payload: PortalAccessIn, request: Request) -> dict:
    order = order_service.find_order(payload.order_no)
    if order is None:
        raise _access_denied(request, payload.email)
    buyer_key = order_service.buyer_key_for(str(order.get("buyer") or ""))
    contact = contacts.find_contact_by_email(payload.email, person_type="client")
    if contact is None or buyer_key not in (contact.get("buyers") or []):
        raise _access_denied(request, payload.email)
    email = payload.email.strip().lower()
    token = create_portal_token(
        {
            "email": email,
            "buyer_key": buyer_key,
            "buyer": str(order.get("buyer") or ""),
        }
    )
    return {"token": token, "email": email, "buyer_key": buyer_key}


# --- session (Bearer portal token) ----------------------------------------------

@router.get("/portal/session")
def portal_session(
    token: dict[str, Any] = Depends(require_portal_token),
) -> dict:
    return {"orders": order_service.buyer_order_list(str(token.get("buyer_key") or ""))}


@router.get("/portal/session/order")
def portal_session_order(
    order_key: str = Query(...),
    token: dict[str, Any] = Depends(require_portal_token),
) -> dict:
    payload = order_service.order_payload(
        order_key,
        buyer_key=str(token.get("buyer_key") or ""),
    )
    if payload is None:
        raise HTTPException(
            status_code=404,
            detail="Order not found for this buyer.",
        )
    return payload


@router.post("/portal/session/order/queries")
def portal_session_raise_query(
    payload: QueryCreate,
    order_key: str = Query(...),
    token: dict[str, Any] = Depends(require_portal_token),
) -> dict:
    verified = order_service.order_payload(
        order_key,
        buyer_key=str(token.get("buyer_key") or ""),
    )
    if verified is None:
        raise HTTPException(
            status_code=404,
            detail="Order not found for this buyer.",
        )
    detail = verified["order"]
    merged = payload.model_copy(
        update={
            "order_no": payload.order_no or detail.get("order_no") or "",
            "buyer": payload.buyer or detail.get("buyer") or "",
        }
    )
    try:
        return query_service.create_query(
            merged,
            detail.get("buyer") or "buyer",
            via="portal",
        )
    except LookupError as error:
        raise HTTPException(status_code=429, detail=str(error)) from error


# --- merchandiser preview (read-only, buyer-checked) --------------------------


@router.get("/portal/preview")
def portal_preview(
    order_key: str = Query(...),
    buyer_key: str = Query(...),
) -> dict:
    payload = order_service.order_payload(
        order_key,
        buyer_key=buyer_key,
    )
    if payload is None:
        raise HTTPException(
            status_code=404,
            detail="Order not found for this buyer.",
        )
    return payload
