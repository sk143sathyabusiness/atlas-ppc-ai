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
from builtins import set as _builtin_set
from typing import Any

from .. import redis_cache, settings

PREFIX = "atlas:resp:v1:"
REGISTRY_KEY = PREFIX + "__names__"
LOCAL_TTL_SECONDS = 300
# Single Redis values above ~64 KB get the connection closed from a Worker,
# so larger gzipped payloads are split into PART_SIZE chunks stored under
# "<name>#<i>" with the part count at "<name>#count".
SINGLE_LIMIT_BYTES = 60_000
PART_SIZE_BYTES = 30_000

# Payload names owned by analytics/factory_plan/tna_workspace. Module and
# workflow-position names are dynamic; they are tracked in the Redis registry
# (see set()) so invalidate() can delete them without importing those modules.
_KNOWN_NAMES = (
    "dashboard",
    "filters",
    "stage-summary",
    "workflow",
    "tna-workspace",
    "factory_plan:rows",
)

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
            raw = _read_parts(name)
            if raw is None:
                return None
        payload = json.loads(gzip.decompress(raw))
        value = payload["value"]
        with _lock:
            _local[name] = (now, value)
        return value
    except Exception:
        return None


def _read_parts(name: str) -> bytes | None:
    count_raw = redis_cache.get(PREFIX + name + "#count")
    if not count_raw:
        return None
    count = int(count_raw)
    if count < 1:
        return None
    parts = redis_cache.mget([f"{PREFIX}{name}#{i}" for i in range(count)])
    if any(part is None for part in parts):
        return None
    return b"".join(parts)


def _delete_parts(name: str) -> None:
    count_raw = redis_cache.get(PREFIX + name + "#count")
    if not count_raw:
        return
    count = int(count_raw)
    keys = [f"{PREFIX}{name}#{i}" for i in range(count)]
    keys.append(PREFIX + name + "#count")
    redis_cache.delete(*keys)


def store_parts(name: str, gz: bytes) -> None:
    """Store a pre-gzipped payload as chunked parts (used by the admin API
    for the TNA workspace, whose 62k-row value is computed off-Worker)."""
    ttl = settings.REDIS_READY_TTL_SECONDS
    parts = [gz[i:i + PART_SIZE_BYTES] for i in range(0, len(gz), PART_SIZE_BYTES)] or [b""]
    for i, part in enumerate(parts):
        redis_cache.set(f"{PREFIX}{name}#{i}", part, ttl)
    redis_cache.set(PREFIX + name + "#count", str(len(parts)).encode(), ttl)
    redis_cache.delete(PREFIX + name)
    redis_cache.sadd(REGISTRY_KEY, name)


def set(name: str, value: Any) -> None:
    with _lock:
        _local[name] = (time.time(), value)
    if not redis_cache.configured():
        return
    # Large blobs (full fact-table row sets, the 62k-row TNA workspace) cost
    # more Worker CPU to serialise than they save, and single Redis values
    # above ~64 KB get the connection closed from the Worker anyway. Keep
    # those in the in-process cache only.
    if isinstance(value, (list, dict)) and len(value) > 5000:
        return
    try:
        payload = {"at": time.time(), "value": value}
        raw = gzip.compress(json.dumps(payload, separators=(",", ":")).encode())
        if len(raw) <= SINGLE_LIMIT_BYTES:
            redis_cache.set(PREFIX + name, raw, settings.REDIS_READY_TTL_SECONDS)
            _delete_parts(name)
        else:
            store_parts(name, raw)
        redis_cache.sadd(REGISTRY_KEY, name)
    except Exception:
        pass


def invalidate(only: Any = None) -> None:
    """Clear cached payloads in-process and in Redis.

    Writes call this via analytics.clear_cache(); without the Redis delete,
    other Worker isolates keep serving pre-write payloads until their TTL.
    `only` restricts the wipe to the given names (an entry ending in "*"
    matches by prefix) — used by master-plan ingests so payloads derived
    solely from fact_process (the TNA workspace, per-source modules) stay
    cached. The registry is only wiped on a full invalidation.
    """

    def matches(name: str) -> bool:
        return any(
            wanted == name or (wanted.endswith("*") and name.startswith(wanted[:-1]))
            for wanted in wanted_names
        )

    wanted_names: list[str] = [] if only is None else list(only)
    with _lock:
        if only is None:
            names = _builtin_set(_KNOWN_NAMES) | _builtin_set(_local.keys())
            _local.clear()
        else:
            names = {
                name
                for name in (_builtin_set(_KNOWN_NAMES) | _builtin_set(_local.keys()))
                if matches(name)
            }
            for name in [n for n in _local if matches(n)]:
                del _local[name]
    if not redis_cache.configured():
        return
    try:
        registry = redis_cache.smembers(REGISTRY_KEY)
        if only is None:
            names.update(registry)
        else:
            names.update(name for name in registry if matches(name))
        names = sorted(name for name in names if name)
        keys = [PREFIX + name for name in names]
        if only is None:
            keys.append(REGISTRY_KEY)
        # Chunked payloads: fetch part counts in one MGET, delete parts too.
        counts = redis_cache.mget([PREFIX + name + "#count" for name in names])
        for name, count_raw in zip(names, counts):
            if not count_raw:
                continue
            keys.append(PREFIX + name + "#count")
            keys.extend(f"{PREFIX}{name}#{i}" for i in range(int(count_raw)))
        redis_cache.delete(*keys)
        if only is not None and names:
            redis_cache.srem(REGISTRY_KEY, *names)
    except Exception:
        pass
