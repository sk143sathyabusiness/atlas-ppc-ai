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

# In-app assistant. Same OpenRouter account the Streamlit app already uses;
# leave the key empty to hide the chat from the console.
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY") or ""
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL") or "nvidia/nemotron-3.5-lightning:free"
OPENROUTER_URL = (os.getenv("OPENROUTER_URL") or "https://openrouter.ai/api/v1").rstrip("/")
ASSISTANT_MAX_TOKENS = int(os.getenv("ASSISTANT_MAX_TOKENS") or "700")

CORS_ORIGINS = [
    origin.strip()
    for origin in (os.getenv("CORS_ORIGINS") or "*").split(",")
    if origin.strip()
]


def _flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() not in ("0", "false", "no", "off")


# Writes require a signed-in Supabase user once the database is configured.
# Set AUTH_REQUIRED=false for a local backend without the login gate.
AUTH_REQUIRED = _flag("AUTH_REQUIRED", bool(SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY))


def supabase_configured() -> bool:
    return bool(SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY)


def assistant_enabled() -> bool:
    return _flag("ASSISTANT_ENABLED", bool(OPENROUTER_API_KEY))
