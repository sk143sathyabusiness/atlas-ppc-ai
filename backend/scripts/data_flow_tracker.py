#!/usr/bin/env python3
"""Data-flow tracker across all sheets of the three PPC reference workbooks.

Reads every sheet of the workbooks in the reference folder (xlsx and the
binary .xlsb workbook that carries an .xlsx name), classifies each sheet as a
flow-stage ledger / factory plan / tracker / dashboard / empty sheet, and
tracks how orders and quantities move from sheet to sheet across the
production flow:

    1 Yarn  ->  2 Yarn dyeing (YD)  ->  3 YD weaving (YD-Wvg)  ->
    4 FDFP (dye / print / wash / gada / OCR)  ->  5 Factory plan (cut to pack)

Outputs (in --out, default ``data_flow/``):
    flow_map.json            machine-readable sheet map, links and order flow
    DATA_FLOW.md             readable report
    sheet_flow_tracking.xlsx workbook with Flow Map, Sheet Map, Flow Links,
                             Order Tracking and Gaps tabs

Self-contained: only openpyxl and pyxlsb (for the .xlsb workbook).

Usage:
    python backend/scripts/data_flow_tracker.py --folder "reference file"
"""
from __future__ import annotations

import argparse
import json
import math
import re
import unicodedata
import zipfile
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable

# --------------------------------------------------------------------------
# Flow definition
# --------------------------------------------------------------------------

STAGES: list[dict[str, str]] = [
    {"id": "yarn", "name": "Yarn", "workbook": "YD Fabrics Status.xlsx"},
    {"id": "yd_dyeing", "name": "Yarn dyeing (YD)", "workbook": "YD Fabrics Status.xlsx"},
    {"id": "yd_weaving", "name": "YD weaving (YD-Wvg)", "workbook": "YD Fabrics Status.xlsx"},
    {"id": "fdfp", "name": "FDFP (dye / print / wash / gada / OCR)", "workbook": "FDFP STATUS.xlsx"},
    {"id": "factory_plan", "name": "Factory plan (cut to pack)", "workbook": "OVER ALL FACTORY PLAN.xlsx"},
]
STAGE_ORDER = [stage["id"] for stage in STAGES]
STAGE_LABELS = {stage["id"]: stage["name"] for stage in STAGES}

ROLE_LABELS = {
    "ledger": "Stage ledger (order level)",
    "plan": "Factory plan (unit / line level)",
    "tracker": "Status tracker",
    "dashboard": "Pivot / summary dashboard (derived)",
    "empty": "Empty / template residue",
}

FAMILY_LABELS = {
    "yd": "YD Fabrics Status.xlsx",
    "fdfp": "FDFP STATUS.xlsx",
    "factory_plan": "OVER ALL FACTORY PLAN.xlsx",
}


# --------------------------------------------------------------------------
# Normalisation (same rules as backend/src/services/normalise.py)
# --------------------------------------------------------------------------


def is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    text = str(value).strip()
    return text == "" or text.lower() in ("none", "nan", "#n/a", "#div/0!", "#ref!", "#value!")


def normalize_text(value: Any) -> str:
    if is_blank(value):
        return ""
    text = str(value).strip().lower()
    if text.endswith(".0"):
        text = text[:-2]
    text = text.replace("×", "x")
    text = unicodedata.normalize("NFKD", text)
    return re.sub(r"[^a-z0-9]", "", text)


CHANNEL_SUFFIX_RE = re.compile(r"(VIPSSHOPONLINE|VIPSONLINE|VIPSSHOP|VIPSHOP|SHOPONLINE|VIPS)$")
ORDER_RANGE_RE = re.compile(r"^(\d{3,})TO(\d{3,})$")


def normalize_order(value: Any) -> str:
    if is_blank(value):
        return ""
    text = str(value).strip().upper()
    if text.endswith(".0"):
        text = text[:-2]
    text = re.sub(r"\s+", "", text)
    text = re.sub(r"[-_/]R$", "", text)
    text = re.sub(r"[-_/]REV$", "", text)
    key = re.sub(r"[^A-Z0-9]", "", text)
    # Same order written with a sales-channel suffix (12073-VIP-SHOP -> 12073).
    stripped = CHANNEL_SUFFIX_RE.sub("", key)
    if stripped and stripped != key:
        key = stripped
    return key


def order_keys(value: Any) -> list[str]:
    """Order keys for one cell value: expands ranges like 9214 TO 9216.

    Rows with no digit (notes such as APRIL SYNCHRO or ALL ORDERS) are not
    order numbers and return an empty list, so they are kept as sheet rows
    but are not counted as orders.
    """
    key = normalize_order(value)
    if not key or not any(ch.isdigit() for ch in key):
        return []
    match = ORDER_RANGE_RE.match(key)
    if match:
        start, end = match.group(1), match.group(2)
        if len(start) == len(end):
            first, last = int(start), int(end)
            if 0 < last - first <= 60:
                return [str(number).zfill(len(start)) for number in range(first, last + 1)]
    return [key]


def to_number(value: Any) -> float:
    if is_blank(value):
        return 0.0
    if isinstance(value, bool):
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


def to_text(value: Any) -> str:
    if is_blank(value):
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def to_date(value: Any) -> str:
    """Return YYYY-MM-DD for dates / Excel serials / text dates, else ''."""
    if is_blank(value):
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (int, float)) and 20_000 < float(value) < 60_000:
        try:
            return date.fromordinal(date(1899, 12, 30).toordinal() + int(float(value))).isoformat()
        except Exception:
            return ""
    text = str(value).strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", text):
        return text[:10]
    return text[:40]


# --------------------------------------------------------------------------
# Workbook reading (all sheets, non-empty rows only)
# --------------------------------------------------------------------------


def is_xlsb(path: Path) -> bool:
    if path.suffix.lower() == ".xlsb":
        return True
    try:
        with zipfile.ZipFile(path) as archive:
            return "xl/workbook.bin" in archive.namelist()
    except Exception:
        return False


def _row_non_empty(values: Iterable[Any]) -> bool:
    return any(not is_blank(value) for value in values)


def read_sheets(path: Path) -> dict[str, list[tuple[int, tuple[Any, ...]]]]:
    """Read every sheet of a workbook as {name: [(row_number, values), ...]}."""
    if is_xlsb(path):
        from pyxlsb import open_workbook as open_xlsb

        sheets: dict[str, list[tuple[int, tuple[Any, ...]]]] = {}
        with open_xlsb(str(path)) as workbook:
            for name in workbook.sheets:
                rows: list[tuple[int, tuple[Any, ...]]] = []
                with workbook.get_sheet(name) as sheet:
                    for row_number, raw in enumerate(sheet.rows(), start=1):
                        values = tuple(cell.v for cell in raw)
                        if _row_non_empty(values):
                            rows.append((row_number, values))
                sheets[name] = rows
        return sheets

    from openpyxl import load_workbook

    workbook = load_workbook(str(path), read_only=True, data_only=True)
    try:
        sheets = {}
        for name in workbook.sheetnames:
            rows = []
            for row_number, values in enumerate(
                workbook[name].iter_rows(values_only=True), start=1
            ):
                if _row_non_empty(values):
                    rows.append((row_number, tuple(values)))
            sheets[name] = rows
        return sheets
    finally:
        workbook.close()


def detect_family(file_name: str, sheet_names: list[str] | None = None) -> str:
    name = file_name.lower()
    if "fdfp" in name:
        return "fdfp"
    if "factory" in name and "plan" in name:
        return "factory_plan"
    if "yd" in name or "yarn dye" in name:
        return "yd"
    if sheet_names:
        low = {str(sheet).strip().lower() for sheet in sheet_names}
        if {"fdfp", "gada", "washing", "yd-fdfp", "ocr"} & low:
            return "fdfp"
        if {"yarn", "yd", "yd-wvg", "short", "tough"} & low:
            return "yd"
        if {"wh to cutting sts", "fo", "a4 new", "a5 -new", "tsco"} & low:
            return "factory_plan"
    return ""


