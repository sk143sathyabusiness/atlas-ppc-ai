"""TNA Workspace, ported from the Streamlit app.

Values must match `ATLAS PPCAI optimize.py`:

* ``get_tna_status``            -> status text/type/delay days
* ``_status_group``             -> Yet to commit / Pending over due / ...
* ``_build_tna_workspace_data`` -> Current Commitment fallback chain + ageing
* ``_tna_workspace_category_mask`` -> the ten TNA index categories
* ``build_design_tna``          -> which source column feeds each process

Process date columns differ per source sheet, so they are read from the stored
raw ``payload`` by normalised header name instead of the generic ingest aliases.
"""

from __future__ import annotations

from datetime import date, datetime
from functools import lru_cache
from typing import Any, Iterable

from .. import supabase
from . import fact_cache, response_cache
from .analytics import clear_cache
from .normalise import is_blank, normalize_order_number, normalize_text

CATEGORIES = [
    "YARN",
    "YD IN",
    "YD OSD",
    "YD WVG IN",
    "YDWVG OSW",
    "GREIGE",
    "FDFP APM",
    "FDFP OUTSIDE",
    "OTHER PROCESS",
    "CUT TO PACK BY LOCATION WISE",
]

STATUS_GROUPS = [
    "Yet to commit",
    "Pending over due",
    "Pending on track",
    "Completed in delay",
    "Completed on time",
]

PENDING_GROUPS = {"Yet to commit", "Pending over due", "Pending on track"}

# process -> (commitment candidates, completed candidates)  [build_design_tna]
SOURCE_DATE_COLUMNS: dict[str, tuple[list[str], list[str]]] = {
    "YARN": (
        ["Yarn commitment", "Committed date", "Requirement date"],
        ["Recd date", "Received date"],
    ),
    "YD": (
        ["Revised Committed date", "PP meeting commitment date", "Committed date"],
        ["Dyed Yarn received date", "Yarn Dyed received date", "Received date"],
    ),
    "YD WEAVING": (
        ["Weaving commitment date", "Committed date", "Warping Plan"],
        ["Weaving completion date", "Wvg completion date", "Fabric received date"],
    ),
    "WASHING / SANFO": (
        ["Process commitment date", "Committed date", "Process Plan"],
        ["Process completion date", "Process recd date", "Completed date"],
    ),
    "GREIGE": (
        ["Kora Commitment Date", "Kora Commitmen date", "Commitment Date", "COMMITMENT DATE"],
        ["Received Date", "Fab received date", "Actual received date"],
    ),
    "FDFP": (
        ["REVISED PPM COMMITMENT", "PPC DATE", "Purchase/Stock/ Weaving Comit Date"],
        [
            "DYED & Print FABRIC RECEIVED DATE",
            "FABRIC RECEIVED DATE",
            "Actual received date",
        ],
    ),
}

# Process-level columns that live on the master sheet [append_master_tna_rows].
MASTER_DATE_COLUMNS: dict[str, tuple[list[str], list[str]]] = {
    "WAREHOUSE": (["WH COMMIT DATE"], ["WH ACTUAL ISSUE DATE"]),
    "CUTTING": (["CUTTING COMMIT DATE"], ["CUTTING ACTUAL COM DATE"]),
    "SEWING": (["SEW COMMIT DATE"], ["SEW ACTUAL COMMIT DATE"]),
    "CHECKING": (
        ["CK PK COMMIT DATE"],
        ["CK PK ACTUAL COM DATE", "CK ACTUAL COMMIT DATE"],
    ),
    "FILLING": (["FILLING ACTUAL COMMIT DATE"], ["FILLING ACTUAL COMMIT DATE"]),
    "PACKING": (
        ["CK PK COMMIT DATE"],
        ["PACK ACTUAL COMMIT DATE", "CK PK ACTUAL COM DATE"],
    ),
}

SOURCE_PROCESS = {
    "YARN": "YARN",
    "YD": "YD",
    "GREIGE": "GREIGE",
    "FDFP": "FDFP",
}

WASHING_KEYWORDS = ("WASH", "SANFO", "SOFTENER", "SOFTNER")

OWNER_KEYS = ("OWNER", "OWNER PROCESS", "PROCESS OWNER", "OWNER NAME")
REVISED_KEYS = ("LATEST REVISED COMMITMENT", "REVISED COMMITMENT", "REVISED COMMITTED DATE")
PP_COMMIT_KEYS = ("PP MEETING COMMITMENT", "PP MEETING COMMITMENT DATE", "PP COMMITMENT")

ROW_COLUMNS = (
    "order_no,design_no,buyer,source,process_name,commitment_date,actual_date,"
    "order_qty,delivered_qty,status,payload"
)

MASTER_COLUMNS = "order_no,design_no,buyer,pp_meeting_date,processes,payload"


