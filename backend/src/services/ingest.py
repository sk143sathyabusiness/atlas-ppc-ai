"""Normalise Excel status files and load them into Supabase.

Pure Python (openpyxl) so the same reader works in a container and in a
Cloudflare Python Worker. Large workbooks should use scripts/ingest_excel.py
locally; the HTTP upload path is intended for small daily updates.
"""

import io
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from openpyxl import load_workbook

from .. import supabase
from .analytics import clear_cache
from .normalise import (
    classify_processes,
    iso_week,
    is_blank,
    normalize_order_number,
    normalize_text,
    order_payload,
    to_iso_date,
    to_number,
)

CHUNK = 500

# field -> accepted header spellings (compared after normalize_text)
ALIASES: dict[str, list[str]] = {
    "order_no": ["ORDER NO", "ORDER NO.", "ORDER NUMBER", "PO NO", "PO NO.",
                 "WORK ORDER NUMBER", "WORK ORDER NO", "ORDER"],
    "design_no": ["DESIGN NO", "DESIGN NO.", "DESIGN", "CARD NO", "DESIGN NUMBER"],
    "buyer": ["BUYER", "BUYER NAME", "BUYER NO", "CUSTOMER", "CUSTOMER NAME"],
    "product": ["PRODUCT", "DESCRIPTION", "DETAILS", "QUALITY", "DESIGN NAME"],
    "size": ["SIZE", "FAB SIZE", "WIDTH"],
    "colour": ["COLOUR", "COLOR", "FABRIC DYEING COLOR", "FABRIC PRINT COLOR",
               "FABRIC COLOR"],
    "po_qty": ["PO QTY", "PO QTY.", "ORDER QTY", "ORDER QUANTITY", "QTY",
               "TOTAL QTY"],
    "shipped_qty": ["SHIPPED QTY", "SHIP QTY", "DELIVERY QTY", "EX QTY",
                    "DELIVERED QTY"],
    "ex_factory": ["EX FACTORY", "EX-FACTORY", "EXFACTORY", "EX FTY",
                   "DELIVERY DATE", "SHIP DATE", "EX FACTORY DATE"],
    "pp_meeting_date": ["PP MEETING DATE", "PP DATE", "PP MEETING"],
    "process_raw": ["PROCESS", "PROCESS NAME", "STAGE", "DEPARTMENT"],
    "order_qty": ["ORDER QTY", "ORDER QUANTITY", "PO QTY", "TOTAL QTY", "QTY"],
    "received_qty": ["RECEIVED QTY", "RECEIVE QTY", "IN QTY", "RECEIVED"],
    "issue_qty": ["ISSUE QTY", "ISSUED QTY", "ISSUE", "ISSUED"],
    "delivered_qty": ["DELIVERED QTY", "DELIVERY QTY", "DONE QTY", "OUT QTY",
                      "COMPLETED QTY", "DELIVERED"],
    "balance_qty": ["BALANCE QTY", "BALANCE", "PENDING QTY", "BAL QTY"],
    "commitment_date": ["COMMITMENT DATE", "COMMITMENT", "PP COMMITMENT",
                        "REVISED COMMITMENT", "TARGET DATE", "DUE DATE"],
    "actual_date": ["ACTUAL DATE", "DELIVERY DATE", "COMPLETED DATE",
                    "DONE DATE", "ACTUAL"],
    "status": ["STATUS", "REMARKS", "STAGE STATUS", "PROCESS STATUS"],
    "process_name": ["PROCESS", "PROCESS NAME", "STAGE", "DEPARTMENT"],
}

SOURCE_DEFAULTS: dict[str, dict[str, Any]] = {
    "master": {"sheet": None, "header_row": 2},
    "YARN": {"sheet": "Yarn", "header_row": 1},
    "YD": {"sheet": "YD", "header_row": 2},
    "YD_WVG": {"sheet": "YD-Wvg ", "header_row": 2},
    "GREIGE": {"sheet": "CURRENT ORDERS", "header_row": 5},
    "FDFP": {"sheet": "FDFP", "header_row": 1},
}

VALID_SOURCES = tuple(SOURCE_DEFAULTS)

# The daily "YD fabrics status" workbook carries three stage sheets. Uploading
# it as a single source would silently drop yarn and weaving progress.
MULTI_SHEET_SOURCES: dict[str, tuple[str, ...]] = {
    "YD": ("YARN", "YD", "YD_WVG"),
}


def _match_sheet(sheet_names: list[str], wanted: str | None) -> str | None:
    """Resolve a configured sheet name, ignoring case and stray spaces."""
    if not wanted:
        return None
    target = wanted.strip().lower()
    for name in sheet_names:
        if name.strip().lower() == target:
            return name
    return None


def _clean(value: Any) -> str:
    if is_blank(value):
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()[:500]


