"""Precomputed response payloads stored in Redis, with an in-process fallback.

The Worker serves these small blobs instead of re-aggregating the full fact
tables, which keeps both subrequest count and CPU time within free-plan limits.
On hosts without Redis (local dev or a Render web service) the same payloads are
kept in a short-lived process cache so repeated requests stay fast.
"""

import gzip
import json
import threading
import time
from typing import Any

from .. import redis_cache, settings

PREFIX = "atlas:resp:v1:"
LOCAL_TTL_SECONDS = 300

_local: dict[str, tuple[float, Any]] = {}
_lock = threading.RLock()


def get(name: str) -> Any:
    now = time.time()
    with _lock:
        entry = _local.get(name)
        if entry and now - entry[0] < LOCAL_TTL_SECONDS:
            return entry[1]
        if not redis_cache.configured():
            return None
    try:
        raw = redis_cache.get(PREFIX + name)
        if raw is None:
            return None
        payload = json.loads(gzip.decompress(raw))
        value = payload["value"]
        with _lock:
            _local[name] = (now, value)
        return value
    except Exception:
        return None


def set(name: str, value: Any) -> None:
    with _lock:
        _local[name] = (time.time(), value)
    if not redis_cache.configured():
        return
    try:
        payload = {"at": time.time(), "value": value}
        raw = gzip.compress(json.dumps(payload, separators=(",", ":")).encode())
        redis_cache.set(PREFIX + name, raw, settings.REDIS_READY_TTL_SECONDS)
    except Exception:
        pass


def invalidate() -> None:
    with _lock:
        _local.clear()
