from fastapi import APIRouter

from ..services import analytics

router = APIRouter(prefix="/meta", tags=["meta"])


@router.get("/filters")
def filters() -> dict:
    return analytics.filters()
