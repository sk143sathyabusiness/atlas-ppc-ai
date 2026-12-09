from fastapi import APIRouter, Depends, HTTPException, Query

from ..auth import require_write_access
from ..schemas import CommitmentIn, TaskComplete, TaskCreate
from ..services import tna

router = APIRouter(prefix="/tna", tags=["tna"])


@router.get("/summary")
def summary() -> dict:
    return tna.task_summary()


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
