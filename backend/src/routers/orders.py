from fastapi import APIRouter, HTTPException, Query

from ..services import analytics

router = APIRouter(prefix="/orders", tags=["orders"])


@router.get("")
def list_orders(
    buyer: str | None = None,
    process: str | None = None,
    q: str | None = None,
    date_from: str | None = Query(default=None, alias="from"),
    date_to: str | None = Query(default=None, alias="to"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
) -> dict:
    return analytics.list_orders(
        buyer=buyer,
        process=process,
        q=q,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
    )


@router.get("/{order_key}")
def order_detail(order_key: str) -> dict:
    detail = analytics.order_detail(order_key)
    if detail is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    return detail
