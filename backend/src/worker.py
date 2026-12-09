"""Cloudflare Python Worker entrypoint.

Local development uses uvicorn (`uvicorn src.app:app`). In production,
wrangler bundles this file and the ASGI adapter serves the same FastAPI app.
"""

import sys
from pathlib import Path

try:
    from src.app import app
except ImportError:  # pragma: no cover - bundle resolution fallback
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from src.app import app

try:
    from workers import asgi
except ImportError as error:  # pragma: no cover - only available in Workers
    raise RuntimeError(
        "The 'workers' package is required for Cloudflare deployment. "
        "Run locally with uvicorn instead."
    ) from error

Default = asgi.entrypoint(app)
