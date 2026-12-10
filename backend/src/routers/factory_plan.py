from fastapi import APIRouter, Query

from ..services.factory_plan import get_factory_plan

router = APIRouter(prefix="/factory-plan", tags=["factory-plan"])


@router.get("")
def factory_plan(
    unit: str | None = Query(default=None),
    buyer: str | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=250, ge=1, le=2000),
) -> dict:
    return get_factory_plan(unit=unit, buyer=buyer, search=search, limit=limit)
