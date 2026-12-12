"""Light abuse counter for unauthenticated portal access attempts.

Only used when Redis is configured; otherwise the guard is a no-op and
failed access attempts simply get the generic 401.
"""

from .. import redis_cache

WINDOW_SECONDS = 15 * 60
MAX_ATTEMPTS = 10


def _key(ip: str, email: str) -> str:
    return f"portal_access_fail:{ip}:{email}"


def record_failure(ip: str, email: str) -> bool:
    """Count one failed access attempt; return False once the cap is hit."""
    if not redis_cache.configured():
        return True
    try:
        raw = redis_cache.get(_key(ip, email))
        count = 0
        if raw:
            count = int(raw.decode() if isinstance(raw, bytes) else raw)
        if count >= MAX_ATTEMPTS:
            return False
        count += 1
        redis_cache.set(_key(ip, email), str(count).encode(), ttl=WINDOW_SECONDS)
        return True
    except Exception:  # noqa: BLE001 - abuse guard must never break access
        return True
