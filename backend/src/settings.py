"""Environment configuration for the ATLAS PPC AI API.

Reads plain environment variables so the same module works under uvicorn,
Docker and Cloudflare Python Workers (where there is no .env file).
"""

import os
from pathlib import Path


def _load_dotenv() -> None:
    """Best-effort .env loading for local development only.

    `backend/.env` wins; the repository-root `.env` (shared with the legacy
    Streamlit app) is read as a fallback so one key file serves both.
    """
    backend = Path(__file__).resolve().parent.parent
    for env_path in (backend / ".env", backend.parent / ".env"):
        if not env_path.exists():
            continue
        try:
            from dotenv import load_dotenv

            load_dotenv(env_path, override=False)
        except Exception:
            # python-dotenv is optional at runtime (for example in Workers).
            for line in env_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip("'\""))


_load_dotenv()

SUPABASE_URL = (os.getenv("SUPABASE_URL") or "").rstrip("/")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or ""
API_KEY = os.getenv("API_KEY") or ""
CACHE_TTL_SECONDS = int(os.getenv("CACHE_TTL_SECONDS") or "60")
MAX_PAGE_SIZE = int(os.getenv("MAX_PAGE_SIZE") or "200")
UPLOAD_BATCH_ROWS = int(os.getenv("UPLOAD_BATCH_ROWS") or "500")
# Free-tier guards (Render 512 MB RAM; Supabase Storage 50 MB/file cap):
# reject oversized workbooks before parsing, and prune old job logs so the
# 500 MB database never grows without bound.
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES") or str(45 * 1024 * 1024))
UPLOAD_LOG_RETENTION_DAYS = int(os.getenv("UPLOAD_LOG_RETENTION_DAYS") or "7")
STALE_UPLOAD_HOURS = int(os.getenv("STALE_UPLOAD_HOURS") or "2")

REDIS_HOST = os.getenv("REDIS_HOST") or ""
REDIS_PORT = int(os.getenv("REDIS_PORT") or "6379")
REDIS_USER = os.getenv("REDIS_USER") or ""
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD") or ""
REDIS_TIMEOUT_SECONDS = float(os.getenv("REDIS_TIMEOUT_SECONDS") or "5")
REDIS_PAGE_TTL_SECONDS = int(os.getenv("REDIS_PAGE_TTL_SECONDS") or "86400")
REDIS_READY_TTL_SECONDS = int(os.getenv("REDIS_READY_TTL_SECONDS") or "3600")

# In-app assistant. Same OpenRouter account the Streamlit app already uses;
# leave the key empty to hide the chat from the console.
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY") or ""
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL") or "nvidia/nemotron-3.5-lightning:free"
OPENROUTER_URL = (os.getenv("OPENROUTER_URL") or "https://openrouter.ai/api/v1").rstrip("/")
ASSISTANT_MAX_TOKENS = int(os.getenv("ASSISTANT_MAX_TOKENS") or "700")

def _flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() not in ("0", "false", "no", "off")


CORS_ORIGINS = [
    origin.strip()
    for origin in (
        os.getenv("CORS_ORIGINS")
        or (
            "https://atlasppcworkflow.dpdns.org,"
            "https://www.atlasppcworkflow.dpdns.org,"
            "http://localhost:5173,http://127.0.0.1:5173,"
            "http://127.0.0.1:5174,http://127.0.0.1:5175"
        )
    ).split(",")
    if origin.strip()
]
for _origin in (
    "https://atlasppcworkflow.dpdns.org",
    "https://www.atlasppcworkflow.dpdns.org",
):
    if _origin not in CORS_ORIGINS:
        CORS_ORIGINS.append(_origin)

# Buyer portal: base URL used when composing share links in emails.
PORTAL_BASE_URL = (os.getenv("PORTAL_BASE_URL") or "").rstrip("/")
SHARE_LINK_DAYS = int(os.getenv("SHARE_LINK_DAYS") or "30")
# Stateless HMAC secret for the client PO portal session token. Falls back
# through the API key to the service-role key so the token can always be
# verified server-side without extra configuration.
PORTAL_SESSION_SECRET = (
    os.getenv("PORTAL_SESSION_SECRET")
    or os.getenv("API_KEY")
    or os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    or ""
)

# Outgoing email (share links, query notifications, support tickets).
# Automatically defaults to Gmail SMTP (supportatlasppc@gmail.com) when an
# app password is provided in SMTP_PASSWORD / GMAIL_APP_PASSWORD / APP_PASSWORD.
SMTP_PASSWORD = (
    os.getenv("SMTP_PASSWORD")
    or os.getenv("GMAIL_APP_PASSWORD")
    or os.getenv("MAIL_APP_PASSWORD")
    or os.getenv("APP_PASSWORD")
    or ""
)
SMTP_USER = os.getenv("SMTP_USER") or (
    "supportatlasppc@gmail.com" if SMTP_PASSWORD else ""
)
SMTP_HOST = os.getenv("SMTP_HOST") or (
    "smtp.gmail.com"
    if (SMTP_PASSWORD or SMTP_USER.lower().endswith("@gmail.com"))
    else ""
)
SMTP_PORT = int(os.getenv("SMTP_PORT") or "587")
SMTP_FROM = os.getenv("SMTP_FROM") or SMTP_USER or "supportatlasppc@gmail.com"
SMTP_STARTTLS = _flag("SMTP_STARTTLS", True)

