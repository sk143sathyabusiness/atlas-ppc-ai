from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..auth import require_write_access
from ..services import fact_cache

router = APIRouter(prefix="/cache", tags=["cache"])


class WarmIn(BaseModel):
    table: str
    offset: int = 0
    pages: int = fact_cache.MAX_WARM_PAGES


class FinalizeIn(BaseModel):
    master_pages: int
    process_pages: int


@router.get("/status")
def status() -> dict:
    return fact_cache.status()


@router.post("/warm")
def warm(payload: WarmIn, _actor: str = Depends(require_write_access)) -> dict:
    if payload.offset < 0:
        raise HTTPException(status_code=400, detail="offset must be non-negative")
    try:
        return fact_cache.warm(payload.table, payload.offset, payload.pages)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@router.post("/finalize")
def finalize(payload: FinalizeIn, _actor: str = Depends(require_write_access)) -> dict:
    try:
        return fact_cache.finalize(payload.master_pages, payload.process_pages)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
