from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from .. import supabase
from ..auth import require_write_access
from ..services.ingest import VALID_SOURCES, ingest_workbook, source_from_filename

router = APIRouter(prefix="/uploads", tags=["uploads"])


@router.get("")
def list_uploads() -> list[dict]:
    return supabase.select(
        "upload_batches",
        order="created_at.desc",
        limit=50,
    )


@router.post("/excel")
async def upload_excel(
    file: UploadFile = File(...),
    source: str | None = Form(default=None),
    sheet: str | None = Form(default=None),
    header_row: int | None = Form(default=None),
    replace: bool = Form(default=True),
    _actor: str = Depends(require_write_access),
) -> dict:
    name = file.filename or "upload.xlsx"
    detected = (source or "").strip() or source_from_filename(Path(name))
    resolved = "master" if detected.lower() == "master" else detected.upper()
    if resolved not in VALID_SOURCES:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Could not tell which workbook '{name}' is. Include the word "
                "Yarn, YD, Greige, FDFP or Meeting in the file name."
            ),
        )
    if not name.lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(
            status_code=415,
            detail="Only .xlsx and .xlsm workbooks can be uploaded. Export .xls files first.",
        )
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")

    try:
        return await run_in_threadpool(
            ingest_workbook,
            data,
            file_name=name,
            source=resolved,
            sheet=sheet or None,
            header_row=header_row,
            replace=replace,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
