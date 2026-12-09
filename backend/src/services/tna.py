"""TNA operations: tasks, revised commitments, audit history."""

import uuid
from datetime import date, datetime, timezone
from typing import Any

from .. import supabase
from ..schemas import CommitmentIn, TaskComplete, TaskCreate
from .analytics import clear_cache
from .normalise import normalize_order_number, normalize_text

TASK_COLUMNS = (
    "task_id,entity_key,order_no,design_no,buyer,source_process,"
    "assigned_process,created_by_process,task_type,title,details,priority,"
    "due_at,status,created_at,completed_at,completed_by_process,completion_notes"
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _entity_key(order_no: str, design_no: str, process: str) -> str:
    return "|".join(
        [
            normalize_order_number(order_no),
            normalize_text(design_no),
            normalize_text(process),
        ]
    )


def _decorate(task: dict[str, Any]) -> dict[str, Any]:
    overdue_days = 0
    if task.get("status") == "Pending" and task.get("due_at"):
        try:
            due = datetime.fromisoformat(str(task["due_at"]).replace("Z", "+00:00"))
            if due.tzinfo is None:
                # PostgREST can return a timestamptz without an offset.
                due = due.replace(tzinfo=timezone.utc)
            overdue_days = max(0, (datetime.now(timezone.utc) - due).days)
        except ValueError:
            overdue_days = 0
    return {**task, "days_overdue": overdue_days, "is_overdue": overdue_days > 0}


def list_tasks(
    *, process: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    params: dict[str, str] = {}
    if process:
        params["assigned_process"] = f"eq.{process}"
    if status:
        params["status"] = f"eq.{status}"
    rows = supabase.select(
        "tna_tasks",
        columns=TASK_COLUMNS,
        params=params,
        order="created_at.desc",
        limit=500,
    )
    rows = [_decorate(row) for row in rows]
    rows.sort(
        key=lambda row: (
            0 if row.get("status") == "Pending" else 1,
            row.get("due_at") or "9999-12-31",
        )
    )
    return rows


def create_task(payload: TaskCreate) -> dict[str, Any]:
    task_id = str(uuid.uuid4())
    created_at = _now()
    order_key = normalize_order_number(payload.order_no)
    design_key = normalize_text(payload.design_no)
    entity_key = payload.entity_key or _entity_key(
        payload.order_no, payload.design_no, payload.source_process
    )
    record = {
        "task_id": task_id,
        "entity_key": entity_key,
        "order_no": payload.order_no,
        "order_key": order_key,
        "design_no": payload.design_no,
        "design_key": design_key,
        "buyer": payload.buyer,
        "source_process": payload.source_process,
        "assigned_process": payload.assigned_process,
        "created_by_process": payload.created_by_process,
        "task_type": payload.task_type,
        "title": payload.title.strip(),
        "details": payload.details.strip(),
        "priority": payload.priority,
        "due_at": payload.due_at.isoformat() if payload.due_at else None,
        "status": "Pending",
        "created_at": created_at,
    }
    created = supabase.insert("tna_tasks", record, returning=True)
    supabase.insert(
        "tna_history",
        {
            "entity_key": entity_key,
            "order_no": payload.order_no,
            "order_key": order_key,
            "design_no": payload.design_no,
            "design_key": design_key,
            "process": payload.source_process,
            "event_type": payload.task_type,
            "actor_process": payload.created_by_process,
            "target_process": payload.assigned_process,
            "details": f"{payload.title.strip()}: {payload.details.strip()}",
            "task_id": task_id,
            "created_at": created_at,
        },
    )
    clear_cache()
    return created[0] if created else record


def complete_task(task_id: str, payload: TaskComplete) -> dict[str, Any]:
    rows = supabase.select(
        "tna_tasks",
        columns=TASK_COLUMNS,
        params={"task_id": f"eq.{task_id}"},
        limit=1,
    )
    if not rows:
        raise LookupError("The selected TNA task no longer exists.")
    task = rows[0]
    if task.get("status") != "Pending":
        raise ValueError("Only pending TNA tasks can be completed.")

    completed_at = _now()
    supabase.update(
        "tna_tasks",
        {
            "status": "Completed",
            "completed_at": completed_at,
            "completed_by_process": payload.completed_by_process,
            "completion_notes": payload.completion_notes.strip(),
        },
        params={"task_id": f"eq.{task_id}", "status": "eq.Pending"},
        returning=False,
    )
    supabase.insert(
        "tna_history",
        {
            "entity_key": task.get("entity_key") or "",
            "order_no": task.get("order_no") or "",
            "order_key": task.get("order_key") or "",
            "design_no": task.get("design_no") or "",
            "design_key": task.get("design_key") or "",
            "process": task.get("source_process") or "",
            "event_type": "Task completed",
            "actor_process": payload.completed_by_process,
            "target_process": task.get("created_by_process") or "",
            "details": payload.completion_notes.strip() or task.get("title") or "",
            "old_value": "Pending",
            "new_value": "Completed",
            "task_id": task_id,
            "created_at": completed_at,
        },
    )
    clear_cache()
    return {
        **task,
        "status": "Completed",
        "completed_at": completed_at,
        "completed_by_process": payload.completed_by_process,
        "completion_notes": payload.completion_notes.strip(),
    }


def save_commitment(payload: CommitmentIn) -> dict[str, Any]:
    entity_key = _entity_key(payload.order_no, payload.design_no, payload.process)
    updated_at = _now()
    record = {
        "entity_key": entity_key,
        "order_no": payload.order_no,
        "order_key": normalize_order_number(payload.order_no),
        "design_no": payload.design_no,
        "design_key": normalize_text(payload.design_no),
        "process": payload.process,
        "revised_commitment": payload.revised_commitment.isoformat(),
        "revised_date": payload.revised_commitment.isoformat(),
        "feedback": payload.feedback.strip(),
        "updated_by_process": payload.updated_by_process,
        "updated_at": updated_at,
    }
    saved = supabase.upsert(
        "tna_commitments",
        record,
        on_conflict="entity_key",
        returning=True,
    )
    supabase.insert(
        "tna_history",
        {
            "entity_key": entity_key,
            "order_no": payload.order_no,
            "order_key": record["order_key"],
            "design_no": payload.design_no,
            "design_key": record["design_key"],
            "process": payload.process,
            "event_type": "Commitment revised",
            "actor_process": payload.updated_by_process,
            "details": payload.feedback.strip(),
            "new_value": payload.revised_commitment.isoformat(),
            "created_at": updated_at,
        },
    )
    clear_cache()
    return saved[0] if saved else record


def list_commitments(order_no: str | None = None) -> list[dict[str, Any]]:
    params = {}
    if order_no:
        params["order_key"] = f"eq.{normalize_order_number(order_no)}"
    return supabase.select(
        "tna_commitments",
        params=params,
        order="updated_at.desc",
        limit=500,
    )


def list_history(order_no: str | None = None, entity_key: str | None = None) -> list[dict[str, Any]]:
    params: dict[str, str] = {}
    if order_no:
        params["order_key"] = f"eq.{normalize_order_number(order_no)}"
    if entity_key:
        params["entity_key"] = f"eq.{entity_key}"
    return supabase.select(
        "tna_history",
        params=params,
        order="created_at.desc",
        limit=200,
    )


def task_summary() -> dict[str, Any]:
    rows = list_tasks()
    pending = [row for row in rows if row.get("status") == "Pending"]
    return {
        "total": len(rows),
        "pending": len(pending),
        "completed": len(rows) - len(pending),
        "overdue": len(
            [row for row in pending if row["is_overdue"]]
        ),
        "today": date.today().isoformat(),
    }
