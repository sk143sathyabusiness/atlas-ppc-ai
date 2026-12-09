"""Fill a Read Me folder report/template with PPC status columns taken from the master file."""
import io
import re
from copy import copy
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

import readme_knowledge

WORKBOOK_EXT = {".xlsx", ".xlsm"}
ADDED_HEADERS = [
    "PPC Order Qty",
    "PPC Fabric Qty",
    "PPC Cutting Qty",
    "PPC Sewing Qty",
    "PPC Checking Qty",
    "PPC Packing Qty",
    "PPC Packing Balance",
    "PPC Current Status",
    "PPC Ex-Factory",
    "PPC Match Level",
    "PPC Matched Design",
]
MEASURES = [
    ("PPC Order Qty", "PO QTY"),
    ("PPC Fabric Qty", "WH QTY"),
    ("PPC Cutting Qty", "CUTTING QTY"),
    ("PPC Sewing Qty", "STITCHED QTY"),
    ("PPC Checking Qty", "CHECKED QTY"),
    ("PPC Packing Qty", "PACKED QTY"),
    ("PPC Packing Balance", "PACKED BAL QTY"),
]
REQUEST_PATTERN = re.compile(
    r"\b(fill|update|add|append|complete|prepare|generate|download|status|report|"
    r"progress|qty|quantity|fabric|cutting|sewing|checking|packing)\b",
    re.IGNORECASE,
)
FILE_HINT_PATTERN = re.compile(
    r"\b(read\s*me|readme|attached|template|schedule|booking|inspection|format|"
    r"sheet|workbook|excel|xlsx)\b",
    re.IGNORECASE,
)
FILE_TOKEN_STOP = {"the", "and", "for", "file", "xlsx", "xlsm", "sheet"}


def _norm(value):
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return ""
    text = str(value).strip().upper()
    if text.endswith(".0"):
        text = text[:-2]
    return re.sub(r"[^A-Z0-9]", "", text)


def _tokens(text):
    return {
        token
        for token in re.findall(r"[a-z0-9]+", str(text).casefold())
        if len(token) >= 2
    }


def workbook_files():
    readme_knowledge.ensure_readme_dir()
    return sorted(
        path
        for path in readme_knowledge.README_DIR.iterdir()
        if path.is_file()
        and path.suffix.lower() in WORKBOOK_EXT
        and not path.name.startswith("~$")
    )


def _name_tokens(path):
    return _tokens(path.stem) - FILE_TOKEN_STOP


def mentioned_workbooks(question):
    question_tokens = _tokens(question)
    scored = []
    for path in workbook_files():
        tokens = _name_tokens(path)
        hits = len(tokens & question_tokens)
        if tokens and hits >= min(2, len(tokens)):
            scored.append((hits, path))
    scored.sort(key=lambda item: -item[0])
    return [path for _, path in scored]


def is_report_request(question):
    if not REQUEST_PATTERN.search(question):
        return False
    return bool(mentioned_workbooks(question)) or bool(
        FILE_HINT_PATTERN.search(question)
    )


def _find_layout(ws):
    """Locate the header row plus the order, design, description and qty columns."""
    for row_number in range(1, min(ws.max_row, 40) + 1):
        headers = {
            column: str(cell.value).strip()
            for column, cell in enumerate(ws[row_number], start=1)
            if cell.value is not None and str(cell.value).strip()
        }
        lowered = {column: text.lower() for column, text in headers.items()}
        order = next(
            (c for c, t in lowered.items() if re.search(r"order", t)), None
        ) or next(
            (c for c, t in lowered.items() if re.match(r"po\b", t)), None
        )
        qty = next(
            (c for c, t in lowered.items() if re.fullmatch(r"(qty|quantity)\.?", t)),
            None,
        )
        if order is None or len(headers) < 4:
            continue
        design = next(
            (
                c
                for c, t in lowered.items()
                if re.search(r"item|design|article|art\.", t)
            ),
            None,
        )
        description = next(
            (c for c, t in lowered.items() if re.search(r"descr|design name|product", t)),
            None,
        )
        return {
            "header_row": row_number,
            "order": order,
            "design": design,
            "description": description,
            "qty": qty,
            "last_header": max(headers),
        }
    return None


def _clean_master(master):
    frame = master.copy()
    frame.columns = [str(column).strip() for column in frame.columns]
    frame = frame.loc[:, ~frame.columns.duplicated()]
    for _, column in MEASURES:
        if column not in frame.columns:
            frame[column] = float("nan")
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    for column in ("ORDER NO", "DESIGN NO", "DESIGN NAME", "PRODUCT", "CURRENT STATUS"):
        if column not in frame.columns:
            frame[column] = ""
    frame["_ORDER"] = frame["ORDER NO"].map(_norm)
    frame["_DESIGN"] = frame["DESIGN NO"].map(_norm)
    frame["_NAME_TOKENS"] = (
        frame["DESIGN NAME"].fillna("").astype(str)
        + " "
        + frame["PRODUCT"].fillna("").astype(str)
    ).map(_tokens)
    return frame[frame["_ORDER"] != ""]