def _column_map(headers: Iterable[Any]) -> dict[str, int]:
    normalized = [normalize_text(header) for header in headers]
    mapping: dict[str, int] = {}
    for field, names in ALIASES.items():
        for alias in names:
            target = normalize_text(alias)
            if target in normalized:
                mapping[field] = normalized.index(target)
                break
    return mapping


def _row_value(row: tuple[Any, ...], mapping: dict[str, int], field: str) -> Any:
    index = mapping.get(field)
    if index is None or index >= len(row):
        return None
    return row[index]


def _detect_master_sheet(workbook) -> str:
    required = {normalize_text(name) for name in ("ORDER NO", "PO QTY", "EX FACTORY", "PROCESS")}
    for sheet in workbook.worksheets:
        header = next(sheet.iter_rows(min_row=2, max_row=2, values_only=True), ())
        if required.issubset({normalize_text(cell) for cell in header}):
            return sheet.title
    return workbook.sheetnames[0]


def _detect_header_row(rows: list[tuple[Any, ...]], source: str) -> int | None:
    """Find the real header row instead of trusting a fixed workbook layout."""
    order_keys = {normalize_text(name) for name in ALIASES["order_no"]}
    design_keys = {normalize_text(name) for name in ALIASES["design_no"]}
    qty_keys = {
        normalize_text(name)
        for field in ("po_qty", "order_qty", "delivered_qty")
        for name in ALIASES[field]
    }
    buyer_keys = {normalize_text(name) for name in ALIASES["buyer"]}
    for index, row in enumerate(rows[:15], start=1):
        cells = {normalize_text(cell) for cell in row if not is_blank(cell)}
        has_key = bool(cells & (order_keys | design_keys))
        has_measure = bool(cells & qty_keys)
        has_buyer = bool(cells & buyer_keys)
        if has_key and (has_measure or has_buyer):
            return index
    return None


def _read_rows(
    data: bytes,
    *,
    source: str,
    sheet: str | None,
    header_row: int | None,
) -> tuple[list[Any], list[tuple[Any, ...]]]:
    workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        matched = _match_sheet(workbook.sheetnames, sheet)
        if matched:
            worksheet = workbook[matched]
        elif source == "master":
            worksheet = workbook[_detect_master_sheet(workbook)]
        else:
            worksheet = workbook[workbook.sheetnames[0]]
        rows = list(worksheet.iter_rows(values_only=True))
        detected = _detect_header_row(rows, source) if header_row is None else int(header_row)
        header_index = max(detected or SOURCE_DEFAULTS[source]["header_row"], 1)
    finally:
        workbook.close()
    if not rows:
        return [], []
    header = rows[header_index - 1]
    return list(header), rows[header_index:]


def normalize_rows(
    header: list[Any],
    rows: Iterable[tuple[Any, ...]],
    *,
    source: str,
) -> tuple[list[dict[str, Any]], int]:
    mapping = _column_map(header)
    if "order_no" not in mapping and "design_no" not in mapping:
        raise ValueError(
            "Could not find an order/design column. Check the sheet name and header row."
        )
    records: list[dict[str, Any]] = []
    skipped = 0
    extra_columns = {
        index: str(name).strip()
        for index, name in enumerate(header)
        if str(name or "").strip()
    }
    mapped_indexes = set(mapping.values())

    for row in rows:
        order_no = _clean(_row_value(row, mapping, "order_no"))
        design_no = _clean(_row_value(row, mapping, "design_no"))
        if not order_no and not design_no:
            skipped += 1
            continue
        if all(is_blank(cell) for cell in row):
            skipped += 1
            continue

        extra = {
            name: _clean(row[index])
            for index, name in extra_columns.items()
            if index not in mapped_indexes and index < len(row) and not is_blank(row[index])
        }
        payload = order_payload(extra)

        if source == "master":
            process_raw = _clean(_row_value(row, mapping, "process_raw"))
            ex_factory = to_iso_date(_row_value(row, mapping, "ex_factory"))
            po_qty = to_number(_row_value(row, mapping, "po_qty"))
            shipped = to_number(_row_value(row, mapping, "shipped_qty"))
            if shipped > po_qty and po_qty:
                shipped = po_qty
            records.append(
                {
                    "order_no": order_no,
                    "order_key": normalize_order_number(order_no),
                    "design_no": design_no,
                    "design_key": normalize_text(design_no),
                    "buyer": _clean(_row_value(row, mapping, "buyer")),
                    "product": _clean(_row_value(row, mapping, "product")),
                    "size": _clean(_row_value(row, mapping, "size")),
                    "colour": _clean(_row_value(row, mapping, "colour")),
                    "po_qty": po_qty,
                    "shipped_qty": shipped,
                    "ex_factory": ex_factory,
                    "pp_meeting_date": to_iso_date(
                        _row_value(row, mapping, "pp_meeting_date")
                    ),
                    "process_raw": process_raw,
                    "processes": classify_processes(process_raw),
                    "delivery_week": iso_week(ex_factory),
                    "payload": payload,
                }
            )
            continue

        ordered = to_number(_row_value(row, mapping, "order_qty"))
        delivered = to_number(_row_value(row, mapping, "delivered_qty"))
        balance = to_number(_row_value(row, mapping, "balance_qty"))
        if not balance and ordered:
            balance = max(ordered - delivered, 0)
        records.append(
            {
                "source": source,
                "order_no": order_no,
                "order_key": normalize_order_number(order_no),
                "design_no": design_no,
                "design_key": normalize_text(design_no),
                "buyer": _clean(_row_value(row, mapping, "buyer")),
                "product": _clean(_row_value(row, mapping, "product")),
                "size": _clean(_row_value(row, mapping, "size")),
                "colour": _clean(_row_value(row, mapping, "colour")),
                "process_name": _clean(_row_value(row, mapping, "process_name")),
                "order_qty": ordered,
                "received_qty": to_number(_row_value(row, mapping, "received_qty")),
                "issue_qty": to_number(_row_value(row, mapping, "issue_qty")),
                "delivered_qty": delivered,
                "balance_qty": balance,
                "commitment_date": to_iso_date(
                    _row_value(row, mapping, "commitment_date")
                ),
                "actual_date": to_iso_date(_row_value(row, mapping, "actual_date")),
                "status": _clean(_row_value(row, mapping, "status")),
                "payload": payload,
            }
        )
    return records, skipped


