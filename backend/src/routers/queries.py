"""Internal query inbox + public buyer portal endpoints."""

from fastapi import APIRouter, Depends, HTTPException

from ..auth import require_write_access
from ..schemas import QueryCreate, QueryTransition
from ..services import analytics, contacts, queries as query_service

router = APIRouter(tags=["queries"])


# --- internal (staff) ----------------------------------------------------------


@router.get("/queries")
def list_queries(
    status: str | None = None,
    buyer: str | None = None,
    _actor: str = Depends(require_write_access),
) -> list[dict]:
    try:
        return query_service.list_queries(status=status, buyer=buyer)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/queries")
def create_query(
    payload: QueryCreate,
    actor: str = Depends(require_write_access),
) -> dict:
    try:
        return query_service.create_query(payload, actor, via="internal")
    except LookupError as error:
        raise HTTPException(status_code=429, detail=str(error)) from error


@router.get("/queries/{query_id}/events")
def query_events(
    query_id: str,
    _actor: str = Depends(require_write_access),
) -> list[dict]:
    try:
        return query_service.list_events(query_id)
    except Exception as error:  # noqa: BLE001
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/queries/{query_id}/transition")
def transition(
    query_id: str,
    payload: QueryTransition,
    actor: str = Depends(require_write_access),
) -> dict:
    if payload.query_id != query_id:
        payload = payload.model_copy(update={"query_id": query_id})
    try:
        return query_service.transition(payload, actor)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


# --- public buyer portal (token-gated, no login) -------------------------------


def _resolve(token: str) -> dict:
    link = contacts.resolve_token(token)
    if link is None:
        raise HTTPException(status_code=404, detail="This link is invalid, revoked or expired.")
    return link


@router.get("/portal/{token}")
def portal_home(token: str) -> dict:
    link = _resolve(token)
    detail = analytics.order_detail(link["order_key"])
    if detail is None:
        raise HTTPException(status_code=404, detail="Order not found for this link.")
    order_queries = [
        row
        for row in query_service.list_queries()
        if row.get("order_key") == link["order_key"]
    ]
    return {
        "order": detail,
        "queries": order_queries,
        "buyer": link.get("buyer") or detail.get("buyer") or "",
        "expires_at": link.get("expires_at"),
    }


@router.post("/portal/{token}/queries")
def portal_raise_query(token: str, payload: QueryCreate) -> dict:
    link = _resolve(token)
    detail = analytics.order_detail(link["order_key"]) or {}
    merged = payload.model_copy(
        update={
            "order_no": payload.order_no or link.get("order_no") or detail.get("order_no", ""),
            "buyer": payload.buyer or link.get("buyer") or detail.get("buyer", ""),
        }
    )
    try:
        return query_service.create_query(merged, link.get("buyer") or "buyer", via="portal")
    except LookupError as error:
        raise HTTPException(status_code=429, detail=str(error)) from error