def _order_candidates(raw_value):
    text = "" if raw_value is None else str(raw_value).strip()
    parts = [p for p in re.split(r"[-/_\s]+", text) if p]
    candidates = [_norm(p) for p in reversed(parts) if len(_norm(p)) >= 3]
    full = _norm(text)
    if full and full not in candidates:
        candidates.insert(0, full)
    return list(dict.fromkeys(candidates))


def _sum_measures(rows):
    return {
        header: rows[column].sum(min_count=1) for header, column in MEASURES
    }


def _status_text(rows):
    values = [
        str(v).strip()
        for v in rows["CURRENT STATUS"].dropna().unique()
        if str(v).strip()
    ]
    return " | ".join(values[:3])


def _ex_factory(rows):
    if "EX FACTORY" not in rows.columns:
        return None
    dates = pd.to_datetime(rows["EX FACTORY"], errors="coerce")
    dates = dates[(dates >= "2000-01-01") & (dates < "2100-01-01")]
    return dates.min().to_pydatetime() if not dates.empty else None


def _match_row(master_by_order, order_value, design_value, description_value, item_qty=None):
    """Return (rows, match_level, design_label) using the most specific unambiguous match."""
    for key in _order_candidates(order_value):
        order_rows = master_by_order.get(key)
        if order_rows is None:
            continue
        design_key = _norm(design_value)
        if design_key:
            exact = order_rows[order_rows["_DESIGN"] == design_key]
            if not exact.empty:
                return exact, "Design (exact)", ", ".join(
                    dict.fromkeys(exact["DESIGN NO"].astype(str).str.strip())
                )
        if order_rows["_DESIGN"].nunique() == 1:
            return order_rows, "Order (single design)", str(
                order_rows["DESIGN NO"].iloc[0]
            ).strip()
        wanted = _tokens(description_value) - {"s26", "s27", "a26", "a27", "pk", "3pk"}
        if wanted:
            scores = order_rows["_NAME_TOKENS"].map(lambda t: len(t & wanted))
            best = scores.max()
            winners = order_rows[scores == best]
            if best >= 2 and winners["_DESIGN"].nunique() == 1:
                return winners, "Design (name match)", str(
                    winners["DESIGN NO"].iloc[0]
                ).strip()
        if item_qty:
            design_qty = order_rows.groupby("_DESIGN")["PO QTY"].sum(min_count=1)
            same_qty = design_qty[design_qty == item_qty]
            if len(same_qty) == 1:
                winners = order_rows[order_rows["_DESIGN"] == same_qty.index[0]]
                return winners, "Design (qty match)", str(
                    winners["DESIGN NO"].iloc[0]
                ).strip()
        return (
            order_rows,
            "Order total (design not unique)",
            f"{order_rows['_DESIGN'].nunique()} designs in order",
        )
    return None, "Not in master", ""


