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

from .. import settings, supabase
from .analytics import clear_cache
from .fact_cache import invalidate as invalidate_fact_cache
from .fact_cache import rewarm_master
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
                 "PO", "WORK ORDER NUMBER", "WORK ORDER NO", "ORDER"],
    "design_no": ["DESIGN NO", "DESIGN NO.", "DESIGN", "CARD NO", "DESIGN NUMBER"],
    "buyer": ["BUYER", "BUYER NAME", "BUYER NO", "CUSTOMER", "CUSTOMER NAME"],
    "product": ["PRODUCT", "DESCRIPTION", "DETAILS", "QUALITY", "DESIGN NAME", "ARTICLE"],
    "size": ["SIZE", "FAB SIZE", "WIDTH", "PRODUCT SIZE"],
    "colour": ["COLOUR", "COLOR", "FABRIC DYEING COLOR", "FABRIC PRINT COLOR",
               "FABRIC COLOR", "MATERIAL COLOUR"],
    "po_qty": ["PO QTY", "PO QTY.", "ORDER QTY", "ORDER QUANTITY", "QTY",
               "TOTAL QTY"],
    "shipped_qty": ["SHIPPED QTY", "SHIP QTY", "DELIVERY QTY", "EX QTY",
                    "DELIVERED QTY"],
    "ex_factory": ["EX FACTORY", "EX-FACTORY", "EXFACTORY", "EX FTY",
                   "DELIVERY DATE", "SHIP DATE", "EX FACTORY DATE"],
    "pp_meeting_date": ["PP MEETING DATE", "PP DATE", "PP MEETING"],
    "process_raw": ["PROCESS", "PROCESS NAME", "STAGE", "DEPARTMENT"],
    "order_qty": ["ORDER QTY", "ORDER QUANTITY", "PO QTY", "QNTY IN MTRS",
                  "GREIGE ORDER QTY", "MATERIAL ORDER QTY IN MTS",
                  "PRODUCT ORDER QTY", "QNTY IN PCS", "TOTAL QTY", "QTY"],
    "received_qty": ["RECEIVED QTY", "RECEIVE QTY", "IN QTY", "RECEIVED",
                     "REC KGS/BUN", "DYED & PRINT FABRIC RECEIVED QNTY"],
    "issue_qty": ["ISSUE QTY", "ISSUED QTY", "ISSUE", "ISSUED", "PROCESS ISSUED"],
    "delivered_qty": ["DELIVERED QTY", "DELIVERY QTY", "DONE QTY", "OUT QTY",
                      "COMPLETED QTY", "DELIVERED", "DYED & PRINT FABRIC RECEIVED QNTY",
                      "REC KGS/BUN", "ACTUAL WASHING DEL MTR"],
    "balance_qty": ["BALANCE TO RECEIVE", "BAL TO REC BUN/KGS", "BALANCE QTY",
                    "BALANCE", "PENDING QTY", "BAL QTY"],
    "commitment_date": ["COMMITMENT DATE", "PP MEETING COMMITMENT DATE",
                        "COMMITMENT", "PP COMMITMENT", "REVISED COMMITMENT",
                        "PPC DATE", "COMIT DATE", "YARN COMMITMENT",
                        "TARGET DATE", "DUE DATE"],
    "actual_date": ["ACTUAL DATE", "DYED & PRINT FABRIC RECEIVED DATE",
                    "DYED YARN RECEIVED DATE", "FABRIC RECEIVED DATE",
                    "RECD DATE", "COMPLETION DATE", "DELIVERY DATE",
                    "COMPLETED DATE", "DONE DATE", "ACTUAL"],
    "status": ["FDFP STATUS", "STATUS", "WH STATUS", "GREY STATUS",
               "WEAVING STATUS", "STAGE STATUS", "PROCESS STATUS", "REMARKS"],
    "process_name": ["PROCESS", "PROCESS FLOW", "PROCESS NAME", "STAGE", "DEPARTMENT"],
}

