"""Cloudflare Python Worker entrypoint.

Wrangler treats the entrypoint's directory as the bundle root, so this file
lives at the project root to keep `src` importable as a package (its modules
use relative imports such as `from .routers import ...`).

Cloudflare exposes vars, secrets and bindings on the `env` object, not in
`os.environ`, but `src.settings` reads `os.environ` at import time. So bindings
are copied into `os.environ` here, before the app is imported. Under uvicorn
the Workers SDK is absent and this block is skipped.

Local development uses uvicorn (`uvicorn src.app:app`); in production the ASGI
adapter in the Workers SDK serves the same FastAPI app.
"""

import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

# Keys `src.settings` cares about, in case attribute enumeration is incomplete.
_ENV_KEYS = (
    "SUPABASE_URL",
    "SUPABASE_SERVICE_ROLE_KEY",
    "API_KEY",
    "AUTH_REQUIRED",
    "ASSISTANT_ENABLED",
    "CORS_ORIGINS",
    "OPENROUTER_API_KEY",
    "OPENROUTER_MODEL",
    "OPENROUTER_URL",
    "ASSISTANT_MAX_TOKENS",
    "CACHE_TTL_SECONDS",
    "MAX_PAGE_SIZE",
    "MAX_UPLOAD_BYTES",
    "UPLOAD_LOG_RETENTION_DAYS",
    "STALE_UPLOAD_HOURS",
    "REDIS_HOST",
    "REDIS_PORT",
    "REDIS_USER",
    "REDIS_PASSWORD",
    "REDIS_TIMEOUT_SECONDS",
    "REDIS_PAGE_TTL_SECONDS",
    "REDIS_READY_TTL_SECONDS",
    "GMAIL_CLIENT_ID",
    "GMAIL_CLIENT_SECRET",
    "GMAIL_REFRESH_TOKEN",
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_STARTTLS",
    "SMTP_USER",
    "SMTP_FROM",
    "SMTP_PASSWORD",
    "GMAIL_APP_PASSWORD",
    "MAIL_API_URL",
    "MAIL_API_KEY",
)


def _seed_environ() -> None:
    """Copy Worker bindings (vars + secrets) into os.environ."""
    try:
        from workers import env as bindings
    except ImportError:  # local uvicorn / plain CPython
        return

    names = set(_ENV_KEYS)
    try:
        names.update(
            name for name in dir(bindings) if not name.startswith("_")
        )
    except Exception:  # pragma: no cover - proxy may not enumerate
        pass

    for name in names:
        try:
            value = getattr(bindings, name, None)
        except Exception:  # pragma: no cover - unreadable binding
            continue
        if isinstance(value, str):
            os.environ.setdefault(name, value)


def _patch_httpx_null_bodies() -> None:
    """Let httpx's Workers transport read responses that have no body.

    The Pyodide transport builds every response with
    ``response.body.getReader()``. Fetch leaves ``body`` null for null-body
    responses (204 No Content, 205, 304), so PostgREST's
    ``Prefer: return=minimal`` DELETE/PATCH replies raised
    "'JsNull' object has no attribute 'getReader'" instead of returning a
    response. Rebuild those replies as empty bodies.
    """
    try:
        import httpx
        from httpx._transports import jsfetch
    except Exception:  # local uvicorn: there is no Pyodide transport
        return

    original = getattr(jsfetch, "_js_response_to_python", None)
    if original is None or getattr(original, "_atlas_null_body_guard", False):
        return

    def guarded(Stream, response_js, read_timeout, abort_controller_js):
        body = response_js.body
        if body is None or not hasattr(body, "getReader"):
            headers = dict(response_js.headers.entries())
            headers["content-encoding"] = "identity"
            return httpx.Response(
                status_code=response_js.status,
                headers=headers,
                content=b"",
            )
        return original(Stream, response_js, read_timeout, abort_controller_js)

    guarded._atlas_null_body_guard = True  # type: ignore[attr-defined]
    jsfetch._js_response_to_python = guarded  # type: ignore[assignment]


_seed_environ()
_patch_httpx_null_bodies()

from src.app import app  # noqa: E402  (bindings must be seeded first)

try:
    from workers import asgi
except ImportError as error:  # pragma: no cover - only available in Workers
    raise RuntimeError(
        "The 'workers' package is required for Cloudflare deployment. "
        "Run locally with uvicorn instead."
    ) from error

Default = asgi.entrypoint(app)
