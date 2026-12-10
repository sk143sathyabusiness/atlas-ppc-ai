"""Precomputed response payloads stored in Redis.

The Worker serves these small blobs instead of re-aggregating the full fact
tables, which keeps both subrequest count and CPU time within free-plan limits.
"""

import time
from typing import Any

from .. import redis_cache, settings

PREFIX = "atlas:resp:v1:"


def get(name: str) -> Any:
    if not redis_cache.configured():
        return None
    try:
        raw = redis_cache.get(PREFIX + name)
        if raw is None:
            return None
        import gzip
        import json

        payload = json.loads(gzip.decompress(raw))
        return payload["value"]
    except Exception:
        return None


def set(name: str, value: Any) -> None:
    if not redis_cache.configured():
        return
    try:
        import gzip
        import json

        payload = {"at": time.time(), "value": value}
        raw = gzip.compress(json.dumps(payload, separators=(",", ":")).encode())
        redis_cache.set(PREFIX + name, raw, settings.REDIS_READY_TTL_SECONDS)
    except Exception:
        pass
