"""Shared normalisation rules.

Ported from app/atlas_ppc_ai.py so keys produced by the new ingest match the
keys the Streamlit app already uses. Pure stdlib: safe in Workers.
"""

import math
import re
import unicodedata
from datetime import date, datetime
from functools import lru_cache
from typing import Any


def is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    return str(value).strip() == ""


@lru_cache(maxsize=8192)
def _normalize_text_core(text: str) -> str:
    if text.endswith(".0"):
        text = text[:-2]
    text = text.replace("×", "x")
    text = unicodedata.normalize("NFKD", text)
    return re.sub(r"[^a-z0-9]", "", text)


def normalize_text(value: Any) -> str:
    if is_blank(value):
        return ""
    # Memoised: builders call this per row with the same headers/candidates,
    # and the regex/unicodedata work dominates Worker CPU time.
    return _normalize_text_core(str(value).strip().lower())


@lru_cache(maxsize=8192)
def _normalize_order_core(text: str) -> str:
    if text.endswith(".0"):
        text = text[:-2]
    text = re.sub(r"\s+", "", text)
    text = re.sub(r"[-_/]R$", "", text)
    text = re.sub(r"[-_/]REV$", "", text)
    return re.sub(r"[^A-Z0-9]", "", text)


def normalize_order_number(value: Any) -> str:
    if is_blank(value):
        return ""
    return _normalize_order_core(str(value).strip().upper())


def to_number(value: Any) -> float:
    if is_blank(value):
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "")
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    if not match:
        return 0.0
    try:
        return float(match.group(0))
    except ValueError:
        return 0.0


def to_iso_date(value: Any) -> str | None:
    """Return YYYY-MM-DD or None. Accepts Excel serials, dates and common text."""
    if is_blank(value):
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (int, float)) and 20_000 < float(value) < 60_000:
        try:
            from datetime import timedelta

            return (date(1899, 12, 30) + timedelta(days=float(value))).isoformat()
        except Exception:
            return None
    text = str(value).strip()
    for fmt in (
        "%Y-%m-%d", "%d-%b-%Y", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y",
        "%d.%m.%Y", "%Y/%m/%d", "%d %b %Y", "%b %d, %Y",
    ):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def iso_week(value: str | None) -> str | None:
    if not value:
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    year, week, _ = parsed.isocalendar()
    return f"{year}-W{week:02d}"


PROCESS_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("YARN", ("yd", "yarn dyeing", "yarn dyed")),
    ("YD WEAVING", ("weaving", "wvg")),
    (
        "GREIGE",
        ("fd", "fp", "fdfp", "fab dyeing", "fab printing", "fab purchase",
         "greige", "grey fabric", "kora"),
    ),
    (
        "FDFP",
        ("fd", "fp", "fdfp", "fab dyeing", "fab printing", "fab purchase",
         "greige", "grey fabric", "kora"),
    ),
    ("WASHING / SANFO", ("wash", "washing", "sanfo", "softner", "softener",
                         "finish", "finishing")),
    (
        "OTHER PROCESS",
        ("emb", "embroidery", "hole stitch", "hole stich", "baby o/l", "baby ol",
         "quilt", "quilting", "vad", "tucking", "non woven", "fring", "tassel",
         "button", "ring"),
    ),
]

ALWAYS_PROCESSES = ("CUT TO PACK",)


def classify_processes(process_value: Any) -> list[str]:
    """Map one PROCESS cell to the stage tags used by the dashboards."""
    text = normalize_text(process_value)
    identified: set[str] = set()
    for name, keywords in PROCESS_KEYWORDS:
        if any(normalize_text(keyword) in text for keyword in keywords):
            identified.add(name)
    # YD implies yarn dyeing and weaving, as in the legacy classifier.
    if "YARN" in identified:
        identified.update({"YD", "YD WEAVING"})
    identified.update(ALWAYS_PROCESSES)
    return sorted(identified)


def order_payload(fields: dict[str, Any]) -> dict[str, Any]:
    """Trim empty strings so JSON stays small."""
    return {key: value for key, value in fields.items() if not is_blank(value)}