# --------------------------------------------------------------------------
# Column resolution helpers
# --------------------------------------------------------------------------


def _find_col(
    header: tuple[Any, ...],
    lo: int,
    hi: int,
    names: list[str],
    *,
    last: bool = False,
) -> int:
    hi = min(hi, len(header))
    wanted = [normalize_text(name) for name in names if name]
    found: list[int] = []
    for col in range(max(0, lo), hi):
        cell = normalize_text(header[col])
        if cell and cell in wanted:
            found.append(col)
    if not found:
        for col in range(max(0, lo), hi):
            cell = normalize_text(header[col])
            if not cell:
                continue
            if any(cell.endswith(w) or cell.startswith(w) for w in wanted):
                found.append(col)
                break
    if not found:
        return -1
    return found[-1] if last else found[0]


def _pick(header: tuple[Any, ...], lo: int, hi: int, names: list[str], *, last: bool = False) -> int:
    return _find_col(header, lo, hi, names, last=last)


def _cell(row: tuple[Any, ...], col: int) -> Any:
    if col < 0 or col >= len(row):
        return None
    return row[col]


# --------------------------------------------------------------------------
# Sheet specifications for the YD and FDFP workbooks
# --------------------------------------------------------------------------

B = "buyer"
O = "order_no"

SHEET_SPECS: dict[str, dict[str, Any]] = {
    # ---------------- YD Fabrics Status.xlsx ----------------
    "yarn": {
        "stage": "yarn", "role": "ledger",
        "blocks": [{
            "header_row": 1, "lo": 0, "hi": 12, "line": "Yarn",
            "cols": {
                O: ["ORDER NO"], B: ["BUYER"], "product": ["DESCRIPTION"],
                "date": ["REQUIREMENT DATE"], "commitment": ["YARN COMMITMENT"],
                "actual": ["RECD DATE"], "status": ["INSPECTION CLEARED"],
                "remarks": ["REMARKS"],
            },
        }],
    },
    "yd": {
        "stage": "yd_dyeing", "role": "ledger",
        "blocks": [{
            "header_row": 2, "lo": 0, "hi": 33, "line": "YD",
            "cols": {
                B: ["BUYER"], O: ["ORDER NO"], "design_no": ["CARD NO"],
                "product": ["COUNT"], "colour": ["COLOUR"],
                "qty": ["ORDER QTY"], "delivered": ["REC KGS/BUN"],
                "balance": ["BAL TO REC BUN/KGS"],
                "commitment": ["PP MEETING COMMITMENT DATE"],
                "revised": ["REVISED COMMITTED DATE"],
                "actual": ["DYED YARN RECEIVED DATE"], "status": ["OTIF"],
                "remarks": ["REMARKS"],
            },
        }],
    },
    "yd-wvg": {
        "stage": "yd_weaving", "role": "ledger",
        "blocks": [{
            "header_row": 2, "lo": 0, "hi": 63, "line": "YD-Wvg",
            "cols": {
                B: ["BUYER"], O: ["ORDER NO"], "design_no": ["DESIGN NO"],
                "product": ["DESIGN NAME"], "qty": ["ORDER QTY"],
                "delivered": ["WVG RECEIVED QTY"], "balance": ["BALANCE"],
                "commitment": ["PP MEETING COMMIT DATE"],
                "actual": ["FABRIC RECEIVED DATE"], "status": ["WEAVING STATUS"],
                "warping": ["WARPING STATUS"], "process": ["PROCESS"],
                "process_unit": ["PROCESS UNIT"],
                "process_delivered": ["PROCESS RECD"],
                "process_balance": ["BALANCE TO ISSUE"],
                "process_wip": ["PROCESS WIP"],
            },
        }],
    },
    "short": {
        "stage": "yd_weaving", "role": "ledger",
        "blocks": [{
            "header_row": 1, "lo": 0, "hi": 17, "line": "short",
            "cols": {
                B: ["BUYER"], O: ["ORDER NO"], "design_no": ["DESIGN"],
                "product": ["COUNT / CONSTRUCTION"], "qty": ["ORDER QTY"],
                "delivered": ["RECEIVED QTY"], "balance": ["BALANCE TO RECEIVE"],
                "status": ["PPC REMARKS"], "remarks": ["WEAVING REMARKS"],
            },
        }],
    },
    "shortage": {
        "stage": "yd_weaving", "role": "ledger",
        "blocks": [
            {
                "header_row": 1, "data_end": 3, "lo": 0, "hi": 15, "line": "Shortage block 1",
                "cols": {
                    B: ["BUYER"], "design_no": ["DESIGN"],
                    "product": ["COUNT / CONSTRUCTION"], "qty": ["ORDER QTY"],
                    "delivered": ["RECEIVED QTY"], "balance": ["BALANCE TO RECEIVE"],
                    "status": ["PPC REMARKS"], "remarks": ["WEAVING REMARKS"],
                },
            },
            {
                "header_row": 4, "lo": 0, "hi": 17, "line": "Shortage block 2",
                "cols": {
                    B: ["BUYER"], O: ["ORDER NO"], "design_no": ["DESIGN"],
                    "qty": ["ORDER QTY"], "delivered": ["WVG RECEIVED QTY"],
                    "balance": ["BALANCE"], "status": ["WEAVING STATUS"],
                    "process": ["PROCESS"], "process_delivered": ["PROCESS RECD"],
                    "process_balance": ["BALANCE TO ISSUE"],
                },
            },
        ],
    },
    "tough": {
        "stage": "yd_weaving", "role": "tracker",
        "blocks": [{
            "header_row": 1, "lo": 0, "hi": 11, "line": "Tough",
            "cols": {
                B: ["BUYER"], O: ["ORDER NO"], "design_no": ["DESIGN"],
                "product": ["PRODUCT"], "remarks": ["REMARKS"],
            },
        }],
    },
    "roll": {
        "stage": "yd_weaving", "role": "tracker",
        "blocks": [
            {"header_row": 2, "lo": 0, "hi": 5, "line": "YD (COM ORDER)",
             "cols": {B: ["BUYER"], O: ["ORDER NO"], "date": ["RECEIVED DATE"], "ageing": ["AGEING"]}},
            {"header_row": 2, "lo": 5, "hi": 10, "line": "A4 WVG",
             "cols": {B: ["BUYER"], O: ["ORDER NO"], "date": ["FABRIC RECEIVED DATE"], "ageing": ["AGEING"]}},
            {"header_row": 2, "lo": 10, "hi": 15, "line": "Out side",
             "cols": {B: ["BUYER"], O: ["ORDER NO"], "date": ["FABRIC RECEIVED DATE"], "ageing": ["AGEING"]}},
        ],
    },
    "dash yd": {
        "stage": None, "role": "dashboard", "pivot_header": 5,
        "note": "Dyeing-unit capacity and booked days pivot from the YD sheet",
        "cols": {"group": ["ROW LABELS"], "measure": ["SUM OF BAL TO REC BUN/KGS"]},
    },
    "dash wvg": {
        "stage": None, "role": "dashboard", "pivot_header": 4,
        "note": "Weaving balance pivots by unit / controller from the YD-Wvg sheet",
        "cols": {"group": ["ROW LABELS"], "measure": ["SUM OF BALANCE"]},
    },
    "sum": {
        "stage": None, "role": "dashboard", "pivot_header": 3,
        "note": "Monthly YD fabric delivery summary (Order / Received / Balance)",
        "cols": {"group": ["MONTH"], "measure": ["MTR"]},
    },
    # ---------------- FDFP STATUS.xlsx ----------------
    "fdfp": {
        "stage": "fdfp", "role": "ledger",
        "blocks": [{
            "header_row": 1, "lo": 0, "hi": 61, "line": "FDFP",
            "cols": {
                B: ["BUYER"], O: ["PO NO"], "design_no": ["DESIGN NO"],
                "product": ["PRODUCT"], "qty": ["QNTY IN MTRS"],
                "qty_pcs": ["QNTY IN PCS"], "stitching_qty": ["STICHING QNTY. IN MTRS"],
                "greige_order": ["GREIGE ORDER QTY"],
                "greige_delivered": ["GREIGE ISSUED QTY"],
                "delivered": ["DYED & PRINT FABRIC RECEIVED QNTY"],
                "balance": ["BALANCE TO RECEIVE", "last"],
                "commitment": ["PP MEETING DATE", "COMIT DATE"],
                "actual": ["DYED & PRINT FABRIC RECEIVED DATE"],
                "status": ["FDFP STATUS"], "process": ["PROCESS"],
                "process_flow": ["PROCESS FLOW"],
            },
        }],
    },
    "washing": {
        "stage": "fdfp", "role": "ledger",
        "blocks": [{
            "header_row": 1, "lo": 0, "hi": 31, "line": "Washing",
            "cols": {
                B: ["BUYER"], O: ["PO NO"], "design_no": ["DESIGN NO"],
                "product": ["PRODUCT"], "qty": ["QNTY IN MTRS"],
                "qty_pcs": ["QNTY IN PCS"], "process": ["PROCESS"],
                "process_unit": ["PROCESS UNIT"], "commitment": ["PPC DATE"],
                "actual": ["DYED & PRINT FABRIC RECEIVED DATE"],
                "received_qty": ["DYED & PRINT FABRIC RECEIVED QNTY"],
                "delivered": ["WASHING REC MTR"], "balance": ["BALANCE"],
                "issue_qty": ["WASHING ISSUE MTR"],
                "status": ["STATUS"], "remarks": ["REMARKS"],
            },
        }],
    },
    "gada": {
        "stage": "fdfp", "role": "ledger",
        "blocks": [{
            "header_row": 1, "lo": 0, "hi": 14, "line": "GADA",
            "cols": {
                B: ["BUYER"], O: ["PO NO"], "design_no": ["DESIGN"],
                "product": ["ARTICLE"], "qty": ["PRODUCT ORDER QTY"],
                "material_qty": ["MATERIAL ORDER QTY IN MTS"],
                "wh_status": ["WH STATUS"], "status": ["STATUS"],
            },
        }],
    },
    "yd-fdfp": {
        "stage": "fdfp", "role": "ledger",
        "blocks": [{
            "header_row": 1, "lo": 0, "hi": 58, "line": "YD-FDFP",
            "cols": {
                B: ["BUYER"], O: ["PO NO"], "design_no": ["DESIGN NO"],
                "product": ["PRODUCT"], "qty": ["QNTY IN MTRS"],
                "qty_pcs": ["QNTY IN PCS"], "greige_order": ["GREIGE ORDER QTY"],
                "greige_delivered": ["GREIGE RECEIVED QTY"],
                "delivered": ["DYED & PRINT FABRIC RECEIVED QNTY"],
                "balance": ["BALANCE TO RECEIVE", "last"],
                "commitment": ["PP MEETING DATE"], "process": ["PROCESS"],
                "actual": ["DYED & PRINT FABRIC RECEIVED DATE"],
                "status": ["FDFP STATUS"],
            },
        }],
    },
    "ocr": {
        "stage": "fdfp", "role": "tracker",
        "blocks": [{
            "header_row": 1, "lo": 0, "hi": 6, "line": "OCR",
            "cols": {
                B: ["BUYER"], O: ["PO"], "date": ["COMPLETION DATE"],
                "ageing": ["AGEING"], "remarks": ["REMARKS"], "status": ["STATUS"],
            },
        }],
    },
    "dash borad": {
        "stage": None, "role": "dashboard", "pivot_header": 5,
        "note": "FDFP balance-to-receive pivot by process and unit",
        "cols": {"group": ["ROW LABELS"], "measure": ["SUM OF BALANCE TO RECEIVE2"]},
    },
    "summary": {
        "stage": None, "role": "dashboard", "pivot_header": 3,
        "note": "Month-wise FDFP process summary (Order / Received / Balance)",
        "cols": {"group": ["PROCESS"], "measure": ["ORDER QTY"]},
    },
}


