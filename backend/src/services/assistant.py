"""In-app production assistant — deterministic, data-grounded, no LLM.

The chat answers from a compact snapshot of loaded production data.
Five intents are handled by pure-Python rule functions; anything else
falls back to a helpful "what I can answer" message.
"""

import hashlib
import time
from typing import Any

from ..settings import CACHE_TTL_SECONDS
from . import assistant_rules

_ANSWER_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CONTEXT_CACHE: dict[str, tuple[float, Any]] = {}


class AssistantError(RuntimeError):
    """Assistant is unavailable (data not loaded)."""


def describe() -> dict[str, Any]:
    return {
        "enabled": True,
        "model": None,
        "mode": "deterministic",
    }


def _pending_tasks(limit: int = 15) -> list[dict[str, Any]]:
    def load() -> list[dict[str, Any]]:
        from . import tna
        rows = tna.list_tasks(status="Pending")
        rows.sort(key=lambda row: (row.get("due_at") or "9999-12-31", row.get("created_at") or ""))
        return [
            {
                "order_no": row.get("order_no"),
                "buyer": row.get("buyer"),
                "assigned_to": row.get("assigned_process"),
                "raised_by": row.get("created_by_process"),
                "task": row.get("title"),
                "priority": row.get("priority"),
                "due_at": str(row.get("due_at") or "")[:10],
                "days_overdue": row.get("days_overdue", 0),
            }
            for row in rows[:limit]
        ]

    entry = _CONTEXT_CACHE.get("tasks")
    if entry and time.time() - entry[0] < CACHE_TTL_SECONDS:
        return entry[1]
    value = load()
    _CONTEXT_CACHE["tasks"] = (time.time(), value)
    return value


def _mentioned_orders(question: str, limit: int = 2) -> list[dict[str, Any]]:
    """Orders whose number appears verbatim in the question."""
    from . import analytics
    from .normalise import normalize_order_number

    text = normalize_order_number(question)
    if not text:
        return []
    keys: list[str] = []
    for row in analytics.order_directory():
        key = row["order_key"]
        if len(key) >= 4 and key in text and key not in keys:
            keys.append(key)
    details = []
    for key in keys[:limit]:
        detail = analytics.order_detail(key)
        if not detail:
            continue
        detail = dict(detail)
        detail["skus"] = detail.get("skus", [])[:8]
        detail["stages"] = detail.get("stages", [])[:12]
        detail["history"] = detail.get("history", [])[:5]
        if detail.get("commitments"):
            detail["commitments"] = detail["commitments"][:3]
        details.append(detail)
    return details


def build_context(question: str) -> dict[str, Any]:
    """Compact, deterministic facts for one question (kept for compat / debugging)."""
    from . import analytics
    data = analytics.dashboard()
    return {
        "today": time.strftime("%Y-%m-%d"),
        "overview": data["overview"],
        "stages": data["stages"]["stages"],
        "cut_to_pack": data["stages"]["cut_to_pack"],
        "delivery_trend_8_weeks": data["trend"],
        "top_buyers": data["buyers"],
        "urgent_orders": data["watchlist"],
        "open_tna": _pending_tasks(),
        "matched_orders": _mentioned_orders(question),
    }


def _cache_key(question: str) -> str:
    """Stable hash for per-question answer caching."""
    norm = question.strip().lower()
    return hashlib.sha256(norm.encode()).hexdigest()[:16]


def answer_question(question: str) -> dict[str, Any]:
    """Return a deterministic answer for the question, with caching."""
    key = _cache_key(question)
    now = time.time()
    entry = _ANSWER_CACHE.get(key)
    if entry and now - entry[0] < CACHE_TTL_SECONDS:
        return entry[1]

    # Delegate to rule engine
    result = assistant_rules.answer_question(question)

    _ANSWER_CACHE[key] = (now, result)
    return result


def clear_answer_cache() -> None:
    """Call this when new data is ingested so stale answers are not served."""
    _ANSWER_CACHE.clear()
    _CONTEXT_CACHE.clear()