def _as_date(value: Any) -> date | None:
    if is_blank(value):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()[:10]
    for fmt in ("%Y-%m-%d", "%d-%b-%Y", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


@lru_cache(maxsize=512)
def _normalized_payload_keys(keys: tuple[str, ...]) -> tuple[str, ...]:
    # Rows from one sheet share the same header tuple; cache its normalisation
    # instead of re-running normalize_text for every key of every row.
    return tuple(normalize_text(key) for key in keys)


def _payload_columns(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    return dict(zip(_normalized_payload_keys(tuple(payload.keys())), payload.values()))


def _payload_value(columns: dict[str, Any], candidates: Iterable[str]) -> Any:
    """First candidate header present with a non-blank value."""
    for candidate in candidates:
        value = columns.get(normalize_text(candidate))
        if not is_blank(value):
            return value
    return None


def _first_date(columns: dict[str, Any], candidates: Iterable[str]) -> date | None:
    return _as_date(_payload_value(columns, candidates))


def status_for(commitment: date | None, completed: date | None, today: date) -> tuple[str, str, int | None]:
    """Mirror get_tna_status: returns (label, type, delay_days)."""
    if commitment is None:
        return "Not Available", "NA", None
    if completed is not None:
        delay = (completed - commitment).days
        if delay <= 0:
            return "✅ On Time", "ONTIME", delay
        return f"🔴 Delay {delay} Days", "DELAY", delay
    delay = (today - commitment).days
    if delay > 0:
        return f"🔴 Delay {delay} Days", "DELAY", delay
    return f"🟡 Pending | Due in {abs(delay)} Days", "PENDING", delay


def status_group_for(commitment: date | None, completed: date | None, today: date) -> str:
    """Mirror _status_group."""
    if commitment is None:
        return "Yet to commit"
    if completed is None:
        return "Pending over due" if today > commitment else "Pending on track"
    return "Completed in delay" if completed > commitment else "Completed on time"


def ageing_days(commitment: date | None, completed: date | None, delay: int | None, today: date) -> int:
    if completed is None and commitment is not None:
        return max(0, (today - commitment).days)
    if delay is not None:
        return max(0, delay)
    return 0


def category_for(process: str, owner: str) -> str:
    """Mirror _tna_workspace_category_mask."""
    process_upper = (process or "").strip().upper()
    owner_upper = (owner or "").strip().upper()
    if process_upper == "YARN":
        return "YARN"
    if process_upper == "YD":
        return "YD IN" if owner_upper == "APM" else "YD OSD"
    if process_upper == "YD WEAVING":
        is_inside = "A4" in owner_upper or "RAGUPATHI" in owner_upper
        return "YD WVG IN" if is_inside else "YDWVG OSW"
    if process_upper == "GREIGE":
        return "GREIGE"
    if process_upper == "FDFP":
        return "FDFP APM" if owner_upper == "APM" else "FDFP OUTSIDE"
    if process_upper in {"CUTTING", "CHECKING", "FILLING", "PACKING"}:
        return "CUT TO PACK BY LOCATION WISE"
    return "OTHER PROCESS"


def _matches_category(process: str, owner: str, category: str) -> bool:
    return category_for(process, owner) == category


def _owner_from(payload: Any, columns: dict[str, Any] | None = None) -> str:
    if columns is None:
        columns = _payload_columns(payload)
    value = _payload_value(columns, OWNER_KEYS)
    return "" if value is None else str(value).strip()


def _process_rows(rows: list[dict[str, Any]], today: date) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for row in rows:
        source = (row.get("source") or "").strip().upper()
        columns = _payload_columns(row.get("payload"))
        process = SOURCE_PROCESS.get(source)

        if source == "YD_WVG":
            name = " ".join(
                str(part)
                for part in (
                    row.get("process_name"),
                    _payload_value(columns, ("Process",)),
                    _payload_value(columns, ("Stage",)),
                )
                if part
            ).upper()
            is_washing = any(keyword in name for keyword in WASHING_KEYWORDS)
            process = "WASHING / SANFO" if is_washing else "YD WEAVING"
        if process is None:
            continue

        commitment_columns, completed_columns = SOURCE_DATE_COLUMNS[process]
        commitment = _first_date(columns, commitment_columns) or _as_date(
            row.get("commitment_date")
        )
        completed = _first_date(columns, completed_columns) or _as_date(
            row.get("actual_date")
        )
        owner = _owner_from(row.get("payload"), columns)
        output.append(
            _build_row(
                order_no=row.get("order_no"),
                design_no=row.get("design_no"),
                buyer=row.get("buyer"),
                process=process,
                owner=owner,
                commitment=commitment,
                completed=completed,
                quantity=row.get("order_qty") or 0,
                completed_qty=row.get("delivered_qty") or 0,
                columns=columns,
                today=today,
            )
        )
    return output


def _master_rows(rows: list[dict[str, Any]], today: date) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for row in rows:
        payload = row.get("payload")
        columns = _payload_columns(payload)
        pp_meeting = _as_date(row.get("pp_meeting_date"))
        for process, (commitment_columns, completed_columns) in MASTER_DATE_COLUMNS.items():
            commitment = _first_date(columns, commitment_columns)
            completed = _first_date(columns, completed_columns)
            if commitment is None and completed is None:
                continue
            output.append(
                _build_row(
                    order_no=row.get("order_no"),
                    design_no=row.get("design_no"),
                    buyer=row.get("buyer"),
                    process=process,
                    owner=_owner_from(payload, columns),
                    commitment=commitment or pp_meeting,
                    completed=completed,
                    quantity=0,
                    completed_qty=0,
                    columns=columns,
                    today=today,
                )
            )
    return output


def _build_row(
    *,
    order_no: Any,
    design_no: Any,
    buyer: Any,
    process: str,
    owner: str,
    commitment: date | None,
    completed: date | None,
    quantity: Any,
    completed_qty: Any,
    columns: dict[str, Any],
    today: date,
) -> dict[str, Any]:
    latest_revised = _first_date(columns, REVISED_KEYS)
    pp_commitment = _first_date(columns, PP_COMMIT_KEYS)
    # Current Commitment: saved override -> latest revised -> PP meeting -> plan
    current = latest_revised or pp_commitment or commitment

    label, status_type, delay = status_for(current, completed, today)
    group = status_group_for(current, completed, today)
    order_text = str(order_no or "Not Available").strip() or "Not Available"
    design_text = str(design_no or "Not Available").strip() or "Not Available"
    return {
        "entity_key": "|".join(
            [normalize_order_number(order_text), normalize_text(design_text), normalize_text(process)]
        ),
        "order_no": order_text,
        "design_no": design_text,
        "buyer": str(buyer or "").strip(),
        "process": process,
        "owner": owner,
        "category": category_for(process, owner),
        "commitment_date": commitment.isoformat() if commitment else None,
        "current_commitment": current.isoformat() if current else None,
        "completed_date": completed.isoformat() if completed else None,
        "quantity": float(quantity or 0),
        "completed_qty": float(completed_qty or 0),
        "status": label,
        "status_type": status_type,
        "status_group": group,
        "delay_days": delay,
        "ageing_days": ageing_days(current, completed, delay, today),
    }


def _apply_overrides(rows: list[dict[str, Any]], today: date) -> None:
    overrides = supabase.select(
        "tna_commitments",
        columns="entity_key,revised_commitment,feedback",
        limit=5000,
    )
    if not overrides:
        return
    saved = {row["entity_key"]: row for row in overrides if row.get("entity_key")}
    for row in rows:
        override = saved.get(row["entity_key"])
        if not override:
            continue
        revised = _as_date(override.get("revised_commitment"))
        if revised is None:
            continue
        completed = _as_date(row["completed_date"])
        label, status_type, delay = status_for(revised, completed, today)
        row.update(
            {
                "current_commitment": revised.isoformat(),
                "status": label,
                "status_type": status_type,
                "delay_days": delay,
                "status_group": status_group_for(revised, completed, today),
                "ageing_days": ageing_days(revised, completed, delay, today),
                "feedback": override.get("feedback") or "",
            }
        )


def build_workspace() -> list[dict[str, Any]]:
    """All TNA workspace rows, de-duplicated on the entity key."""
    cached = response_cache.get("tna-workspace")
    if cached is not None:
        return cached
    today = date.today()
    # Warmed payload page sets (superset columns incl. payload) keep this
    # within the Worker subrequest cap; fall back to a live scan when cold.
    master = fact_cache.read_table("fact_master_payload")
    if master is None:
        master = supabase.select("fact_master", columns=MASTER_COLUMNS, paginate=True)
    # fact_process is append-only per upload; the latest batch per source wins.
    process = fact_cache.read_table("fact_process_payload")
    if process is None:
        process = supabase.select("fact_process", columns=ROW_COLUMNS, paginate=True)

    rows = _master_rows(master, today) + _process_rows(process, today)
    rows.sort(key=lambda row: (row["status_group"], -row["ageing_days"]))
    deduped: dict[str, dict[str, Any]] = {}
    for row in rows:
        deduped[row["entity_key"]] = row
    result = list(deduped.values())
    _apply_overrides(result, today)
    result.sort(
        key=lambda row: (
            STATUS_GROUPS.index(row["status_group"]),
            -int(row["ageing_days"] or 0),
            row["order_no"],
        )
    )
    response_cache.set("tna-workspace", result)
    return result


def workspace_summary(rows: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    if rows is None:
        rows = build_workspace()
    counts = {group: 0 for group in STATUS_GROUPS}
    by_category = {category: {"total": 0, "pending": 0, "overdue": 0} for category in CATEGORIES}
    for row in rows:
        counts[row["status_group"]] = counts.get(row["status_group"], 0) + 1
        bucket = by_category.setdefault(
            row["category"], {"total": 0, "pending": 0, "overdue": 0}
        )
        bucket["total"] += 1
        if row["status_group"] in PENDING_GROUPS:
            bucket["pending"] += 1
        if row["status_group"] == "Pending over due":
            bucket["overdue"] += 1
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "total": len(rows),
        "counts": counts,
        "by_category": by_category,
    }


def invalidate() -> None:
    clear_cache()