# --------------------------------------------------------------------------
# Generic parser for the factory-plan workbook (multi-block unit sheets)
# --------------------------------------------------------------------------


def _is_buyer_header(text: str) -> bool:
    return bool(text) and (
        text in ("buyer", "buyerno")
        or text.endswith("buyer")
        or text.endswith("buyerno")
    )


def _find_header_row(
    rows_by_num: dict[int, tuple[Any, ...]],
) -> tuple[int, list[int]] | tuple[None, list[int]]:
    for row_number in sorted(rows_by_num)[:8]:
        header = rows_by_num[row_number]
        buyer_cols = [
            col for col, cell in enumerate(header) if _is_buyer_header(normalize_text(cell))
        ]
        if buyer_cols:
            return row_number, buyer_cols
    return None, []


def _block_ranges(buyer_cols: list[int], width: int) -> list[tuple[int, int, int]]:
    """Return [(buyer_col, lo, hi), ...] block column ranges."""
    starts = [0]
    for col in buyer_cols[1:]:
        starts.append(max(starts[-1] + 1, col - 4))
    blocks = []
    for index, col in enumerate(buyer_cols):
        lo = starts[index]
        hi = starts[index + 1] if index + 1 < len(buyer_cols) else max(width, col + 14)
        blocks.append((col, lo, hi))
    return blocks


