from datetime import datetime, timezone

from fastapi import APIRouter

from .. import settings, supabase

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    database = "not_configured"
    if settings.supabase_configured():
        try:
            supabase.select("upload_batches", columns="id", limit=1)
            database = "connected"
        except Exception as error:
            database = f"error: {error}"
    return {
        "status": "ok",
        "service": "atlas-ppc-ai-api",
        "database": database,
        "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
