import base64
import binascii
import gzip
import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..auth import require_write_access
from ..services import fact_cache, response_cache

router = APIRouter(prefix="/cache", tags=["cache"])


class WarmIn(BaseModel):
    table: str
    offset: int = 0
    pages: int = fact_cache.MAX_WARM_PAGES


class FinalizeIn(BaseModel):
    master_pages: int
    process_pages: int
    master_payload_pages: int = 0
    process_payload_pages: int = 0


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


class ResponseIn(BaseModel):
    name: str
    value: object


@router.post("/finalize")
def finalize(payload: FinalizeIn, _actor: str = Depends(require_write_access)) -> dict:
    try:
        return fact_cache.finalize(
            payload.master_pages,
            payload.process_pages,
            payload.master_payload_pages,
            payload.process_payload_pages,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@router.post("/response")
def store_response(payload: ResponseIn, _actor: str = Depends(require_write_access)) -> dict:
    """Store a precomputed response payload (see scripts/warm_redis.py).

    Module dashboards aggregate 65k fact rows, which exceeds the Worker CPU
    limit on a cold compute; precomputing them off-Worker and storing the
    small payloads here lets the Worker serve them from Redis directly.
    Large values are refused: response_cache keeps those in-process only.
    """
    name = payload.name.strip()
    if not name or len(name) > 200:
        raise HTTPException(status_code=400, detail="name must be 1..200 chars")
    if isinstance(payload.value, (list, dict)) and len(payload.value) > 5000:
        raise HTTPException(
            status_code=413, detail="value too large to store as a single response payload"
        )
    response_cache.set(name, payload.value)
    return {"stored": name}


class PartsIn(BaseModel):
    name: str
    parts: list[str]


@router.post("/response-parts")
def store_response_parts(payload: PartsIn, _actor: str = Depends(require_write_access)) -> dict:
    """Store a large precomputed payload shipped as base64 parts of one gzip
    stream (scripts/warm_redis.py sends the TNA workspace this way: its
    62k-row value gzips to ~450 KB, above the single-value Redis limit)."""
    name = payload.name.strip()
    if not name or len(name) > 200:
        raise HTTPException(status_code=400, detail="name must be 1..200 chars")
    if not payload.parts or len(payload.parts) > 64:
        raise HTTPException(status_code=400, detail="parts must contain 1..64 entries")
    try:
        gz = b"".join(base64.b64decode(part, validate=True) for part in payload.parts)
        parsed = json.loads(gzip.decompress(gz))
    except (binascii.Error, ValueError, OSError) as error:
        raise HTTPException(
            status_code=400, detail="parts must join into one gzip stream of JSON"
        ) from error
    if not isinstance(parsed, dict) or "value" not in parsed:
        raise HTTPException(status_code=400, detail="payload JSON must contain a value field")
    try:
        response_cache.store_parts(name, gz)
    except Exception as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    return {"stored": name, "parts": len(payload.parts)}