def build_status_workbook(path, master):
    """Return (xlsx bytes, preview DataFrame, summary dict) for one Read Me workbook."""
    path = Path(path)
    if path.suffix.lower() not in WORKBOOK_EXT:
        raise ValueError(f"{path.name}: only .xlsx/.xlsm templates can be filled.")

    workbook = load_workbook(path, keep_vba=path.suffix.lower() == ".xlsm")
    values_book = load_workbook(path, data_only=True)
    ws = workbook.worksheets[0]
    values_ws = values_book[ws.title]
    layout = _find_layout(values_ws)
    if layout is None:
        raise ValueError(
            f"{path.name}: could not find a header row with an order-number column."
        )

    master = _clean_master(master)
    master_by_order = {key: rows for key, rows in master.groupby("_ORDER", sort=False)}

    first_new = layout["last_header"] + 1
    header_cell = ws.cell(layout["header_row"], layout["last_header"])
    new_fill = PatternFill("solid", fgColor="DDEBF7")
    for offset, header in enumerate(ADDED_HEADERS):
        cell = ws.cell(layout["header_row"], first_new + offset, header)
        cell.font = Font(bold=True, name=header_cell.font.name, size=header_cell.font.sz)
        cell.fill = new_fill
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        cell.border = copy(header_cell.border)
        ws.column_dimensions[get_column_letter(first_new + offset)].width = (
            26 if header in {"PPC Match Level", "PPC Matched Design", "PPC Current Status"} else 14
        )

    def sheet_value(row_number, column):
        return values_ws.cell(row_number, column).value if column else None

    # A buyer item can be split across several PO lines; the master holds one qty per design.
    item_totals = {}
    for row_number in range(layout["header_row"] + 1, ws.max_row + 1):
        order_value = sheet_value(row_number, layout["order"])
        qty_value = pd.to_numeric(sheet_value(row_number, layout["qty"]), errors="coerce")
        if order_value is None or pd.isna(qty_value):
            continue
        key = (_norm(order_value), _norm(sheet_value(row_number, layout["design"])))
        item_totals[key] = item_totals.get(key, 0) + qty_value

    preview_rows = []
    counts = {}
    for row_number in range(layout["header_row"] + 1, ws.max_row + 1):
        order_value = values_ws.cell(row_number, layout["order"]).value
        if order_value is None or not str(order_value).strip():
            continue
        design_value = (
            values_ws.cell(row_number, layout["design"]).value
            if layout["design"]
            else None
        )
        description_value = (
            values_ws.cell(row_number, layout["description"]).value
            if layout["description"]
            else None
        )
        rows, level, design_label = _match_row(
            master_by_order,
            order_value,
            design_value,
            description_value,
            item_totals.get((_norm(order_value), _norm(design_value))),
        )
        counts[level] = counts.get(level, 0) + 1
        record = {header: None for header in ADDED_HEADERS}
        if rows is not None:
            record.update(_sum_measures(rows))
            record["PPC Current Status"] = _status_text(rows)
            record["PPC Ex-Factory"] = _ex_factory(rows)
        record["PPC Match Level"] = level
        record["PPC Matched Design"] = design_label
        for offset, header in enumerate(ADDED_HEADERS):
            value = record[header]
            if isinstance(value, float) and pd.isna(value):
                value = None
            cell = ws.cell(row_number, first_new + offset, value)
            if header.endswith(("Qty", "Balance")):
                cell.number_format = "#,##0"
            elif header == "PPC Ex-Factory":
                cell.number_format = "dd-mmm-yyyy"
            if level.startswith("Order total") or level == "Not in master":
                cell.fill = PatternFill("solid", fgColor="FFF2CC")
        preview_rows.append(
            {
                "Row": row_number,
                "Order": str(order_value),
                "Item": "" if design_value is None else str(design_value),
                "Sheet Qty": values_ws.cell(row_number, layout["qty"]).value
                if layout["qty"]
                else None,
                **{h: record[h] for h in ADDED_HEADERS},
            }
        )

    if ws.auto_filter.ref:
        ws.auto_filter.ref = (
            f"A{layout['header_row']}:"
            f"{get_column_letter(first_new + len(ADDED_HEADERS) - 1)}{ws.max_row}"
        )

    notes = workbook.create_sheet("PPC Notes")
    for line in [
        "Columns starting 'PPC' were added from the master (OVER ALL MEETING FILE).",
        "Fabric = WH QTY, Cutting = CUTTING QTY, Sewing = STITCHED QTY, "
        "Checking = CHECKED QTY, Packing = PACKED QTY.",
        "Match: Factory order number first (leading prefix such as '39-' ignored), then "
        "design number, then a unique design-name match, then a unique quantity match "
        "(sheet qty of the item across PO lines = master design PO QTY).",
        "Yellow cells = quantities are ORDER TOTALS (design could not be matched uniquely) "
        "or the order is not in the master (shipped/older orders).",
        "Quantities repeat on every PO line of the same design; do not add them across lines.",
        "Blank quantity = no data recorded in the master (not zero).",
    ]:
        notes.append([line])
    notes.column_dimensions["A"].width = 120

    buffer = io.BytesIO()
    workbook.save(buffer)
    preview = pd.DataFrame(preview_rows)
    return buffer.getvalue(), preview, {"rows": len(preview_rows), "levels": counts}


def answer_report_request(question, master):
    candidates = mentioned_workbooks(question) or workbook_files()
    if not candidates:
        return "No Excel templates (.xlsx/.xlsm) were found in the Read Me folder."

    usable = []
    for path in candidates:
        try:
            values_ws = load_workbook(path, data_only=True, read_only=False).worksheets[0]
            if _find_layout(values_ws) is not None:
                usable.append(path)
        except Exception:
            continue
    if not usable:
        return (
            "None of the Excel files in the Read Me folder has an order-number "
            "column I can fill."
        )
    if len(usable) > 1 and not mentioned_workbooks(question):
        names = "\n".join(f"- {p.name}" for p in usable)
        return (
            "Several Read Me workbooks have an order column. Tell me which one to "
            f"fill (mention its name):\n{names}"
        )

    path = usable[0]
    data, preview, summary = build_status_workbook(path, master)
    levels = "; ".join(f"{n} row(s) - {level}" for level, n in summary["levels"].items())
    text = (
        f"### {path.name} - PPC status added\n"
        f"Added columns: order, fabric, cutting, sewing, checking and packing quantities, "
        f"packing balance, status and ex-factory date for **{summary['rows']}** row(s). "
        f"Match quality: {levels}.\n\n"
        "Yellow cells are order totals or orders not found in the master; "
        "details are in the **PPC Notes** sheet of the download."
    )
    return {
        "text": text,
        "tables": [("Preview with PPC columns", preview)],
        "downloads": [
            (
                "⬇ Download filled Excel",
                data,
                f"{path.stem} - PPC status.xlsx",
            )
        ],
    }
