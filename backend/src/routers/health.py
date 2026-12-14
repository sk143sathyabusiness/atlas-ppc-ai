from datetime import datetime, timezone

from fastapi import APIRouter

from .. import settings, supabase
from ..services.mailer import gmail_configured, smtp_configured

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


@router.get("/health/mail")
def mail_health() -> dict:
    configured = smtp_configured()
    return {
        "smtp_configured": configured,
        "mail_configured": configured,
        "sender_email": settings.SMTP_FROM,
        "has_mail_api_url": bool(settings.MAIL_API_URL),
        "has_smtp_host": bool(settings.SMTP_HOST),
        "has_gmail": gmail_configured(),
        "via": (
            "gmail_api"
            if gmail_configured()
            else "http_api"
            if settings.MAIL_API_URL and settings.MAIL_API_KEY
            else "smtp"
            if settings.SMTP_HOST and settings.SMTP_PASSWORD
            else "none"
        ),
    }
