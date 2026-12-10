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
    "REDIS_HOST",
    "REDIS_PORT",
    "REDIS_USER",
    "REDIS_PASSWORD",
    "REDIS_TIMEOUT_SECONDS",
    "REDIS_PAGE_TTL_SECONDS",
    "REDIS_READY_TTL_SECONDS",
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


_seed_environ()

from src.app import app  # noqa: E402  (bindings must be seeded first)

try:
    from workers import asgi
except ImportError as error:  # pragma: no cover - only available in Workers
    raise RuntimeError(
        "The 'workers' package is required for Cloudflare deployment. "
        "Run locally with uvicorn instead."
    ) from error

Default = asgi.entrypoint(app)