def parse_factory_plan_sheet(
    sheet_name: str,
    rows: list[tuple[int, tuple[Any, ...]]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Parse one factory-plan sheet into flat records (one per block row)."""
    rows_by_num = {number: values for number, values in rows}
    header_row, buyer_cols = _find_header_row(rows_by_num)
    if header_row is None:
        return [], {
            "role": "empty" if not rows else "dashboard",
            "header_rows": [],
            "columns": {},
            "note": "No buyer header row found" if rows else "Sheet is empty",
        }
    header = rows_by_num[header_row]
    banner = rows_by_num.get(header_row - 1, ())
    width = max(len(header), max((len(v) for _, v in rows), default=0))
    blocks = _block_ranges(buyer_cols, width)

    block_defs: list[dict[str, Any]] = []
    for index, (buyer_col, lo, hi) in enumerate(blocks):
        def pick(*names: str) -> int:
            return _find_col(header, lo, hi, list(names))

        order_col = pick("ORDER NO", "ORDER", "PO")
        if order_col >= 0:
            # Avoid the plain "ORDER TYPE" column.
            for col in range(lo, min(hi, len(header))):
                h = normalize_text(header[col])
                if "order" in h and "type" not in h:
                    order_col = col
                    break

        line_name = ""
        for col in range(lo, min(hi, len(banner))):
            if not is_blank(banner[col]):
                line_name = to_text(banner[col])
                break
        if not line_name:
            line_name = f"Block {index + 1}"

        block_defs.append({
            "line": line_name,
            "buyer_col": buyer_col,
            "order_col": order_col,
            "design_col": pick("DESIGN NAME", "DESIGN NO", "DESIGN"),
            "product_col": pick("PRODUCT"),
            "qty_col": pick("PLAN QTYS", "ORDER QTY", "PO QTY", "QTY IN PCS", "QTY IN MTRS", "QTY"),
            "date_col": pick("DATE"),
            "yd_col": pick("YD"),
            "fdfp_col": pick("FDFP"),
            "trims_col": pick("TRIMS"),
            "process_col": pick("PROCESS"),
            "colour_col": pick("COLOUR", "COLOR"),
            "remarks_col": pick("REMARKS", "STATUS"),
            "target_col": pick("TARGET"),
            "lo": lo, "hi": hi,
        })

    records: list[dict[str, Any]] = []
    used_cols: dict[str, str] = {}
    for block in block_defs:
        for field in ("order_col", "design_col", "product_col", "qty_col", "date_col"):
            col = block[field]
            if col >= 0 and field not in used_cols:
                used_cols[field] = to_text(header[col])
    for number, values in rows:
        if number <= header_row:
            continue
        for block in block_defs:
            buyer = to_text(_cell(values, block["buyer_col"]))
            order_no = to_text(_cell(values, block["order_col"]))
            design_no = to_text(_cell(values, block["design_col"]))
            product = to_text(_cell(values, block["product_col"]))
            if not (buyer or order_no or design_no or product):
                continue
            # Need at least one real identifier (not only a line label like "CAPACITY FREE").
            if not (order_no or design_no or buyer):
                continue
            qty = to_number(_cell(values, block["qty_col"]))
            keys = order_keys(order_no)
            records.append({
                "buyer": buyer,
                "order_no": order_no,
                "order_key": keys[0] if keys else "",
                "order_keys": keys,
                "design_no": design_no,
                "design_key": normalize_text(design_no),
                "product": product,
                "qty": qty,
                "delivered": 0.0,
                "balance": 0.0,
                "date": to_date(_cell(values, block["date_col"])) if block["date_col"] >= 0 else "",
                "yd_status": to_text(_cell(values, block["yd_col"])),
                "fdfp_status": to_text(_cell(values, block["fdfp_col"])),
                "trims_status": to_text(_cell(values, block["trims_col"])),
                "process": to_text(_cell(values, block["process_col"])),
                "colour": to_text(_cell(values, block["colour_col"])),
                "remarks": to_text(_cell(values, block["remarks_col"])),
                "line": block["line"],
            })

    role = "plan" if sheet_name.strip().lower() not in ("wh to cutting sts",) else "tracker"
    columns = {}
    for key, field in (
        ("buyer", "buyer_col"), ("order_no", "order_col"), ("design_no", "design_col"),
        ("product", "product_col"), ("qty", "qty_col"), ("date", "date_col"),
        ("yd_status", "yd_col"), ("fdfp_status", "fdfp_col"), ("trims_status", "trims_col"),
        ("process", "process_col"), ("remarks", "remarks_col"),
    ):
        for block in block_defs:
            col = block[field]
            if col >= 0:
                columns[key] = to_text(header[col])
                break
    meta = {
        "role": role,
        "header_rows": [header_row],
        "columns": columns,
        "blocks": [block["line"] for block in block_defs],
    }
    return records, meta


# --------------------------------------------------------------------------
# Generic parser for the YD / FDFP ledger sheets
# --------------------------------------------------------------------------


def parse_ledger_sheet(
    spec: dict[str, Any],
    rows: list[tuple[int, tuple[Any, ...]]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rows_by_num = {number: values for number, values in rows}
    if spec.get("role") in ("dashboard", "empty"):
        return [], {
            "role": spec.get("role", "dashboard"),
            "header_rows": [spec.get("pivot_header")] if spec.get("pivot_header") else [],
            "columns": {},
            "note": spec.get("note", ""),
        }

    records: list[dict[str, Any]] = []
    columns: dict[str, str] = {}
    header_rows: list[int] = []

    for block in spec.get("blocks", []):
        header_row = block["header_row"]
        header = rows_by_num.get(header_row)
        if header is None:
            continue
        header_rows.append(header_row)
        lo, hi = block.get("lo", 0), block.get("hi", len(header))
        resolved: dict[str, int] = {}
        for field, names in block["cols"].items():
            if not names:
                continue
            last = names[-1] == "last"
            alias = names[:-1] if last else names
            col = _pick(header, lo, hi, alias, last=last)
            resolved[field] = col
            if col >= 0 and field not in columns:
                columns[field] = to_text(header[col])

        data_end = block.get("data_end")
        for number, values in rows:
            if number <= header_row:
                continue
            if data_end is not None and number > data_end:
                continue
            if all(is_blank(cell) for cell in values):
                continue

            def get(field: str) -> Any:
                return _cell(values, resolved.get(field, -1))

            order_no = to_text(get(O))
            buyer = to_text(get(B))
            design_no = to_text(get("design_no"))
            product = to_text(get("product"))
            if not (order_no or design_no):
                continue
            keys = order_keys(order_no)
            records.append({
                "buyer": buyer,
                "order_no": order_no,
                "order_key": keys[0] if keys else "",
                "order_keys": keys,
                "design_no": design_no,
                "design_key": normalize_text(design_no),
                "product": product,
                "qty": to_number(get("qty")),
                "qty_pcs": to_number(get("qty_pcs")),
                "delivered": to_number(get("delivered")),
                "balance": to_number(get("balance")),
                "commitment": to_date(get("commitment")),
                "actual": to_date(get("actual")),
                "date": to_date(get("date")),
                "status": to_text(get("status")),
                "process": to_text(get("process")),
                "remarks": to_text(get("remarks")),
                "line": block.get("line", ""),
            })

    return records, {
        "role": spec["role"],
        "header_rows": header_rows,
        "columns": columns,
        "blocks": [block.get("line", "") for block in spec.get("blocks", [])],
    }


# --------------------------------------------------------------------------
# Main build
# --------------------------------------------------------------------------


def sheet_lookup(family: str, sheet_name: str) -> dict[str, Any] | None:
    key = sheet_name.strip().lower()
    if key in SHEET_SPECS:
        return SHEET_SPECS[key]
    # Tolerate trailing spaces and case.
    for name, spec in SHEET_SPECS.items():
        if name == key:
            return spec
    return None


def build_tracker(folder: Path | None = None, files: list[Path] | None = None) -> dict[str, Any]:
    search_dir = folder
    workbook_files: list[Path] = []
    if files:
        workbook_files = [Path(p) for p in files]
    elif folder is not None:
        workbook_files = sorted(
            path for path in folder.iterdir() if path.suffix.lower() in (".xlsx", ".xlsm", ".xlsb")
        )
    all_sheets: list[dict[str, Any]] = []
    records_by_sheet: dict[str, list[dict[str, Any]]] = {}
    sheet_records: dict[str, list[dict[str, Any]]] = defaultdict(list)
    workbooks_out: list[dict[str, Any]] = []
    unclassified: list[tuple[Path, dict[str, Any]]] = []

    for path in workbook_files:
        family = detect_family(path.name)
        sheets = None
        if not family:
            sheets = read_sheets(path)
            family = detect_family(path.name, list(sheets))
        if not family:
            sheets = sheets if sheets is not None else read_sheets(path)
            unclassified.append((path, sheets))
            continue
        if sheets is None:
            sheets = read_sheets(path)
        sheets_out = []
        for name, rows in sheets.items():
            if family == "factory_plan":
                records, meta = parse_factory_plan_sheet(name, rows)
            else:
                spec = sheet_lookup(family, name)
                if spec is None:
                    meta = {
                        "role": "dashboard" if rows else "empty",
                        "header_rows": [], "columns": {},
                        "note": "Unclassified sheet (kept as reference, no order key)",
                    }
                    records = []
                else:
                    records, meta = parse_ledger_sheet(spec, rows)
                meta.setdefault("role", "dashboard")
            stage = None
            if family == "factory_plan":
                stage = STAGE_ORDER[-1] if records else None
            elif meta.get("role") in ("ledger", "tracker"):
                spec = sheet_lookup(family, name) or {}
                stage = spec.get("stage")
            role = meta["role"]
            if family == "factory_plan" and records and role != "tracker":
                role = "plan"
            data_rows = 0
            if rows:
                header = meta.get("header_rows") or [1]
                header_set = set(int(h) for h in header)
                first_header = min(header_set)
                data_rows = sum(
                    1 for number, _ in rows
                    if number > first_header and number not in header_set
                )

            orders = {
                k for r in records
                for k in (r.get("order_keys") or ([r["order_key"]] if r["order_key"] else []))
            }
            designs = {r["design_key"] for r in records if r["design_key"]}
            buyers = {normalize_text(r["buyer"]) for r in records if r["buyer"]}
            ordered = round(sum(r["qty"] for r in records), 2)
            delivered = round(sum(r["delivered"] for r in records), 2)
            balance = round(sum(r["balance"] for r in records), 2)

            app_tracked = role in ("ledger", "plan") or (
                family == "yd" and name.strip().lower() in ("short", "shortage", "tough")
            ) or (family == "fdfp" and name.strip().lower() == "ocr") or (
                family == "factory_plan" and bool(records)
            )
            entry = {
                "workbook": FAMILY_LABELS[family],
                "family": family,
                "sheet": name,
                "role": role,
                "role_label": ROLE_LABELS.get(role, role),
                "stage": stage,
                "stage_label": STAGE_LABELS.get(stage or "", "—"),
                "header_rows": meta.get("header_rows", []),
                "data_rows": data_rows,
                "records": len(records),
                "records_without_order": sum(1 for r in records if not r["order_key"]),
                "mapped_columns": len(meta.get("columns", {})),
                "blocks": meta.get("blocks", []),
                "columns": meta.get("columns", {}),
                "note": meta.get("note", ""),
                "keys": {"orders": len(orders), "buyers": len(buyers), "designs": len(designs)},
                "qty": {"ordered": ordered, "delivered": delivered, "balance": balance},
                "sample_orders": sorted(orders)[:5],
                "app_tracked": bool(app_tracked),
                "orders": orders,
                "designs": designs,
            }
            sheets_out.append(entry)
            records_by_sheet[f"{path.name}::{name}"] = records
            for record in records:
                record["_sheet"] = name
                record["_workbook"] = path.name
                record["_stage"] = stage
                sheet_records[name].append(record)

        workbooks_out.append({
            "file": path.name,
            "format": "xlsb (binary) with .xlsx name" if is_xlsb(path) else "xlsx",
            "family": family,
            "sheet_count": len(sheets),
            "sheets": list(sheets),
        })
        all_sheets.extend(sheets_out)

    for path, sheets in unclassified:
        # The three reference workbooks are known: assign a leftover file to a
        # missing family so a renamed upload still works.
        have = {w["family"] for w in workbooks_out}
        family = next((f for f in FAMILY_LABELS if f not in have), "")
        if not family:
            continue
        family = family
        sheets_out = []
        for name, rows in sheets.items():
            if family == "factory_plan":
                records, meta = parse_factory_plan_sheet(name, rows)
            else:
                spec = sheet_lookup(family, name)
                if spec is None:
                    meta = {
                        "role": "dashboard" if rows else "empty",
                        "header_rows": [], "columns": {},
                        "note": "Unclassified sheet (kept as reference, no order key)",
                    }
                    records = []
                else:
                    records, meta = parse_ledger_sheet(spec, rows)
                meta.setdefault("role", "dashboard")
            stage = None
            if family == "factory_plan":
                stage = STAGE_ORDER[-1] if records else None
            elif meta.get("role") in ("ledger", "tracker"):
                spec = sheet_lookup(family, name) or {}
                stage = spec.get("stage")
            role = meta["role"]
            if family == "factory_plan" and records and role != "tracker":
                role = "plan"
            data_rows = 0
            if rows:
                header = meta.get("header_rows") or [1]
                header_set = set(int(h) for h in header)
                first_header = min(header_set)
                data_rows = sum(
                    1 for number, _ in rows
                    if number > first_header and number not in header_set
                )
            orders = {
                k for r in records
                for k in (r.get("order_keys") or ([r["order_key"]] if r["order_key"] else []))
            }
            designs = {r["design_key"] for r in records if r["design_key"]}
            buyers = {normalize_text(r["buyer"]) for r in records if r["buyer"]}
            ordered = round(sum(r["qty"] for r in records), 2)
            delivered = round(sum(r["delivered"] for r in records), 2)
            balance = round(sum(r["balance"] for r in records), 2)
            app_tracked = role in ("ledger", "plan")
            entry = {
                "workbook": FAMILY_LABELS[family],
                "family": family,
                "sheet": name,
                "role": role,
                "role_label": ROLE_LABELS.get(role, role),
                "stage": stage,
                "stage_label": STAGE_LABELS.get(stage or "", "—"),
                "header_rows": meta.get("header_rows", []),
                "data_rows": data_rows,
                "records": len(records),
                "records_without_order": sum(1 for r in records if not r["order_key"]),
                "mapped_columns": len(meta.get("columns", {})),
                "blocks": meta.get("blocks", []),
                "columns": meta.get("columns", {}),
                "note": meta.get("note", ""),
                "keys": {"orders": len(orders), "buyers": len(buyers), "designs": len(designs)},
                "qty": {"ordered": ordered, "delivered": delivered, "balance": balance},
                "sample_orders": sorted(orders)[:5],
                "app_tracked": bool(app_tracked),
                "orders": orders,
                "designs": designs,
            }
            sheets_out.append(entry)
            records_by_sheet[f"{path.name}::{name}"] = records
            for record in records:
                record["_sheet"] = name
                record["_workbook"] = path.name
                record["_stage"] = stage
                sheet_records[name].append(record)
        workbooks_out.append({
            "file": path.name,
            "format": "xlsb (binary) with .xlsx name" if is_xlsb(path) else "xlsx",
            "family": family,
            "sheet_count": len(sheets),
            "sheets": list(sheets),
        })
        all_sheets.extend(sheets_out)

    # ---------------- cross-sheet links ----------------
    keyed_sheets = [
        s for s in all_sheets
        if s["role"] in ("ledger", "plan", "tracker") and s["keys"]["orders"] > 0
    ]
    links: list[dict[str, Any]] = []
    for a in keyed_sheets:
        for b in keyed_sheets:
            if a is b:
                continue
            shared_orders = a["orders"] & b["orders"]
            if not shared_orders:
                continue
            links.append({
                "from_workbook": a["workbook"], "from_sheet": a["sheet"],
                "from_stage": a["stage"] or "",
                "to_workbook": b["workbook"], "to_sheet": b["sheet"],
                "to_stage": b["stage"] or "",
                "key": "order_no",
                "from_keys": len(a["orders"]), "to_keys": len(b["orders"]),
                "shared": len(shared_orders),
                "shared_pct_of_from": round(len(shared_orders) / len(a["orders"]) * 100, 1),
                "shared_pct_of_to": round(len(shared_orders) / len(b["orders"]) * 100, 1),
                "sample_shared": sorted(shared_orders)[:5],
            })
    links.sort(key=lambda row: (-row["shared"], row["from_sheet"], row["to_sheet"]))

    # Design-key links (useful where order keys do not join).
    design_links: list[dict[str, Any]] = []
    for a in keyed_sheets:
        if not a["designs"]:
            continue
        for b in keyed_sheets:
            if a is b or not b["designs"]:
                continue
            shared = a["designs"] & b["designs"]
            if shared:
                design_links.append({
                    "from_sheet": a["sheet"], "to_sheet": b["sheet"],
                    "key": "design_no", "shared": len(shared),
                    "from_keys": len(a["designs"]), "to_keys": len(b["designs"]),
                })
    design_links.sort(key=lambda row: -row["shared"])

    # ---------------- order-level flow tracking ----------------
    order_info: dict[str, dict[str, Any]] = {}
    for name, records in sheet_records.items():
        for record in records:
            keys = record.get("order_keys") or ([record["order_key"]] if record["order_key"] else [])
            for key in keys:
                info = order_info.setdefault(key, {
                    "order_key": key,
                    "order_no": Counter(),
                    "buyer": Counter(),
                    "design_no": Counter(),
                    "stages": {},
                    "sheets": Counter(),
                    "rows": 0,
                    "qty": 0.0,
                    "delivered": 0.0,
                    "balance": 0.0,
                })
                if record["order_no"]:
                    info["order_no"][record["order_no"]] += 1
                if record["buyer"]:
                    info["buyer"][record["buyer"]] += 1
                if record["design_no"]:
                    info["design_no"][record["design_no"]] += 1
                info["sheets"][name] += 1
                info["rows"] += 1
                stage = record.get("_stage") or "aux"
                bucket = info["stages"].setdefault(
                    stage,
                    {"rows": 0, "qty": 0.0, "delivered": 0.0, "balance": 0.0,
                     "sheets": set(), "statuses": Counter()},
                )
                bucket["rows"] += 1
                bucket["qty"] += record["qty"]
                bucket["delivered"] += record["delivered"]
                bucket["balance"] += record["balance"]
                bucket["sheets"].add(name)
                status = (record.get("status") or "").strip()
                if status:
                    bucket["statuses"][status] += 1

    order_rows: list[dict[str, Any]] = []
    stage_counts = Counter()
    stage_sheet_sets = defaultdict(set)
    reached_counts = Counter()
    for key, info in order_info.items():
        stages_seen = [stage for stage in STAGE_ORDER if stage in info["stages"]]
        reached = stages_seen[-1] if stages_seen else ""
        for stage in stages_seen:
            stage_counts[stage] += 1
            stage_sheet_sets[stage].update(info["stages"][stage]["sheets"])
        reached_counts[reached or "none"] += 1
        order_rows.append({
            "order_key": key,
            "order_no": info["order_no"].most_common(1)[0][0] if info["order_no"] else key,
            "buyer": info["buyer"].most_common(1)[0][0] if info["buyer"] else "",
            "design_no": info["design_no"].most_common(1)[0][0] if info["design_no"] else "",
            "stages": stages_seen,
            "reached_stage": reached,
            "stage_count": len(stages_seen),
            "rows": info["rows"],
            "sheets": sorted(info["sheets"]),
            "stage_sheets": {stage: sorted(info["stages"][stage]["sheets"]) for stage in stages_seen},
            "stage_rows": {stage: info["stages"][stage]["rows"] for stage in stages_seen},
            "stage_status": {
                stage: [name for name, _ in info["stages"][stage]["statuses"].most_common(3)]
                for stage in stages_seen
            },
            "qty": {stage: round(info["stages"][stage]["qty"], 2) for stage in stages_seen},
            "delivered": {stage: round(info["stages"][stage]["delivered"], 2) for stage in stages_seen},
            "balance": {stage: round(info["stages"][stage]["balance"], 2) for stage in stages_seen},
        })
    order_rows.sort(key=lambda row: (-row["stage_count"], row["buyer"], row["order_no"]))

    stage_funnel = []
    for index, stage in enumerate(STAGE_ORDER):
        if index == 0:
            stage_funnel.append({"stage": stage, "orders": stage_counts[stage], "entered_from_previous": None})
            continue
        previous = STAGE_ORDER[index - 1]
        shared = {
            key for key, info in order_info.items()
            if stage in info["stages"] and previous in info["stages"]
        }
        stage_funnel.append({
            "stage": stage, "orders": stage_counts[stage],
            "entered_from_previous": len(shared),
            "pct_of_previous": round(len(shared) / stage_counts[previous] * 100, 1) if stage_counts[previous] else 0.0,
        })

    # Quantity reconciliation for consecutive stage links on shared orders.
    stage_links = []
    for index in range(1, len(STAGE_ORDER)):
        src_stage, dst_stage = STAGE_ORDER[index - 1], STAGE_ORDER[index]
        shared_keys = [
            key for key, info in order_info.items()
            if src_stage in info["stages"] and dst_stage in info["stages"]
        ]
        src_qty = sum(info["stages"][src_stage]["qty"] for info in (order_info[k] for k in shared_keys))
        dst_qty = sum(info["stages"][dst_stage]["qty"] for info in (order_info[k] for k in shared_keys))
        stage_links.append({
            "from_stage": src_stage, "to_stage": dst_stage,
            "shared_orders": len(shared_keys),
            "from_qty": round(src_qty, 2), "to_qty": round(dst_qty, 2),
            "qty_gap": round(dst_qty - src_qty, 2),
        })

    # Orders that sit in only one stage (flow visibility gap).
    single_stage = [row for row in order_rows if row["stage_count"] == 1]

    summary = {
        "workbooks": len(workbooks_out),
        "sheets": len(all_sheets),
        "tracked_sheets": sum(1 for s in all_sheets if s["app_tracked"]),
        "records": sum(len(r) for r in records_by_sheet.values()),
        "records_without_order": sum(
            1 for records in records_by_sheet.values() for r in records if not r["order_key"]
        ),
        "distinct_orders": len(order_info),
        "stage_orders": {stage: stage_counts[stage] for stage in STAGE_ORDER},
        "reached_stage": {stage: reached_counts[stage] for stage in STAGE_ORDER + ["none"]},
        "orders_by_stage_count": dict(sorted(Counter(row["stage_count"] for row in order_rows).items())),
        "full_chain_orders": sum(1 for row in order_rows if row["stage_count"] == len(STAGE_ORDER)),
        "single_stage_orders": len(single_stage),
        "stage_funnel": stage_funnel,
        "stage_links": stage_links,
    }

    sheets_public = []
    for sheet in all_sheets:
        public = {key: value for key, value in sheet.items() if key not in ("orders", "designs")}
        sheets_public.append(public)

    gaps = {
        "not_ingested_sheets": [
            {"workbook": s["workbook"], "sheet": s["sheet"], "role_label": s["role_label"], "note": s["note"] or _gap_note(s)}
            for s in all_sheets if not s["app_tracked"]
        ],
        "single_stage_orders": len(single_stage),
        "single_stage_by_stage": dict(Counter(row["reached_stage"] or "none" for row in single_stage)),
        "notes": _gaps_notes(all_sheets, summary),
    }

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source_folder": str(search_dir or (Path(workbook_files[0]).parent if workbook_files else "")),
        "stages": STAGES,
        "workbooks": workbooks_out,
        "summary": summary,
        "sheets": sheets_public,
        "links": links,
        "design_links": design_links[:40],
        "orders": order_rows,
        "gaps": gaps,
    }


def _gap_note(sheet: dict[str, Any]) -> str:
    if sheet["role"] == "dashboard":
        return "Derived pivot/summary sheet; numbers are rebuilds of ledger sheets, not new order data."
    if sheet["role"] == "empty":
        return "Empty sheet."
    return "No order-level extraction (reference sheet)."


def _gaps_notes(sheets: list[dict[str, Any]], summary: dict[str, Any]) -> list[str]:
    notes = [
        "Order keys are normalised by stripping spaces, separators and a trailing -R / -REV. "
        "YD-Wvg order values such as 'YD Projection 5' are plan names, so they rarely join to "
        "numeric PO numbers in FDFP or the factory plan; design numbers join better.",
        "The Yarn sheet has no quantity column. It tracks requirement date, yarn commitment, "
        "receipt date and inspection status only.",
        "FDFP sheets carry two 'Balance to Receive' columns (greige balance and FDFP balance). "
        "The tracker reads the second one (the FDFP stage balance).",
        "OVER ALL FACTORY PLAN.xlsx is a binary .xlsb workbook with an .xlsx extension. "
        "openpyxl cannot open it; pyxlsb is required (same as the app's ingest).",
    ]
    untracked = [s["sheet"] for s in sheets if not s["app_tracked"]]
    if untracked:
        notes.append("Sheets the app's current ingest does not load: " + ", ".join(sorted(set(untracked))) + ".")
    return notes


# --------------------------------------------------------------------------
# Outputs
# --------------------------------------------------------------------------


def _fmt(value: float) -> str:
    return f"{value:,.0f}" if float(value).is_integer() else f"{value:,.2f}"


def write_markdown(payload: dict[str, Any], path: Path) -> None:
    summary = payload["summary"]
    lines: list[str] = []
    lines.append("# Data flow tracking — all sheets of the three workbooks")
    lines.append("")
    lines.append(f"Generated: {payload['generated_at']}  ")
    lines.append(f"Source folder: `{payload['source_folder']}`")
    lines.append("")
    lines.append("## 1. Flow chain")
    lines.append("")
    lines.append("```")
    lines.append("Yarn  ->  Yarn dyeing (YD)  ->  YD weaving (YD-Wvg)  ->  FDFP  ->  Factory plan (cut to pack)")
    lines.append("YD Fabrics Status.xlsx          FDFP STATUS.xlsx          OVER ALL FACTORY PLAN.xlsx")
    lines.append("```")
    lines.append("")
    lines.append("Sheets are classified as ledger (stage data), plan (unit/line factory plan), "
                 "tracker (status list), dashboard (derived pivot) or empty.")
    lines.append("")
    lines.append("## 2. Workbook and sheet map")
    lines.append("")
    for workbook in payload["workbooks"]:
        lines.append(f"### {workbook['file']} ({workbook['format']}, {workbook['sheet_count']} sheets)")
        lines.append("")
        lines.append("| Sheet | Role | Flow stage | Rows | Records | Orders | Buyers | Designs | Ordered | Delivered | Balance | App ingest |")
        lines.append("| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |")
        for sheet in payload["sheets"]:
            if sheet["workbook"] != workbook["file"]:
                continue
            keys = sheet["keys"]
            qty = sheet["qty"]
            lines.append(
                f"| {sheet['sheet']} | {sheet['role']} | {sheet['stage_label']} | {sheet['data_rows']:,} | "
                f"{sheet['records']:,} | {keys['orders']:,} | {keys['buyers']:,} | {keys['designs']:,} | "
                f"{_fmt(qty['ordered'])} | {_fmt(qty['delivered'])} | {_fmt(qty['balance'])} | "
                f"{'yes' if sheet['app_tracked'] else 'no'} |"
            )
        lines.append("")
    lines.append("## 3. Order flow by stage")
    lines.append("")
    lines.append("| Stage | Sheets | Orders seen | Entered from previous stage | % of previous |")
    lines.append("| --- | --- | ---: | ---: | ---: |")
    sheet_names_by_stage: dict[str, list[str]] = defaultdict(list)
    for sheet in payload["sheets"]:
        if sheet["stage"] and sheet["role"] in ("ledger", "plan", "tracker"):
            sheet_names_by_stage[sheet["stage"]].append(sheet["sheet"])
    for row in summary["stage_funnel"]:
        sheets_text = ", ".join(sheet_names_by_stage.get(row["stage"], [])) or "—"
        entered = "—" if row["entered_from_previous"] is None else f"{row['entered_from_previous']:,}"
        pct = "—" if row["entered_from_previous"] is None else f"{row['pct_of_previous']}%"
        lines.append(f"| {STAGE_LABELS[row['stage']]} | {sheets_text} | {row['orders']:,} | {entered} | {pct} |")
    lines.append("")
    lines.append("### Consecutive-stage quantity check (orders present in both stages)")
    lines.append("")
    lines.append("| From stage | To stage | Shared orders | From qty | To qty | Gap (to − from) |")
    lines.append("| --- | --- | ---: | ---: | ---: | ---: |")
    for row in summary["stage_links"]:
        lines.append(
            f"| {STAGE_LABELS[row['from_stage']]} | {STAGE_LABELS[row['to_stage']]} | "
            f"{row['shared_orders']:,} | {_fmt(row['from_qty'])} | {_fmt(row['to_qty'])} | {_fmt(row['qty_gap'])} |"
        )
    lines.append("")
    lines.append("## 4. Totals")
    lines.append("")
    lines.append(f"- Sheets: {summary['sheets']} total, {summary['tracked_sheets']} order-level sheets tracked by the app, "
                 f"{summary['sheets'] - summary['tracked_sheets']} derived/empty sheets.")
    lines.append(f"- Records extracted: {summary['records']:,}.")
    lines.append(f"- Distinct order keys: {summary['distinct_orders']:,}.")
    lines.append(f"- Orders by number of stages seen: " + ", ".join(
        f"{count} stage(s): {orders:,}" for count, orders in summary["orders_by_stage_count"].items()
    ) + ".")
    lines.append(f"- Orders seen in all {len(STAGE_ORDER)} stages: {summary['full_chain_orders']:,}.")
    lines.append(f"- Orders seen in one stage only: {summary['single_stage_orders']:,} "
                 f"({json.dumps(summary.get('reached_stage', {}), separators=(',', ':'))}).")
    lines.append("")
    lines.append("## 5. Strongest cross-sheet links (shared order keys)")
    lines.append("")
    lines.append("| From sheet | To sheet | Shared orders | % of from | % of to |")
    lines.append("| --- | --- | ---: | ---: | ---: |")
    for row in payload["links"][:25]:
        lines.append(
            f"| {row['from_sheet']} | {row['to_sheet']} | {row['shared']:,} | "
            f"{row['shared_pct_of_from']}% | {row['shared_pct_of_to']}% |"
        )
    lines.append("")
    lines.append("## 6. Orders tracked end to end (all five stages)")
    lines.append("")
    full = [row for row in payload["orders"] if row["stage_count"] == len(STAGE_ORDER)]
    if not full:
        lines.append("No order key appears in all five stages with the current order numbers.")
    else:
        lines.append("| Order | Buyer | Design | Sheets | Yarn qty | YD qty | YD-Wvg qty | FDFP qty | Plan qty |")
        lines.append("| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |")
        for row in full[:20]:
            qty = row["qty"]
            lines.append(
                f"| {row['order_no']} | {row['buyer']} | {row['design_no']} | {'; '.join(row['sheets'])} | "
                f"{_fmt(qty.get('yarn', 0))} | {_fmt(qty.get('yd_dyeing', 0))} | {_fmt(qty.get('yd_weaving', 0))} | "
                f"{_fmt(qty.get('fdfp', 0))} | {_fmt(qty.get('factory_plan', 0))} |"
            )
    lines.append("")
    lines.append("## 7. Gaps and notes")
    lines.append("")
    for note in payload["gaps"]["notes"]:
        lines.append(f"- {note}")
    lines.append("")
    lines.append("Sheets not ingested by the app today:")
    lines.append("")
    lines.append("| Workbook | Sheet | Role | Why |")
    lines.append("| --- | --- | --- | --- |")
    for row in payload["gaps"]["not_ingested_sheets"]:
        lines.append(f"| {row['workbook']} | {row['sheet']} | {row['role_label']} | {row['note']} |")
    lines.append("")
    lines.append("## 8. Output files")
    lines.append("")
    lines.append("- `flow_map.json` — complete sheet map, links, order tracking and gaps.")
    lines.append("- `sheet_flow_tracking.xlsx` — tabs: Flow Map, Sheet Map, Flow Links, Order Tracking, Gaps.")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_excel(payload: dict[str, Any], path: Path) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    workbook = Workbook()
    bold = Font(bold=True, color="FFFFFF")
    fill = PatternFill("solid", fgColor="0F8A74")

    def add_sheet(title: str, headers: list[str], rows: Iterable[list[Any]]) -> None:
        worksheet = workbook.create_sheet(title)
        worksheet.append(headers)
        for cell in worksheet[1]:
            cell.font = bold
            cell.fill = fill
        for row in rows:
            worksheet.append(row)
        worksheet.freeze_panes = "A2"
        for column in worksheet.columns:
            letter = column[0].column_letter
            width = max((len(str(cell.value or "")) for cell in column[:200]), default=10)
            worksheet.column_dimensions[letter].width = min(max(width + 2, 10), 48)

    workbook.remove(workbook.active)

    stage_sheet_rows = []
    for stage in payload["stages"]:
        sheets = [s["sheet"] for s in payload["sheets"] if s["stage"] == stage["id"]]
        tracked = [s for s in payload["sheets"] if s["stage"] == stage["id"]]
        stage_sheet_rows.append([
            stage["id"], stage["name"], stage["workbook"], "; ".join(sheets) or "—",
            sum(s["records"] for s in tracked), sum(s["keys"]["orders"] for s in tracked),
        ])
    add_sheet("Flow Map",
              ["Stage id", "Stage", "Workbook", "Sheets in stage", "Records", "Order rows (sum over sheets)"],
              stage_sheet_rows)

    sheet_rows = []
    for sheet in payload["sheets"]:
        sheet_rows.append([
            sheet["workbook"], sheet["sheet"], sheet["role_label"], sheet["stage_label"],
            ", ".join(str(h) for h in sheet["header_rows"]) or "—",
            sheet["data_rows"], sheet["records"], sheet.get("records_without_order", 0),
            sheet["keys"]["orders"], sheet["keys"]["buyers"],
            sheet["keys"]["designs"], sheet["qty"]["ordered"], sheet["qty"]["delivered"],
            sheet["qty"]["balance"], "yes" if sheet["app_tracked"] else "no",
            ", ".join(f"{key}={value}" for key, value in sheet["columns"].items()),
            sheet["note"],
        ])
    add_sheet("Sheet Map",
              ["Workbook", "Sheet", "Role", "Flow stage", "Header row(s)", "Data rows", "Records",
               "Rows without order no", "Orders", "Buyers", "Designs", "Ordered qty", "Delivered qty",
               "Balance qty", "App ingest", "Key columns", "Note"],
              sheet_rows)

    link_rows = [
        [row["from_workbook"], row["from_sheet"], row["to_workbook"], row["to_sheet"],
         row["key"], row["from_keys"], row["to_keys"], row["shared"],
         row["shared_pct_of_from"], row["shared_pct_of_to"], ", ".join(row["sample_shared"])]
        for row in payload["links"]
    ]
    add_sheet("Flow Links",
              ["From workbook", "From sheet", "To workbook", "To sheet", "Key", "From keys", "To keys",
               "Shared", "% of from", "% of to", "Sample shared keys"],
              link_rows)

    order_rows = []
    for row in payload["orders"]:
        qty = row["qty"]
        order_rows.append([
            row["order_no"], row["order_key"], row["buyer"], row["design_no"],
            " -> ".join(row["stages"]), STAGE_LABELS.get(row["reached_stage"], "—"),
            row["stage_count"], row["rows"], "; ".join(row["sheets"]),
            qty.get("yarn", 0), qty.get("yd_dyeing", 0), qty.get("yd_weaving", 0),
            qty.get("fdfp", 0), qty.get("factory_plan", 0),
            row["delivered"].get("yd_dyeing", 0), row["delivered"].get("yd_weaving", 0),
            row["delivered"].get("fdfp", 0),
            row["balance"].get("yd_dyeing", 0), row["balance"].get("yd_weaving", 0),
            row["balance"].get("fdfp", 0),
        ])
    add_sheet("Order Tracking",
              ["Order no", "Order key", "Buyer", "Design", "Stages seen", "Reached stage",
               "Stage count", "Rows", "Sheets",
               "Yarn qty", "YD qty", "YD-Wvg qty", "FDFP qty", "Plan qty",
               "YD delivered", "YD-Wvg delivered", "FDFP delivered",
               "YD balance", "YD-Wvg balance", "FDFP balance"],
              order_rows)

    gap_rows = []
    for row in payload["gaps"]["not_ingested_sheets"]:
        gap_rows.append([row["workbook"], row["sheet"], row["role_label"], row["note"]])
    for note in payload["gaps"]["notes"]:
        gap_rows.append(["—", "—", "Note", note])
    add_sheet("Gaps", ["Workbook", "Sheet", "Role", "Detail"], gap_rows)

    workbook.save(str(path))


def write_outputs(payload: dict[str, Any], out: Path) -> dict[str, Path]:
    """Write all outputs, including the interactive graph HTML, in one call."""
    out.mkdir(parents=True, exist_ok=True)
    paths = {
        "flow_map": out / "flow_map.json",
        "markdown": out / "DATA_FLOW.md",
        "excel": out / "sheet_flow_tracking.xlsx",
    }
    paths["flow_map"].write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    write_markdown(payload, paths["markdown"])
    write_excel(payload, paths["excel"])
    try:
        import sys

        graph_dir = Path(__file__).resolve().parents[2] / "notebooks"
        if str(graph_dir) not in sys.path:
            sys.path.insert(0, str(graph_dir))
        from order_flow_graph import write_html_file  # type: ignore

        paths["html"] = write_html_file(payload, out / "order_flow_tree.html")
    except Exception as exc:  # pragma: no cover - optional graph step
        print(f"Graph HTML not written: {exc}")
    return paths


def main() -> int:
    parser = argparse.ArgumentParser(description="Track data flow across workbook sheets")
    parser.add_argument("--folder", default="reference file", help="folder with the workbooks")
    parser.add_argument(
        "--files", nargs="+", default=None,
        help="workbook file paths (uploaded files), instead of --folder",
    )
    parser.add_argument("--out", default="data_flow", help="output folder")
    args = parser.parse_args()

    files: list[Path] | None = None
    folder: Path | None = None
    if args.files:
        files = [Path(p) for p in args.files]
        missing = [str(p) for p in files if not p.is_file()]
        if missing:
            raise SystemExit("File not found: " + ", ".join(missing))
    else:
        folder = Path(args.folder)
        if not folder.is_dir():
            raise SystemExit(f"Folder not found: {folder}")
    out = Path(args.out)

    payload = build_tracker(folder=folder, files=files)
    if not payload.get("workbooks"):
        raise SystemExit("No reference workbook was recognised. Use the three Excel files: "
                         "YD Fabrics Status, FDFP STATUS and OVER ALL FACTORY PLAN.")
    paths = write_outputs(payload, out)

    summary = payload["summary"]
    print(f"Workbooks: {summary['workbooks']}  sheets: {summary['sheets']}  tracked: {summary['tracked_sheets']}")
    print(f"Records: {summary['records']:,}  without order no: {summary.get('records_without_order', 0):,}")
    print(f"Distinct orders: {summary['distinct_orders']:,}  full chain: {summary['full_chain_orders']:,}")
    for stage in summary["stage_funnel"]:
        print(f"  {stage['stage']:<13} orders={stage['orders']:>6}  from previous={stage['entered_from_previous']}")
    print("Wrote " + ", ".join(str(path) for path in paths.values()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