SOURCE_DEFAULTS: dict[str, dict[str, Any]] = {
    "master": {"sheet": None, "header_row": 2},
    "YARN": {"sheet": "Yarn", "header_row": 1},
    "YD": {"sheet": "YD", "header_row": 2},
    "YD_WVG": {"sheet": "YD-Wvg ", "header_row": 2},
    "GREIGE": {"sheet": "CURRENT ORDERS", "header_row": 5},
    "FDFP": {"sheet": "FDFP", "header_row": 1},
    "FACTORY_PLAN": {"sheet": None, "header_row": 2},
}

VALID_SOURCES = tuple(SOURCE_DEFAULTS)

# The daily "YD fabrics status" workbook carries three stage sheets. Uploading
# it as a single source would silently drop yarn and weaving progress.
MULTI_SHEET_SOURCES: dict[str, tuple[str, ...]] = {
    "YD": ("YARN", "YD", "YD_WVG"),
}

# Additional sub-sheets inside FDFP STATUS.xlsx and YD Fabrics Status.xlsx
# that are appended under the parent stage source with payload._sheet set.
EXTRA_STAGE_SHEETS: dict[str, list[tuple[str, str]]] = {
    "FDFP": [
        ("FDFP", "YD-FDFP"),
        ("FDFP", "Washing"),
        ("FDFP", "GADA"),
        ("FDFP", "OCR"),
    ],
    "YD": [
        ("YD_WVG", "short"),
        ("YD_WVG", "Shortage"),
        ("YD_WVG", "Tough"),
    ],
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
    # The overall/meeting master workbook puts its header on row 2 today,
    # but title rows drift: scan the first rows of every sheet for the
    # master signature instead of trusting one fixed row.
    required = {normalize_text(name) for name in ("ORDER NO", "PO QTY", "EX FACTORY", "PROCESS")}
    for sheet in workbook.worksheets:
        for header in sheet.iter_rows(min_row=1, max_row=10, values_only=True):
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


FACTORY_PLAN_HEADER = [
    "unit",
    "line",
    "plan_date",
    "yd_status",
    "fdfp_status",
    "trims_status",
    "buyer",
    "order_no",
    "design_no",
    "product",
    "size",
    "colour",
    "qty",
    "sam",
    "operators",
    "prod_per_operator",
    "target_qty",
    "remarks",
]


def _open_workbook(data: bytes):
    """Open an .xlsx/.xlsm workbook, reporting unreadable files as ValueError."""
    try:
        return load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:
        raise ValueError(
            "Could not read this workbook. Make sure it is a valid "
            ".xlsx/.xlsm file (re-export it from Excel and try again)."
        ) from exc


def _xlsb_sheets(data: bytes) -> dict[str, list[tuple[Any, ...]]]:
    try:
        from pyxlsb import open_workbook as open_xlsb
    except ImportError as exc:
        raise ValueError(
            "pyxlsb is required on the server to parse .xlsb files. "
            "Install it with: pip install pyxlsb"
        ) from exc
    try:
        sheets: dict[str, list[tuple[Any, ...]]] = {}
        with open_xlsb(io.BytesIO(data)) as wb:
            for name in wb.sheets:
                with wb.get_sheet(name) as ws:
                    sheets[name] = [tuple(cell.v for cell in row) for row in ws.rows()]
        return sheets
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(
            "Could not read this workbook. Make sure it is a valid "
            ".xlsb file (re-export it from Excel and try again)."
        ) from exc


def _read_all_sheets(data: bytes, file_name: str = "") -> dict[str, list[tuple[Any, ...]]]:
    """Read every sheet from an .xlsx/.xlsm or .xlsb workbook."""
    if file_name.lower().endswith(".xlsb"):
        return _xlsb_sheets(data)
    wb = _open_workbook(data)
    try:
        return {name: list(wb[name].iter_rows(values_only=True)) for name in wb.sheetnames}
    finally:
        wb.close()


def _workbook_sheet_names(data: bytes, file_name: str = "") -> list[str]:
    """Sheet names without materialising every row of every sheet."""
    if file_name.lower().endswith(".xlsb"):
        return list(_xlsb_sheets(data))
    wb = _open_workbook(data)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()


def _flatten_factory_plan_sheets(
    sheets: dict[str, list[tuple[Any, ...]]],
    only_sheet: str | None = None,
) -> tuple[list[str], list[tuple[Any, ...]]]:
    """Flatten multi-line side-by-side unit sheets and flat plan sheets."""
    out_rows: list[tuple[Any, ...]] = []

    def txt(val: Any) -> str:
        return _clean(val)

    for sheet_name, cells in sheets.items():
        if only_sheet and sheet_name.strip().lower() != only_sheet.strip().lower():
            continue
        if re.match(r"^sheet\d", sheet_name.strip(), re.I):
            continue
        if len(cells) < 2:
            continue

        header_idx = -1
        buyer_cols: list[int] = []
        for r_idx in range(min(6, len(cells))):
            row = cells[r_idx]
            found = [
                c_idx
                for c_idx, cell in enumerate(row)
                if (t := txt(cell).upper()) in ("BUYER", "BUYER NO")
                or t.endswith("-BUYER")
                or t.endswith("BUYER")
            ]
            if found:
                header_idx = r_idx
                buyer_cols = found
                break
        if header_idx < 0:
            continue

        header_row = cells[header_idx]
        banner_row = cells[header_idx - 1] if header_idx > 0 else ()

        # Flat table (e.g. OSF PLAN)
        if len(buyer_cols) == 1 and any(txt(c).upper() == "ORDER NO" for c in header_row):
            idx_map = {txt(c).upper(): idx for idx, c in enumerate(header_row)}
            b_idx = idx_map.get("BUYER NO", idx_map.get("BUYER", -1))
            o_idx = idx_map.get("ORDER NO", -1)
            loc_idx = idx_map.get("FILLING LOCATION", -1)
            ship_idx = idx_map.get("SHIPMENT", -1)
            d_idx = idx_map.get("DESIGN NO", -1)
            p_idx = idx_map.get("PRODUCT", -1)
            dn_idx = idx_map.get("DESIGN NAME", -1)
            sz_idx = idx_map.get("SIZE", -1)
            col_idx = idx_map.get("COLOUR", -1)
            qty_idx = idx_map.get("PO QTY", -1)
            rem_idx = idx_map.get("FILLING PROCESS", -1)

            def at(r: tuple[Any, ...], i: int) -> Any:
                return r[i] if 0 <= i < len(r) else None

            for row in cells[header_idx + 1 :]:
                buyer = txt(at(row, b_idx))
                order_no = txt(at(row, o_idx))
                if not buyer and not order_no:
                    continue
                out_rows.append(
                    (
                        sheet_name.strip(),
                        txt(at(row, loc_idx)) or "MAIN",
                        at(row, ship_idx),
                        "",
                        "",
                        "",
                        buyer,
                        order_no,
                        txt(at(row, d_idx)),
                        txt(at(row, p_idx)) or txt(at(row, dn_idx)),
                        txt(at(row, sz_idx)),
                        txt(at(row, col_idx)),
                        at(row, qty_idx) or 0,
                        0,
                        0,
                        0,
                        0,
                        txt(at(row, rem_idx)),
                    )
                )
            continue

        # Multi-line side-by-side unit sheets
        blocks: list[dict[str, Any]] = []
        for idx, b_col in enumerate(buyer_cols):
            next_b = buyer_cols[idx + 1] if idx + 1 < len(buyer_cols) else len(header_row) + 12
            start = max(0, b_col - 4)
            end = min(len(header_row), next_b - 4)
            line_name = ""
            for c in range(start, min(end, len(banner_row))):
                val = txt(banner_row[c])
                if val:
                    line_name = val
                    break
            if not line_name:
                line_name = f"LINE {idx + 1}"

            def find_col(patterns: tuple[str, ...]) -> int:
                for c in range(start, end):
                    h = txt(header_row[c]).upper()
                    if any(
                        h == p or h.endswith(f"-{p}") or h.endswith(f" {p}") or p in h
                        for p in patterns
                    ):
                        return c
                return -1

            d_col = find_col(("DATE",))
            blocks.append(
                {
                    "line_name": line_name,
                    "date_col": d_col if d_col >= 0 else 0,
                    "yd_col": find_col(("YD",)),
                    "fdfp_col": find_col(("FDFP",)),
                    "trims_col": find_col(("TRIMS",)),
                    "buyer_col": b_col,
                    "order_col": find_col(("ORDER",)),
                    "product_col": find_col(("PRODUCT",)),
                    "qty_col": find_col(("QTY",)),
                    "design_col": find_col(("DESIGN NAME", "DESIGN NO", "DESIGN")),
                    "sam_col": find_col(("SAM",)),
                    "ops_col": find_col(("OPRTS", "NO OF MC", "MP")),
                    "prod_op_col": find_col(("PRODUCT/OPERATOR", "PROD/OPRTOR")),
                    "target_col": find_col(("TARGET",)),
                    "colour_col": find_col(("COLOUR", "COLOR")),
                    "remarks_col": find_col(("REMARKS",)),
                }
            )

        def cell(r: tuple[Any, ...], i: int) -> Any:
            return r[i] if 0 <= i < len(r) else None

        for row in cells[header_idx + 1 :]:
            for blk in blocks:
                buyer = txt(cell(row, blk["buyer_col"]))
                order_no = txt(cell(row, blk["order_col"])) if blk["order_col"] >= 0 else ""
                product = txt(cell(row, blk["product_col"])) if blk["product_col"] >= 0 else ""
                if not (buyer or order_no or product):
                    continue
                out_rows.append(
                    (
                        sheet_name.strip(),
                        blk["line_name"],
                        cell(row, blk["date_col"]) if cell(row, blk["date_col"]) is not None else cell(row, 0),
                        txt(cell(row, blk["yd_col"])) if blk["yd_col"] >= 0 else "",
                        txt(cell(row, blk["fdfp_col"])) if blk["fdfp_col"] >= 0 else "",
                        txt(cell(row, blk["trims_col"])) if blk["trims_col"] >= 0 else "",
                        buyer,
                        order_no,
                        txt(cell(row, blk["design_col"])) if blk["design_col"] >= 0 else "",
                        product,
                        "",
                        txt(cell(row, blk["colour_col"])) if blk["colour_col"] >= 0 else "",
                        cell(row, blk["qty_col"]) or 0 if blk["qty_col"] >= 0 else 0,
                        cell(row, blk["sam_col"]) or 0 if blk["sam_col"] >= 0 else 0,
                        cell(row, blk["ops_col"]) or 0 if blk["ops_col"] >= 0 else 0,
                        cell(row, blk["prod_op_col"]) or 0 if blk["prod_op_col"] >= 0 else 0,
                        cell(row, blk["target_col"]) or 0 if blk["target_col"] >= 0 else 0,
                        txt(cell(row, blk["remarks_col"])) if blk["remarks_col"] >= 0 else "",
                    )
                )

    return FACTORY_PLAN_HEADER, out_rows


def _read_rows(
    data: bytes,
    *,
    source: str,
    sheet: str | None,
    header_row: int | None,
    file_name: str = "",
) -> tuple[list[Any], list[tuple[Any, ...]]]:
    if source == "FACTORY_PLAN":
        sheets = _read_all_sheets(data, file_name=file_name)
        return _flatten_factory_plan_sheets(sheets, only_sheet=sheet)
    if file_name.lower().endswith(".xlsb"):
        sheets = _xlsb_sheets(data)
        matched = _match_sheet(list(sheets), sheet)
        rows = sheets[matched] if matched else (next(iter(sheets.values()), []) if sheets else [])
        detected = _detect_header_row(rows, source) if header_row is None else int(header_row)
        header_index = max(detected or SOURCE_DEFAULTS[source]["header_row"], 1)
        if header_index > len(rows):
            return [], []
        return list(rows[header_index - 1]), rows[header_index:]
    workbook = _open_workbook(data)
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
    if not rows or header_index > len(rows):
        return [], []
    header = rows[header_index - 1]
    return list(header), rows[header_index:]


def _table_for_source(source: str) -> str:
    if source == "master":
        return "fact_master"
    if source == "FACTORY_PLAN":
        return "fact_factory_plan"
    return "fact_process"


def _normalize_factory_plan_rows(
    header: list[Any],
    rows: Iterable[tuple[Any, ...]],
) -> tuple[list[dict[str, Any]], int]:
    """Normalize pre-flattened factory plan rows (sent by browser or xlsb parser)."""
    col_index = {str(name or "").strip().lower(): idx for idx, name in enumerate(header)}
    records: list[dict[str, Any]] = []
    skipped = 0

    def get(row: tuple[Any, ...], key: str) -> Any:
        idx = col_index.get(key)
        return row[idx] if idx is not None and idx < len(row) else None

    for row in rows:
        if all(is_blank(cell) for cell in row):
            skipped += 1
            continue
        order_no = _clean(get(row, "order_no"))
        design_no = _clean(get(row, "design_no"))
        buyer = _clean(get(row, "buyer"))
        product = _clean(get(row, "product"))
        unit = _clean(get(row, "unit"))
        if not (order_no or design_no or buyer or product):
            skipped += 1
            continue
        records.append(
            {
                "unit": unit,
                "line": _clean(get(row, "line")),
                "plan_date": to_iso_date(get(row, "plan_date")),
                "yd_status": _clean(get(row, "yd_status")),
                "fdfp_status": _clean(get(row, "fdfp_status")),
                "trims_status": _clean(get(row, "trims_status")),
                "buyer": buyer,
                "order_no": order_no,
                "order_key": normalize_order_number(order_no),
                "design_no": design_no,
                "design_key": normalize_text(design_no),
                "product": product,
                "size": _clean(get(row, "size")),
                "colour": _clean(get(row, "colour")),
                "qty": to_number(get(row, "qty")),
                "sam": to_number(get(row, "sam")),
                "operators": to_number(get(row, "operators")),
                "prod_per_operator": to_number(get(row, "prod_per_operator")),
                "target_qty": to_number(get(row, "target_qty")),
                "remarks": _clean(get(row, "remarks")),
                "payload": {},
            }
        )
    return records, skipped


def normalize_rows(
    header: list[Any],
    rows: Iterable[tuple[Any, ...]],
    *,
    source: str,
    sheet_tag: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    if source == "FACTORY_PLAN":
        return _normalize_factory_plan_rows(header, rows)
    mapping = _column_map(header)
    if "order_no" not in mapping and "design_no" not in mapping:
        headers = [str(name).strip() for name in header if str(name or "").strip()][:10]
        raise ValueError(
            "Could not find an order/design column. Headers found: "
            + (", ".join(headers) if headers else "(none)")
            + ". Check the sheet name and header row."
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
        if sheet_tag:
            extra["_sheet"] = sheet_tag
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


def _refresh_after_ingest(source: str, *, extra_fetches: int = 0) -> None:
    """Cache refresh after a *completed* ingest.

    Master ingests are small enough to rewarm their lean fact pages inside
    the same Worker invocation, so heavy views never fall back to live
    scans (the 1102 failure) waiting on a manual script. Process-data
    ingests keep the previous behaviour: invalidate now, and the scheduled
    cache-rewarm workflow (or the warm script) restores readiness.
    Response payloads are dropped scoped for master — payloads derived
    only from fact_process (TNA workspace, per-source modules) stay valid.
    """
    if source == "master":
        clear_cache(master_only=True)
        if not rewarm_master(extra_fetches=extra_fetches):
            invalidate_fact_cache()
    else:
        clear_cache()
        invalidate_fact_cache()


def ingest_rows(
    header: list[Any],
    rows: list[tuple[Any, ...]],
    *,
    file_name: str,
    source: str,
    replace: bool = True,
    sheet_tag: str | None = None,
) -> dict[str, Any]:
    if source not in VALID_SOURCES:
        raise ValueError(f"Unknown source '{source}'. Expected one of {VALID_SOURCES}.")

    records, skipped = normalize_rows(header, rows, source=source, sheet_tag=sheet_tag)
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

    table = _table_for_source(source)
    completed = False
    try:
        if replace:
            if source in ("master", "FACTORY_PLAN"):
                supabase.delete(table, params={"id": "gt.0"})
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
        completed = True
    except Exception as error:
        supabase.update(
            "upload_batches",
            {"status": "failed", "error": str(error)[:1000]},
            params={"id": f"eq.{batch_id}"},
            returning=False,
        )
        raise
    finally:
        if completed:
            _refresh_after_ingest(
                source,
                extra_fetches=(len(records) + CHUNK - 1) // CHUNK + 3,
            )
        else:
            clear_cache(master_only=(source == "master"))
            invalidate_fact_cache()
        prune_upload_logs()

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
        table = _table_for_source(source)
        if source in ("master", "FACTORY_PLAN"):
            supabase.delete(table, params={"id": "gt.0"})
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
    table = _table_for_source(batch["source"])
    # Idempotent chunks: the browser retries a batch whose response was lost
    # (network reset mid-upload), and that retry must replace this chunk's
    # rows rather than duplicate them. The client offset is stamped into
    # every payload and the chunk's previous rows are deleted first.
    for record in records:
        payload = record.get("payload") or {}
        payload["_uoff"] = offset
        record["payload"] = payload
    supabase.delete(
        table,
        params={
            "upload_batch_id": f"eq.{upload_id}",
            "payload->>_uoff": f"eq.{offset}",
        },
    )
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
    if batch.get("status") == "completed":
        # Idempotent finish: a retried finish whose first response was lost
        # must never flip a completed upload (rows already loaded) to
        # failed. Completed is terminal.
        return {
            "upload_id": upload_id,
            "file_name": batch.get("file_name") or "",
            "source": batch["source"],
            "rows": rows,
            "skipped": skipped,
            "status": "completed",
        }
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
    if failed:
        clear_cache(master_only=(batch["source"] == "master"))
        invalidate_fact_cache()
    else:
        _refresh_after_ingest(batch["source"])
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
        file_name=file_name,
    )
    sample, skipped = normalize_rows(header, rows[:limit], source=source)
    # rows[:limit] is read after a full sheet materialisation; keep total honest.
    _ = defaults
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
    sheet_tag: str | None = None,
) -> dict[str, Any]:
    defaults = SOURCE_DEFAULTS[source]
    header, rows = _read_rows(
        data,
        source=source,
        sheet=sheet if sheet is not None else defaults["sheet"],
        header_row=header_row,
        file_name=file_name,
    )
    return ingest_rows(
        header,
        rows,
        file_name=file_name,
        source=source,
        replace=replace,
        sheet_tag=sheet_tag,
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

    Only filename-detected multi-sheet workbooks (YD, FDFP) are expanded. An
    explicit sheet or header row means the caller is targeting one sheet, so
    it is left alone.
    """
    extra_defs = EXTRA_STAGE_SHEETS.get(source, [])
    if (
        (source not in MULTI_SHEET_SOURCES and not extra_defs)
        or sheet is not None
        or header_row is not None
    ):
        return ingest_bytes(
            data,
            file_name=file_name,
            source=source,
            sheet=sheet,
            header_row=header_row,
            replace=replace,
        )

    sheet_names = _workbook_sheet_names(data, file_name)

    parts: list[dict[str, Any]] = []
    tried: set[str] = set()
    primary_sources = MULTI_SHEET_SOURCES.get(source, (source,))
    for part_source in primary_sources:
        wanted = SOURCE_DEFAULTS[part_source]["sheet"]
        matched = _match_sheet(sheet_names, wanted)
        if not matched:
            continue
        tried.add(matched)
        try:
            parts.append(
                ingest_bytes(
                    data,
                    file_name=file_name,
                    source=part_source,
                    sheet=matched,
                    replace=replace,
                    sheet_tag=matched.strip(),
                )
            )
        except ValueError:
            # A matched sheet can still fail header detection; keep going so
            # the other stages (and the fallback below) get their chance.
            continue

    for part_source, wanted in extra_defs:
        matched = _match_sheet(sheet_names, wanted)
        if not matched or matched in tried:
            continue
        tried.add(matched)
        try:
            parts.append(
                ingest_bytes(
                    data,
                    file_name=file_name,
                    source=part_source,
                    sheet=matched,
                    replace=False,
                    sheet_tag=matched.strip(),
                )
            )
        except ValueError:
            # Skip auxiliary sheets whose layout lacks order/design keys.
            continue

    if not parts:
        # Sheet names drift between daily files; fall back to the first sheet
        # that actually carries an order/design header instead of failing.
        for name in sheet_names:
            if name in tried:
                continue
            try:
                parts.append(
                    ingest_bytes(
                        data,
                        file_name=file_name,
                        source=source,
                        sheet=name,
                        replace=replace,
                        sheet_tag=name.strip(),
                    )
                )
                break
            except ValueError:
                continue

    if not parts:
        raise ValueError(
            f"'{file_name}' has no recognisable stage sheet to ingest. "
            f"Sheets found: {', '.join(sheet_names[:8]) or '(none)'}. "
            "Check the sheet name and header row."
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


def prune_upload_logs() -> None:
    """Free-tier hygiene for `upload_batches` (our job-status table).

    Marks batches stuck at `processing` for over STALE_UPLOAD_HOURS as
    failed (worker crashed / request died mid-ingest), and deletes failed
    rows older than UPLOAD_LOG_RETENTION_DAYS so the audit log never pushes
    the 500 MB Supabase database toward its cap. Completed rows are kept:
    `fact_*` tables reference them via `upload_batch_id ... ON DELETE
    CASCADE`, so deleting a completed batch would delete live data.
    Best-effort: any failure here must never fail an upload.
    """
    try:
        stale_cutoff = (
            datetime.now(timezone.utc).timestamp() - settings.STALE_UPLOAD_HOURS * 3600
        )
        stale_before = datetime.fromtimestamp(stale_cutoff, tz=timezone.utc).isoformat(
            timespec="seconds"
        )
        supabase.update(
            "upload_batches",
            {
                "status": "failed",
                "error": "Upload interrupted (stale processing batch auto-closed).",
            },
            params={"status": "eq.processing", "created_at": f"lt.{stale_before}"},
            returning=False,
        )
        prune_cutoff = (
            datetime.now(timezone.utc).timestamp()
            - settings.UPLOAD_LOG_RETENTION_DAYS * 86400
        )
        prune_before = datetime.fromtimestamp(prune_cutoff, tz=timezone.utc).isoformat(
            timespec="seconds"
        )
        supabase.delete(
            "upload_batches",
            params={"status": "eq.failed", "created_at": f"lt.{prune_before}"},
        )
    except Exception:  # pragma: no cover - hygiene must never break ingest
        pass


def source_from_filename(path: Path) -> str:
    """Canonical source from the workbook name, or an empty string."""
    name = path.name.lower()
    if "factory" in name and "plan" in name:
        return "FACTORY_PLAN"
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
