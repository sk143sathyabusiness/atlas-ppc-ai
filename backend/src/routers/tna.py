import io

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from openpyxl import load_workbook
from starlette.concurrency import run_in_threadpool

from .. import settings
from ..auth import require_write_access
from ..schemas import CommitmentIn, TaskComplete, TaskCreate
from ..services import tna, tna_workspace
from ..services.normalise import normalize_text, to_iso_date

router = APIRouter(prefix="/tna", tags=["tna"])


@router.get("/summary")
def summary() -> dict:
    return tna.task_summary()


@router.get("/workspace")
def workspace(
    category: str | None = None,
    status_group: str | None = None,
    search: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=200, ge=1, le=1000),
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
    total = len(rows)
    size = min(page_size, max(settings.MAX_PAGE_SIZE, 1))
    start = (page - 1) * size
    summary = tna_workspace.workspace_summary(rows)
    return {
        "items": rows[start : start + size],
        "total": total,
        "page": page,
        "page_size": size,
        "pages": max(1, (total + size - 1) // size),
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


# Header names the Streamlit import accepts for per-process revisions.
_IMPORT_ALIASES = {
    "order_no": ("order no", "order number", "po no", "order"),
    "design_no": ("design no", "design", "card no", "colour", "color"),
    "revised": ("revised commitment", "revised committed date", "new commitment",
                "commitment date", "committed date", "revised date"),
    "feedback": ("feedback", "remarks", "comment", "reason"),
}


def _match_import_header(header: list[str]) -> dict[str, int]:
    normalised = [normalize_text(cell) for cell in header]
    mapping: dict[str, int] = {}
    for field, aliases in _IMPORT_ALIASES.items():
        for alias in aliases:
            target = normalize_text(alias)
            if target in normalised:
                mapping[field] = normalised.index(target)
                break
    return mapping


def _parse_revision_workbook(data: bytes) -> tuple[list[dict], int]:
    workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    sheet = workbook.active
    rows = list(sheet.iter_rows(values_only=True))
    workbook.close()

    header_index = None
    mapping: dict[str, int] = {}
    for index, row in enumerate(rows[:30]):
        candidate = _match_import_header([str(cell or "") for cell in row])
        if "order_no" in candidate and "revised" in candidate:
            header_index = index
            mapping = candidate
            break
    if header_index is None:
        raise HTTPException(
            status_code=422,
            detail=(
                "Could not find an Order No column next to a Revised Commitment "
                "column in the first 30 rows."
            ),
        )

    parsed: list[dict] = []
    skipped = 0
    for row in rows[header_index + 1:]:
        if not row or all(cell in (None, "") for cell in row):
            continue
        def cell(field: str):
            position = mapping.get(field)
            if position is None or position >= len(row):
                return None
            return row[position]

        order_no = str(cell("order_no") or "").strip()
        revised = to_iso_date(cell("revised"))
        if not order_no or not revised:
            skipped += 1
            continue
        parsed.append(
            {
                "order_no": order_no,
                "design_no": str(cell("design_no") or "").strip(),
                "revised": revised,
                "feedback": str(cell("feedback") or "").strip(),
            }
        )
        if len(parsed) >= 1000:
            break
    return parsed, skipped


@router.post("/commitments/import")
async def import_commitments(
    file: UploadFile = File(...),
    process: str = Form(...),
    _actor: str = Depends(require_write_access),
) -> dict:
    """Load a process's revised-commitment sheet into tna_commitments."""
    from datetime import date as _date

    name = file.filename or "revisions.xlsx"
    if not name.lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(status_code=415, detail="Upload an .xlsx workbook.")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")

    parsed, skipped = await run_in_threadpool(_parse_revision_workbook, data)
    if not parsed:
        return {"imported": 0, "skipped": skipped, "process": process}

    target_process = process.strip() or "PPC"
    imported = 0
    for row in parsed:
        tna.save_commitment(
            CommitmentIn(
                order_no=row["order_no"],
                design_no=row["design_no"],
                process=target_process,
                revised_commitment=_date.fromisoformat(row["revised"]),
                feedback=row["feedback"],
                updated_by_process=target_process,
            )
        )
        imported += 1
    return {"imported": imported, "skipped": skipped, "process": target_process}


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
