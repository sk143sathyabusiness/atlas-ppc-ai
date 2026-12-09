from fastapi import APIRouter, Query

from ..services import analytics

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/dashboard")
def dashboard() -> dict:
    """Overview, stages, trend, buyers and watchlist in one response."""
    return analytics.dashboard()


@router.get("/overview")
def overview() -> dict:
    return analytics.overview()


@router.get("/stages")
def stages() -> dict:
    return analytics.stage_summary()


@router.get("/stage-rows")
def stage_rows(
    source: str,
    limit: int = Query(default=200, ge=1, le=500),
) -> list[dict]:
    return analytics.stage_rows(source, limit)


@router.get("/delivery-trend")
def delivery_trend(weeks: int = Query(default=8, ge=1, le=26)) -> list[dict]:
    return analytics.delivery_trend(weeks)


@router.get("/buyers")
def buyers(limit: int = Query(default=10, ge=1, le=50)) -> list[dict]:
    return analytics.buyer_mix(limit)


@router.get("/cut-to-pack")
def cut_to_pack() -> dict:
    return analytics.stage_summary()["cut_to_pack"]
