from fastapi import APIRouter, Depends, HTTPException, Query

from ..auth import require_write_access
from ..schemas import CommitmentIn, TaskComplete, TaskCreate
from ..services import tna, tna_workspace

router = APIRouter(prefix="/tna", tags=["tna"])


@router.get("/summary")
def summary() -> dict:
    return tna.task_summary()


@router.get("/workspace")
def workspace(
    category: str | None = None,
    status_group: str | None = None,
    search: str | None = None,
) -> dict:
    """TNA workspace rows with the Streamlit app's status, group and ageing."""
    rows = tna_workspace.build_workspace()
    if category:
        wanted = category.strip().upper()
        rows = [row for row in rows if row["category"].upper() == wanted]
    if status_group:
        wanted_group = status_group.strip().lower()
        rows = [row for row in rows if row["status_group"].lower() == wanted_group]
    if search:
        needle = search.strip().lower()
        rows = [
            row
            for row in rows
            if needle
            in " ".join(
                [row["order_no"], row["design_no"], row["buyer"], row["owner"], row["process"]]
            ).lower()
        ]
    summary = tna_workspace.workspace_summary()
    return {
        "items": rows,
        "total": len(rows),
        "categories": tna_workspace.CATEGORIES,
        "status_groups": tna_workspace.STATUS_GROUPS,
        "counts": summary["counts"],
        "by_category": summary["by_category"],
        "generated_at": summary["generated_at"],
    }


@router.get("/tasks")
def tasks(
    process: str | None = None,
    status: str | None = None,
) -> list[dict]:
    return tna.list_tasks(process=process, status=status)


@router.post("/tasks")
def create_task(payload: TaskCreate, actor: str = Depends(require_write_access)) -> dict:
    if actor not in ("local", "api-key"):
        payload = payload.model_copy(update={"created_by_process": actor})
    return tna.create_task(payload)


@router.post("/tasks/{task_id}/complete")
def complete_task(
    task_id: str,
    payload: TaskComplete,
    actor: str = Depends(require_write_access),
) -> dict:
    if actor not in ("local", "api-key"):
        payload = payload.model_copy(update={"completed_by_process": actor})
    try:
        return tna.complete_task(task_id, payload)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/commitments")
def commitments(order_no: str | None = None) -> list[dict]:
    return tna.list_commitments(order_no)


@router.post("/commitments")
def save_commitment(payload: CommitmentIn, actor: str = Depends(require_write_access)) -> dict:
    if actor not in ("local", "api-key"):
        payload = payload.model_copy(update={"updated_by_process": actor})
    return tna.save_commitment(payload)


@router.get("/history")
def history(
    order_no: str | None = Query(default=None),
    entity_key: str | None = Query(default=None),
) -> list[dict]:
    return tna.list_history(order_no, entity_key)