def _insert_records(table: str, records: list[dict[str, Any]], batch_id: str) -> None:
    for start in range(0, len(records), CHUNK):
        chunk = [
            {**record, "upload_batch_id": batch_id}
            for record in records[start:start + CHUNK]
        ]
        supabase.insert(table, chunk)


def ingest_rows(
    header: list[Any],
    rows: list[tuple[Any, ...]],
    *,
    file_name: str,
    source: str,
    replace: bool = True,
) -> dict[str, Any]:
    if source not in VALID_SOURCES:
        raise ValueError(f"Unknown source '{source}'. Expected one of {VALID_SOURCES}.")

    records, skipped = normalize_rows(header, rows, source=source)
    batch = supabase.insert(
        "upload_batches",
        {
            "file_name": file_name[:300],
            "source": source,
            "status": "processing",
        },
        returning=True,
    )[0]
    batch_id = batch["id"]

    table = "fact_master" if source == "master" else "fact_process"
    try:
        if replace:
            if source == "master":
                supabase.delete("fact_master", params={"id": "gt.0"})
            else:
                supabase.delete("fact_process", params={"source": f"eq.{source}"})
        _insert_records(table, records, batch_id)
        supabase.update(
            "upload_batches",
            {
                "status": "completed",
                "row_counts": {source: len(records)},
                "completed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            },
            params={"id": f"eq.{batch_id}"},
            returning=False,
        )
    except Exception as error:
        supabase.update(
            "upload_batches",
            {"status": "failed", "error": str(error)[:1000]},
            params={"id": f"eq.{batch_id}"},
            returning=False,
        )
        raise
    finally:
        clear_cache()

    return {
        "upload_id": batch_id,
        "file_name": file_name,
        "source": source,
        "rows": len(records),
        "skipped": skipped,
        "status": "completed",
    }


def begin_upload(file_name: str, source: str, replace: bool = True) -> dict[str, Any]:
    if source not in VALID_SOURCES:
        raise ValueError(f"Unknown source '{source}'. Expected one of {VALID_SOURCES}.")
    batch = supabase.insert(
        "upload_batches",
        {
            "file_name": file_name[:300],
            "source": source,
            "status": "processing",
        },
        returning=True,
    )[0]
    if replace:
        if source == "master":
            supabase.delete("fact_master", params={"id": "gt.0"})
        else:
            supabase.delete("fact_process", params={"source": f"eq.{source}"})
    return batch


def append_batch(
    upload_id: str,
    header: list[Any],
    rows: list[list[Any]],
    offset: int = 0,
) -> dict[str, Any]:
    batches = supabase.select(
        "upload_batches",
        columns="id,source,status",
        params={"id": f"eq.{upload_id}"},
        limit=1,
    )
    if not batches:
        raise ValueError("Upload batch not found.")
    batch = batches[0]
    if batch.get("status") != "processing":
        raise ValueError("Upload batch is not accepting more rows.")
    records, skipped = normalize_rows(header, rows, source=batch["source"])
    table = "fact_master" if batch["source"] == "master" else "fact_process"
    _insert_records(table, records, upload_id)
    return {"rows": len(records), "skipped": skipped, "offset": offset}


def finish_upload(
    upload_id: str,
    rows: int = 0,
    skipped: int = 0,
    failed: bool = False,
    error: str = "",
) -> dict[str, Any]:
    batches = supabase.select(
        "upload_batches",
        columns="id,source,status,file_name",
        params={"id": f"eq.{upload_id}"},
        limit=1,
    )
    if not batches:
        raise ValueError("Upload batch not found.")
    batch = batches[0]
    values: dict[str, Any]
    if failed:
        values = {"status": "failed", "error": error[:1000]}
    else:
        values = {
            "status": "completed",
            "row_counts": {batch["source"]: rows},
            "completed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
    supabase.update(
        "upload_batches", values, params={"id": f"eq.{upload_id}"}, returning=False
    )
    clear_cache()
    return {
        "upload_id": upload_id,
        "file_name": batch.get("file_name") or "",
        "source": batch["source"],
        "rows": rows,
        "skipped": skipped,
        "status": "failed" if failed else "completed",
    }


def preview_workbook(
    data: bytes,
    *,
    file_name: str,
    source: str,
    sheet: str | None = None,
    header_row: int | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """Parse a sample of a workbook without writing anything to the database."""
    if source not in VALID_SOURCES:
        raise ValueError(f"Unknown source '{source}'. Expected one of {VALID_SOURCES}.")
    defaults = SOURCE_DEFAULTS[source]
    header, rows = _read_rows(
        data,
        source=source,
        sheet=sheet if sheet is not None else defaults["sheet"],
        header_row=header_row,
    )
    sample, skipped = normalize_rows(header, rows[:limit], source=source)
    return {
        "file_name": file_name,
        "source": source,
        "header": [str(value or "") for value in header],
        "columns": list(sample[0].keys()) if sample else [],
        "rows": sample,
        "total_rows": len(rows),
        "skipped": skipped,
        "truncated": len(rows) > limit,
    }


def ingest_bytes(
    data: bytes,
    *,
    file_name: str,
    source: str,
    sheet: str | None = None,
    header_row: int | None = None,
    replace: bool = True,
) -> dict[str, Any]:
    defaults = SOURCE_DEFAULTS[source]
    header, rows = _read_rows(
        data,
        source=source,
        sheet=sheet if sheet is not None else defaults["sheet"],
        header_row=header_row,
    )
    return ingest_rows(
        header,
        rows,
        file_name=file_name,
        source=source,
        replace=replace,
    )


def ingest_workbook(
    data: bytes,
    *,
    file_name: str,
    source: str,
    sheet: str | None = None,
    header_row: int | None = None,
    replace: bool = True,
) -> dict[str, Any]:
    """Ingest one upload, expanding workbooks that carry several stages.

    Only the filename-detected YD workbook is expanded. An explicit sheet or
    header row means the caller is targeting one sheet, so it is left alone.
    Sheets that are absent from the workbook are skipped instead of falling
    back to the first sheet and duplicating rows.
    """
    if source not in MULTI_SHEET_SOURCES or sheet is not None or header_row is not None:
        return ingest_bytes(
            data,
            file_name=file_name,
            source=source,
            sheet=sheet,
            header_row=header_row,
            replace=replace,
        )

    workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        sheet_names = list(workbook.sheetnames)
    finally:
        workbook.close()

    parts: list[dict[str, Any]] = []
    for part_source in MULTI_SHEET_SOURCES[source]:
        wanted = SOURCE_DEFAULTS[part_source]["sheet"]
        matched = _match_sheet(sheet_names, wanted)
        if not matched:
            continue
        parts.append(
            ingest_bytes(
                data,
                file_name=file_name,
                source=part_source,
                sheet=matched,
                replace=replace,
            )
        )

    if not parts:
        raise ValueError(
            f"'{file_name}' has no Yarn, YD or YD-Wvg sheet to ingest."
        )

    return {
        "upload_id": parts[0]["upload_id"],
        "file_name": file_name,
        "source": source,
        "rows": sum(part["rows"] for part in parts),
        "skipped": sum(part["skipped"] for part in parts),
        "status": "completed",
        "sources": [
            {
                "source": part["source"],
                "rows": part["rows"],
                "skipped": part["skipped"],
            }
            for part in parts
        ],
    }


def source_from_filename(path: Path) -> str:
    """Canonical source from the workbook name, or an empty string."""
    name = path.name.lower()
    if "over all" in name or "overall" in name or "meeting" in name:
        return "master"
    if "fdfp" in name or "dyeing" in name or "printing" in name:
        return "FDFP"
    if "greige" in name or "grey" in name:
        return "GREIGE"
    if "wvg" in name or "weav" in name:
        return "YD_WVG"
    if "yd" in name or "yarn dye" in name:
        return "YD"
    if "yarn" in name:
        return "YARN"
    return ""
