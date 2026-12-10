from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from .. import settings, supabase
from ..auth import require_write_access
from ..schemas import UploadBatchIn, UploadBeginIn, UploadFinishIn
from ..services.ingest import (
    VALID_SOURCES,
    append_batch,
    begin_upload,
    finish_upload,
    ingest_workbook,
    preview_workbook,
    source_from_filename,
)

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
                "Yarn, YD, Greige, FDFP, Factory Plan or Meeting in the file name."
            ),
        )
    if not name.lower().endswith((".xlsx", ".xlsm", ".xlsb")):
        raise HTTPException(
            status_code=415,
            detail="Only .xlsx, .xlsm and .xlsb workbooks can be uploaded. Export .xls files first.",
        )
    size = getattr(file, "size", None)
    if size is not None and size > settings.MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=(
                f"Workbook is {size / 1024 / 1024:.1f} MB; uploads are capped at "
                f"{settings.MAX_UPLOAD_BYTES // (1024 * 1024)} MB. Save it as .xlsb or "
                "split it, then try again."
            ),
        )
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    if len(data) > settings.MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=(
                f"Workbook is {len(data) / 1024 / 1024:.1f} MB; uploads are capped at "
                f"{settings.MAX_UPLOAD_BYTES // (1024 * 1024)} MB. Save it as .xlsb or "
                "split it, then try again."
            ),
        )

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
    except Exception as error:  # corrupt workbook, parser edge cases
        raise HTTPException(
            status_code=400,
            detail=(
                "Could not read this workbook. Make sure it is a valid "
                ".xlsx/.xlsm file (re-export it from Excel and try again)."
            ),
        ) from error


@router.post("/preview")
async def upload_preview(
    file: UploadFile = File(...),
    source: str | None = Form(default=None),
    sheet: str | None = Form(default=None),
    header_row: int | None = Form(default=None),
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
                "Yarn, YD, Greige, FDFP, Factory Plan or Meeting in the file name."
            ),
        )
    if not name.lower().endswith((".xlsx", ".xlsm", ".xlsb")):
        raise HTTPException(status_code=415, detail="Only .xlsx, .xlsm and .xlsb workbooks are supported.")
    size = getattr(file, "size", None)
    if size is not None and size > settings.MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=(
                f"Workbook is {size / 1024 / 1024:.1f} MB; uploads are capped at "
                f"{settings.MAX_UPLOAD_BYTES // (1024 * 1024)} MB. Save it as .xlsb or "
                "split it, then try again."
            ),
        )
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    if len(data) > settings.MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=(
                f"Workbook is {len(data) / 1024 / 1024:.1f} MB; uploads are capped at "
                f"{settings.MAX_UPLOAD_BYTES // (1024 * 1024)} MB. Save it as .xlsb or "
                "split it, then try again."
            ),
        )
    try:
        return await run_in_threadpool(
            preview_workbook,
            data,
            file_name=name,
            source=resolved,
            sheet=sheet or None,
            header_row=header_row,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:  # corrupt workbook, parser edge cases
        raise HTTPException(
            status_code=400,
            detail=(
                "Could not read this workbook. Make sure it is a valid "
                ".xlsx/.xlsm file (re-export it from Excel and try again)."
            ),
        ) from error


@router.post("/begin")
def begin(payload: UploadBeginIn, _actor: str = Depends(require_write_access)) -> dict:
    detected = payload.source.strip()
    resolved = "master" if detected.lower() == "master" else detected.upper()
    if resolved not in VALID_SOURCES:
        raise HTTPException(status_code=422, detail=f"Unknown source '{detected}'.")
    try:
        return begin_upload(payload.file_name, resolved, payload.replace)
    except Exception as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@router.post("/batch")
def batch(payload: UploadBatchIn, _actor: str = Depends(require_write_access)) -> dict:
    try:
        return append_batch(
            payload.upload_id, payload.header, payload.rows, payload.offset
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@router.post("/finish")
def finish(payload: UploadFinishIn, _actor: str = Depends(require_write_access)) -> dict:
    try:
        return finish_upload(
            payload.upload_id,
            rows=payload.rows,
            skipped=payload.skipped,
            failed=payload.failed,
            error=payload.error,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