# Optional HTTP mail API (Resend-compatible: POST {from,to,subject,text}).
# Preferred in Cloudflare Workers where raw SMTP sockets are unavailable.
MAIL_API_URL = (os.getenv("MAIL_API_URL") or "").rstrip("/")
MAIL_API_KEY = os.getenv("MAIL_API_KEY") or ""

# Gmail API over HTTPS. This is the Gmail path that works in a Worker, which
# cannot open an SMTP socket. Get the three values once with
# `python scripts/gmail_token.py`. The sender is SMTP_FROM above.
GMAIL_CLIENT_ID = os.getenv("GMAIL_CLIENT_ID") or ""
GMAIL_CLIENT_SECRET = os.getenv("GMAIL_CLIENT_SECRET") or ""
GMAIL_REFRESH_TOKEN = os.getenv("GMAIL_REFRESH_TOKEN") or ""

# Escalation ladder for queries: "email:Label,email:Label". Level 1 is
# notified when a query is raised; each Escalate moves one level up.
def _officials() -> list[dict[str, str]]:
    raw = os.getenv("QUERY_OFFICIALS") or ""
    levels: list[dict[str, str]] = []
    for index, entry in enumerate(raw.split(","), start=1):
        entry = entry.strip()
        if not entry:
            continue
        email, _, label = entry.partition(":")
        email = email.strip()
        if email:
            levels.append({"email": email, "label": label.strip() or f"Level {index}"})
    return levels


QUERY_OFFICIALS = _officials()


def _department_emails() -> dict[str, str]:
    raw = os.getenv("DEPARTMENT_EMAILS") or ""
    mapping: dict[str, str] = {}
    for entry in raw.split(","):
        entry = entry.strip()
        if not entry or ":" not in entry:
            continue
        dept, _, email = entry.partition(":")
        if dept.strip() and email.strip():
            mapping[dept.strip().upper()] = email.strip()
    return mapping


DEPARTMENT_EMAILS = _department_emails()


# Writes require a signed-in Supabase user once the database is configured.
# Set AUTH_REQUIRED=false for a local backend without the login gate.
AUTH_REQUIRED = _flag("AUTH_REQUIRED", bool(SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY))


def supabase_configured() -> bool:
    return bool(SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY)


def assistant_enabled() -> bool:
    return _flag("ASSISTANT_ENABLED", bool(OPENROUTER_API_KEY))


GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID") or ""
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET") or ""
DROPBOX_CLIENT_ID = os.getenv("DROPBOX_CLIENT_ID") or ""
DROPBOX_CLIENT_SECRET = os.getenv("DROPBOX_CLIENT_SECRET") or ""
ONEDRIVE_CLIENT_ID = os.getenv("ONEDRIVE_CLIENT_ID") or ""
ONEDRIVE_CLIENT_SECRET = os.getenv("ONEDRIVE_CLIENT_SECRET") or ""
MEGA_API_KEY = os.getenv("MEGA_API_KEY") or ""
CLOUD_CALLBACK_URL = (os.getenv("CLOUD_CALLBACK_URL") or "").rstrip("/")
# Signs the OAuth `state` round-trip; falls back to the API key when unset.
CLOUD_STATE_SECRET = os.getenv("CLOUD_STATE_SECRET") or API_KEY

CLOUD_PROVIDERS = {
    "google": {
        "client_id": GOOGLE_CLIENT_ID,
        "client_secret": GOOGLE_CLIENT_SECRET,
        "auth_url": "https://accounts.google.com/o/oauth2/v2/auth",
        "token_url": "https://oauth2.googleapis.com/token",
        "scope": "https://www.googleapis.com/auth/drive.readonly",
    },
    "dropbox": {
        "client_id": DROPBOX_CLIENT_ID,
        "client_secret": DROPBOX_CLIENT_SECRET,
        "auth_url": "https://www.dropbox.com/oauth2/authorize",
        "token_url": "https://api.dropboxapi.com/oauth2/token",
        "scope": "files.content.read",
    },
    "onedrive": {
        "client_id": ONEDRIVE_CLIENT_ID,
        "client_secret": ONEDRIVE_CLIENT_SECRET,
        "auth_url": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        "token_url": "https://login.microsoftonline.com/common/oauth2/v2.0/token",
        "scope": "Files.Read",
    },
    "mega": {
        "api_key": MEGA_API_KEY,
    },
}
