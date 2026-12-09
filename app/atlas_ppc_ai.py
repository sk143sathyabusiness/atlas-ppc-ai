import math
import os
import posixpath
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

# Project layout: this file lives in app/, shared helpers in modules/,
# data workbooks in data/ and the Read Me drop folder in readme/.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "modules"))

import pandas as pd
import streamlit as st
import readme_knowledge
import readme_report
from st_aggrid import AgGrid, GridOptionsBuilder
from tna_workspace_store import (
    complete_tna_task,
    create_tna_task,
    get_order_tna_history,
    import_process_revision_excel,
    initialize_tna_store,
    list_tna_tasks,
    load_tna_commitments,
    save_tna_recommitment,
)

from dotenv import load_dotenv
from agno.agent import Agent
from agno.models.openrouter import OpenRouter
# =========================================================
# PAGE CONFIGURATION
# =========================================================

st.set_page_config(
    page_title="Atlas PPC AI",
    page_icon="🏭",
    layout="wide",
    initial_sidebar_state="expanded",
)


# =========================================================
# VIEW-CODE DOT (round icon beside every table / chart / KPI row)
# =========================================================

_CODE_DOT_COUNTER = {"n": 0, "run": None}


def _source_for_frame(frame):
    """Source of the function that rendered an element, with the call line marked."""
    import inspect
    import linecache

    code = frame.f_code
    call_line = frame.f_lineno
    try:
        if code.co_name == "<module>":
            lines = linecache.getlines(code.co_filename)
            start = max(0, call_line - 40)
            end = min(len(lines), call_line + 20)
            numbered_from = start + 1
            block = lines[start:end]
        else:
            block, numbered_from = inspect.getsourcelines(code)
    except (OSError, TypeError):
        return code.co_name, call_line, "# Source not available"
    marked = []
    for offset, text in enumerate(block):
        marker = "   # <<< THIS ELEMENT" if numbered_from + offset == call_line else ""
        marked.append(f"{numbered_from + offset:>5}  {text.rstrip()}{marker}")
    return code.co_name, call_line, "\n".join(marked)


def _code_dot(frame=None, extra_objects=()):
    """Render a small round dot that pops up the code behind the element above it."""
    import sys
    import inspect

    frame = frame or sys._getframe(1)
    run_id = id(st.session_state)
    counter = _CODE_DOT_COUNTER
    counter["n"] += 1
    key = f"codedot_{counter['n']}"
    try:
        name, line, source = _source_for_frame(frame)
        if extra_objects:
            extras = []
            for item in extra_objects:
                try:
                    extras.append(inspect.getsource(item))
                except (OSError, TypeError):
                    continue
            if extras:
                source += "\n\n# ---- helper code ----\n" + "\n\n".join(extras)
        with st.container(key=key):
            with st.popover("●", help="View the code behind this", width="content"):
                st.caption(f"Rendered by `{name}()` at line {line}")
                with st.container(height=420):
                    st.code(source, language="python")
    except Exception:
        pass


def _install_code_dots():
    import sys

    originals = getattr(st, "_atlas_originals", None)
    if originals is None:
        originals = {}
        st._atlas_originals = originals
    for method_name in (
        "dataframe",
        "plotly_chart",
        "altair_chart",
        "bar_chart",
        "line_chart",
        "area_chart",
        "vega_lite_chart",
        "table",
    ):
        if method_name not in originals:
            original = getattr(st, method_name, None)
            if original is None:
                continue
            originals[method_name] = original
        original = originals[method_name]

        def make_wrapper(original_method):
            def wrapper(*args, **kwargs):
                result = original_method(*args, **kwargs)
                _code_dot(sys._getframe(1))
                return result

            wrapper.__name__ = getattr(original_method, "__name__", "wrapped")
            return wrapper

        setattr(st, method_name, make_wrapper(original))


_install_code_dots()

load_dotenv()

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")

DATA_FOLDER = os.path.abspath(
    os.path.join(
        os.path.dirname(__file__),
        "..",
        "data",
    )
)


# =========================================================
# GENERAL HELPERS
# =========================================================

def normalize_text(value):

    if pd.isna(value):
        return ""

    text = str(value).strip().lower()

    if text.endswith(".0"):
        text = text[:-2]

    text = text.replace("×", "x")
    text = unicodedata.normalize("NFKD", text)
    text = re.sub(r"[^a-z0-9]", "", text)

    return text
# ADD THIS NEW FUNCTION HERE

def normalize_order_number(value):

    if pd.isna(value):
        return ""

    text = str(value).strip().upper()

    if text.endswith(".0"):
        text = text[:-2]

    text = re.sub(r"\s+", "", text)

    # Remove order suffixes only at the end.
    text = re.sub(
        r"[-_/]R$",
        "",
        text
    )

    text = re.sub(
        r"[-_/]REV$",
        "",
        text
    )

    text = re.sub(
        r"[^A-Z0-9]",
        "",
        text
    )

    return text
def clean_columns(df):
    result = df.copy()
    result.columns = (
        result.columns
        .astype(str)
        .str.strip()
    )
    return result

def find_column(df, possible_names):

    normalized_columns = {
        normalize_text(column): column
        for column in df.columns
    }

    for possible_name in possible_names:

        normalized_name = normalize_text(
            possible_name
        )

        if normalized_name in normalized_columns:
            return normalized_columns[
                normalized_name
            ]

    return None


def first_existing_column(df, candidates):

    for candidate in candidates:

        column = find_column(
            df,
            [candidate]
        )

        if column is not None:
            return column

    return None


def numeric_series(df, candidates):

    column = first_existing_column(
        df,
        candidates
    )

    if column is None or df.empty:
        return pd.Series(dtype="float64")

    return pd.to_numeric(
        df[column],
        errors="coerce"
    )


def safe_numeric_sum(df, candidates):

    values = numeric_series(
        df,
        candidates
    )

    if values.empty:
        return None

    if values.notna().sum() == 0:
        return None

    return values.sum()


def safe_nunique(df, candidates):

    if df.empty:
        return 0

    column = first_existing_column(
        df,
        candidates
    )

    if column is None:
        return len(df)

    values = (
        df[column]
        .dropna()
        .astype(str)
        .str.strip()
    )

    values = values[
        values != ""
    ]

    return values.nunique()


def latest_valid_date(df, candidates):

    if df.empty:
        return None

    dates = []

    for candidate in candidates:

        column = first_existing_column(
            df,
            [candidate]
        )

        if column is None:
            continue

        values = pd.to_datetime(
            df[column],
            errors="coerce"
        ).dropna()

        if not values.empty:
            dates.append(values.max())

    if not dates:
        return None

    return max(dates)


def latest_text_value(df, candidates):

    if df.empty:
        return None

    column = first_existing_column(
        df,
        candidates
    )

    if column is None:
        return None

    values = (
        df[column]
        .dropna()
        .astype(str)
        .str.strip()
    )

    values = values[
        values != ""
    ]

    if values.empty:
        return None

    return values.iloc[-1]


def format_date(value):

    if value is None or pd.isna(value):
        return "Not Available"

    converted = pd.to_datetime(
        value,
        errors="coerce"
    )

    if pd.isna(converted):
        return "Not Available"

    return converted.strftime("%d-%b-%Y")


def format_qty(value):

    if value is None or pd.isna(value):
        return "Not Available"

    try:
        return f"{float(value):,.2f}"
    except (TypeError, ValueError):
        return str(value)


def clamp_balance(value):

    if value is None or pd.isna(value):
        return None

    return max(float(value), 0)


# =========================================================
# MATCHING KEYS
# =========================================================

def create_match_key(
    df,
    order_columns,
    design_columns=None,
    product_columns=None,
    size_columns=None,
    colour_columns=None,
):

    result = clean_columns(df)

    column_groups = {
        "_ORDER_KEY": order_columns,
        "_DESIGN_KEY": design_columns or [],
        "_PRODUCT_KEY": product_columns or [],
        "_SIZE_KEY": size_columns or [],
        "_COLOUR_KEY": colour_columns or [],
    }

    for key_name, possible_columns in (
        column_groups.items()
    ):

        source_column = find_column(
            result,
            possible_columns
        )

        if source_column is None:

            result[key_name] = ""

        else:

            if key_name == "_ORDER_KEY":

                result[key_name] = (
                    result[source_column]
                    .apply(
                        normalize_order_number
                    )
                )

            else:

                result[key_name] = (
                    result[source_column]
                    .apply(
                        normalize_text
                    )
                )

    result["_MATCH_KEY"] = (
        result["_ORDER_KEY"]
        + "|"
        + result["_DESIGN_KEY"]
        + "|"
        + result["_PRODUCT_KEY"]
        + "|"
        + result["_SIZE_KEY"]
        + "|"
        + result["_COLOUR_KEY"]
    )

    return result


def filter_by_order(df, order_no):

    if df is None or df.empty:
        return pd.DataFrame()

    if "_ORDER_KEY" not in df.columns:
        return pd.DataFrame()

    search_order = normalize_order_number(
    order_no
)

    return df[
        df["_ORDER_KEY"] == search_order
    ].copy()


# =========================================================
# PROCESS CLASSIFICATION
# =========================================================

PROCESS_OPTIONS = [
    "OVERALL",
    "YARN",
    "YD",
    "YD WEAVING",
    "GREIGE",
    "FDFP",
    "WASHING / SANFO",
    "OTHER PROCESS",
    "CUT TO PACK",
]


def normalize_process_text(value):

    if pd.isna(value):
        return ""

    text = str(value).upper().strip()

    text = text.replace("&", "+")
    text = text.replace("/", "+")
    text = text.replace(",", "+")
    text = text.replace(";", "+")
    text = text.replace("→", "+")
    text = text.replace("-", " ")

    text = re.sub(
        r"\s*\+\s*",
        "+",
        text
    )

    text = re.sub(
        r"\s+",
        " ",
        text
    )

    return text


def contains_any(text, keywords):

    process_text = normalize_process_text(
        text
    )

    return any(
        keyword in process_text
        for keyword in keywords
    )


def classify_master_processes(process_value):

    process_text = normalize_process_text(
        process_value
    )

    identified = set()

    if contains_any(
        process_text,
        [
            "YD",
            "YARN DYEING",
            "YARN DYED",
        ],
    ):
        identified.add("YARN")
        identified.add("YD")
        identified.add("YD WEAVING")

    if contains_any(
        process_text,
        [
            "WEAVING",
            "WVG",
        ],
    ):
        identified.add("YD WEAVING")

    if contains_any(
        process_text,
        [
            "FD",
            "FP",
            "FDFP",
            "FAB DYEING",
            "FAB PRINTING",
            "FAB PURCHASE",
            "GREIGE",
            "GREY FABRIC",
            "KORA",
        ],
    ):
        identified.add("GREIGE")
        identified.add("FDFP")

    if contains_any(
        process_text,
        [
            "WASH",
            "WASHING",
            "SANFO",
            "SOFTNER",
            "SOFTENER",
            "FINISH",
            "FINISHING",
        ],
    ):
        identified.add(
            "WASHING / SANFO"
        )

    if contains_any(
        process_text,
        [
            "EMB",
            "EMBROIDERY",
            "HOLE STITCH",
            "HOLE STICH",
            "BABY O/L",
            "BABY OL",
            "QUILT",
            "QUILTING",
            "VAD",
            "TUCKING",
            "NON WOVEN",
            "FRING",
            "TASSEL",
            "BUTTON",
            "RING",
        ],
    ):
        identified.add(
            "OTHER PROCESS"
        )

    # Every valid Master SKU ultimately belongs
    # to the cut-to-pack reporting flow.
    identified.add("CUT TO PACK")

    return sorted(identified)


def process_flag_name(process_name):

    return (
        "_IS_"
        + normalize_text(
            process_name
        ).upper()
    )


# =========================================================
# EXCEL LOADERS
# =========================================================

@st.cache_data
def list_excel_files():

    folder = Path(DATA_FOLDER)

    files = list(
        folder.glob("*.xlsx")
    )

    files += list(
        folder.glob("*.xlsb")
    )

    return [
        str(file)
        for file in files
    ]


def _last_data_row_in_column(file_path, sheet_name, column_index, header_row):
    main_namespace = (
        "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    )
    relationship_namespace = (
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    )
    package_relationship_namespace = (
        "http://schemas.openxmlformats.org/package/2006/relationships"
    )

    with zipfile.ZipFile(file_path) as workbook:
        workbook_xml = ET.fromstring(workbook.read("xl/workbook.xml"))
        relationships_xml = ET.fromstring(
            workbook.read("xl/_rels/workbook.xml.rels")
        )
        relationships = {
            relationship.attrib["Id"]: relationship.attrib["Target"]
            for relationship in relationships_xml.findall(
                f"{{{package_relationship_namespace}}}Relationship"
            )
        }

        sheet_path = None
        for sheet in workbook_xml.findall(
            f".//{{{main_namespace}}}sheet"
        ):
            if sheet.attrib["name"] == sheet_name:
                target = relationships[
                    sheet.attrib[f"{{{relationship_namespace}}}id"]
                ]
                sheet_path = (
                    target.lstrip("/")
                    if target.startswith("/")
                    else posixpath.normpath(posixpath.join("xl", target))
                )
                break

        if sheet_path is None:
            raise ValueError(
                f"Worksheet {sheet_name!r} was not found in {file_path}."
            )

        last_data_row = header_row + 1
        with workbook.open(sheet_path) as worksheet_xml:
            for _, cell in ET.iterparse(worksheet_xml, events=("end",)):
                if cell.tag != f"{{{main_namespace}}}c":
                    continue
                reference = cell.attrib.get("r", "")
                match = re.fullmatch(r"([A-Z]+)(\d+)", reference)
                if match is None:
                    continue
                cell_column = 0
                for letter in match.group(1):
                    cell_column = cell_column * 26 + ord(letter) - ord("A") + 1
                row = int(match.group(2))
                if (
                    cell_column == column_index
                    and row > header_row + 1
                    and any(
                        cell.find(f"{{{main_namespace}}}{tag}") is not None
                        for tag in ("v", "f", "is")
                    )
                ):
                    last_data_row = max(last_data_row, row)
                cell.clear()

    return max(0, last_data_row - header_row - 1)


@st.cache_data
def load_master_file():

    file_path = os.path.join(
        DATA_FOLDER,
        "OVER ALL MEETING FILE.xlsx"
    )

    required_columns = {
        normalize_text(column)
        for column in [
            "ORDER NO",
            "PO QTY",
            "EX FACTORY",
            "PROCESS",
        ]
    }
    workbook = pd.ExcelFile(file_path)
    master_sheet = None

    for sheet_name in workbook.sheet_names:
        headers = clean_columns(
            pd.read_excel(
                workbook,
                sheet_name=sheet_name,
                header=1,
                nrows=0,
            )
        )
        normalized_headers = {
            normalize_text(column)
            for column in headers.columns
        }
        if required_columns.issubset(normalized_headers):
            master_sheet = sheet_name
            order_column = find_column(headers, ["ORDER NO"])
            break

    workbook.close()

    if master_sheet is None:
        raise ValueError(
            "No master data sheet with ORDER NO, PO QTY, "
            "EX FACTORY, and PROCESS columns was found in "
            "OVER ALL MEETING FILE.xlsx."
        )

    if order_column is None:
        raise KeyError("ORDER NO column was not found in the Master file.")

    order_column_index = list(headers.columns).index(order_column) + 1
    data_row_count = _last_data_row_in_column(
        file_path,
        master_sheet,
        order_column_index,
        header_row=1,
    )
    master_frame = create_match_key(
        pd.read_excel(
            file_path,
            sheet_name=master_sheet,
            header=1,
            nrows=data_row_count,
        ),
        order_columns=["ORDER NO"],
        design_columns=["DESIGN NO"],
        product_columns=["PRODUCT"],
        size_columns=["SIZE"],
        colour_columns=["COLOUR"],
    )
    process_column = find_column(master_frame, ["PROCESS"])
    if process_column is None:
        raise KeyError("PROCESS column was not found in the Master file.")

    master_frame["_PROCESS_LIST"] = master_frame[process_column].apply(
        classify_master_processes
    )
    for process_name in PROCESS_OPTIONS:
        if process_name == "OVERALL":
            continue
        flag_column = process_flag_name(process_name)
        master_frame[flag_column] = master_frame["_PROCESS_LIST"].apply(
            lambda values: process_name in values
        )

    return master_frame


@st.cache_data
def load_yd_file():

    file_path = os.path.join(
        DATA_FOLDER,
        "YD fabrics status.xlsx"
    )

    sheets = {}

    sheets["YD"] = create_match_key(
        pd.read_excel(
            file_path,
            sheet_name="YD",
            header=1,
        ),
        order_columns=["Order no", "Order No"],
        design_columns=["Design no", "Design No", "Card No"],
        product_columns=["Product"],
        size_columns=["Size"],
        colour_columns=["Colour", "Color"],
    )

    sheets["YD-Wvg"] = create_match_key(
        pd.read_excel(
            file_path,
            sheet_name="YD-Wvg ",
            header=1,
        ),
        order_columns=["Order No", "Order no"],
        design_columns=["Design no", "Design No"],
        product_columns=["Product", "Design name"],
        size_columns=["Size", "Width"],
        colour_columns=["Colour", "Color"],
    )

    sheets["Yarn"] = create_match_key(
        pd.read_excel(
            file_path,
            sheet_name="Yarn",
            header=0,
        ),
        order_columns=["Order No", "Order no", "ORDER NO"],
        design_columns=["Design No", "Design no", "DESIGN NO"],
        product_columns=["Product", "Description", "Details"],
        size_columns=["Size"],
        colour_columns=["Colour", "Color"],
    )

    return sheets


@st.cache_data(show_spinner=False)
def load_jcr_planning_file():
    file_path = os.path.join(
        DATA_FOLDER,
        "JCR planning file.xlsx",
    )
    if not os.path.isfile(file_path):
        raise FileNotFoundError(
            "The JCR planning file was not found at "
            f"{file_path}."
        )

    return clean_columns(
        pd.read_excel(
            file_path,
            sheet_name="Sheet1",
            header=0,
        )
    )


@st.cache_data
def load_greige_file():

    file_path = os.path.join(
        DATA_FOLDER,
        "GREIGE FABRIC STATUS.xlsx"
    )

    sheets = {}

    sheets["CURRENT ORDERS"] = create_match_key(
        pd.read_excel(
            file_path,
            sheet_name="CURRENT ORDERS",
            header=4,
        ),
        order_columns=["Work order number", "Order No", "Order no"],
        design_columns=["Design No", "Design no"],
        product_columns=["Product", "Quality"],
        size_columns=["Fab Size", "Size"],
        colour_columns=["Colour", "Color"],
    )

    sheets["COMPLETED"] = create_match_key(
        pd.read_excel(
            file_path,
            sheet_name="COMPLETED",
            header=0,
        ),
        order_columns=["Work order number", "Order No", "Order no"],
        design_columns=["Design No", "Design no"],
        product_columns=["Product", "Quality"],
        size_columns=["Fab Size", "Size"],
        colour_columns=["Colour", "Color"],
    )

    return sheets


@st.cache_data
def load_fdfp_file():

    file_path = os.path.join(
        DATA_FOLDER,
        "FDFP STATUS.xlsx"
    )

    return create_match_key(
        pd.read_excel(
            file_path,
            sheet_name="FDFP",
            header=0,
        ),
        order_columns=["PO NO", "Order No", "Order no"],
        design_columns=["DESIGN NO", "DESIGN NO.", "Design No"],
        product_columns=["PRODUCT", "Product"],
        size_columns=["SIZE", "Size"],
        colour_columns=[
            "FABRIC DYEING COLOR",
            "FABRIC PRINT COLOR",
            "COLOUR",
            "Colour",
        ],
    )


# =========================================================
# LOAD FILES
# =========================================================

excel_files = list_excel_files()

master_df = load_master_file()

yd_sheets = load_yd_file()
yd_df = yd_sheets["YD"]
yd_wvg_df = yd_sheets["YD-Wvg"]
yarn_df = yd_sheets["Yarn"]

greige_sheets = load_greige_file()
greige_current_df = greige_sheets["CURRENT ORDERS"]
greige_completed_df = greige_sheets["COMPLETED"]

fdfp_df = load_fdfp_file()


# =========================================================
# ORDER RETRIEVAL
# =========================================================

def get_order_status(order_no):

    return {
        "master": filter_by_order(
            master_df,
            order_no
        ),
        "yarn": filter_by_order(
            yarn_df,
            order_no
        ),
        "yd": filter_by_order(
            yd_df,
            order_no
        ),
        "yd_wvg": filter_by_order(
            yd_wvg_df,
            order_no
        ),
        "greige_current": filter_by_order(
            greige_current_df,
            order_no
        ),
        "greige_completed": filter_by_order(
            greige_completed_df,
            order_no
        ),
        "fdfp": filter_by_order(
            fdfp_df,
            order_no
        ),
    }


# =========================================================
# ORDER HEADER
# =========================================================

def build_order_header(results):

    master_result = results.get(
        "master"
    )

    if (
        master_result is None
        or master_result.empty
    ):
        return {}

    buyer_column = first_existing_column(
        master_result,
        ["BUYER NO", "BUYER"]
    )

    order_column = first_existing_column(
        master_result,
        ["ORDER NO"]
    )

    buyer_no = (
        master_result[buyer_column]
        .dropna()
        .astype(str)
        .iloc[0]
        if buyer_column is not None
        and not master_result[
            buyer_column
        ].dropna().empty
        else "Not Available"
    )

    order_no = (
        master_result[order_column]
        .dropna()
        .astype(str)
        .iloc[0]
        if order_column is not None
        and not master_result[
            order_column
        ].dropna().empty
        else "Not Available"
    )

    order_qty = safe_numeric_sum(
        master_result,
        ["PO QTY"]
    )

    master_sku = (
        master_result["_MATCH_KEY"]
        .replace("", pd.NA)
        .dropna()
        .nunique()
    )

    pp_date = latest_valid_date(
        master_result,
        ["PP MEETING DATE"]
    )

    ex_factory = latest_valid_date(
        master_result,
        ["EX FACTORY"]
    )

    return {
        "buyer_no": buyer_no,
        "order_no": order_no,
        "order_qty": order_qty,
        "master_sku": master_sku,
        "pp_date": pp_date,
        "ex_factory": ex_factory,
    }


# =========================================================
# PROCESS SUMMARY HELPERS
# =========================================================

def master_process_records(
    master_result,
    process_name
):

    if master_result.empty:
        return pd.DataFrame()

    if process_name == "OVERALL":
        return master_result.copy()

    flag_column = process_flag_name(
        process_name
    )

    if flag_column not in (
        master_result.columns
    ):
        return pd.DataFrame()

    return master_result[
        master_result[flag_column]
    ].copy()


def count_completed_skus(
    source_records,
    required_columns,
    completed_columns,
    balance_columns,
):

    if source_records is None or source_records.empty:
        return 0

    balance = numeric_series(source_records, balance_columns)

    if balance.empty or balance.notna().sum() == 0:
        required = numeric_series(source_records, required_columns)
        completed = numeric_series(source_records, completed_columns)

        if required.empty or completed.empty:
            return 0

        balance = required - completed

    return int((balance <= 0).sum())


def summarize_process(
    process_name,
    master_records,
    source_records,
    required_columns,
    completed_columns,
    balance_columns,
    uom,
):

    master_sku = (
        master_records["_MATCH_KEY"]
        .replace("", pd.NA)
        .dropna()
        .nunique()
        if not master_records.empty
        else 0
    )

    master_qty = safe_numeric_sum(
        master_records,
        ["PO QTY"]
    )

    source_sku = (
        len(source_records)
        if not source_records.empty
        else 0
    )

    required = safe_numeric_sum(
        source_records,
        required_columns
    )

    completed = safe_numeric_sum(
        source_records,
        completed_columns
    )

    balance = safe_numeric_sum(
        source_records,
        balance_columns
    )

    if balance is None:
        if (
            required is not None
            and completed is not None
        ):
            balance = max(
                required - completed,
                0
            )

    remarks = None

    if process_name == "CUT TO PACK":

        if (
            master_records is not None
            and not master_records.empty
            and "CURRENT STATUS"
            in master_records.columns
        ):

            current_status_values = (
                master_records[
                    "CURRENT STATUS"
                ]
                .dropna()
                .astype(str)
            )

            if not current_status_values.empty:

                remarks = (
                    current_status_values
                    .iloc[-1]
                )

    # ---------------------------------
    # N/A versus Not Available
    # ---------------------------------

    process_is_applicable = (
        master_records is not None
        and not master_records.empty
    )

    source_is_available = (
        source_records is not None
        and not source_records.empty
    )

    # Process is not part of the
    # Master PROCESS routing.
    if not process_is_applicable:

        display_source_sku = "N/A"
        display_required = "N/A"
        display_completed = "N/A"
        display_balance = "N/A"

    # Process is part of the routing,
    # but no matching source rows exist.
    elif not source_is_available:

        display_source_sku = 0
        display_required = "Not Available"
        display_completed = "Not Available"
        display_balance = "Not Available"

    # Process applies and source data exists.
    else:

        display_source_sku = source_sku
        display_required = required
        display_completed = completed
        display_balance = balance

    display_completed_sku = (
        count_completed_skus(
            source_records,
            required_columns,
            completed_columns,
            balance_columns,
        )
        if process_is_applicable and source_is_available
        else display_source_sku
    )

    # CURRENT STATUS must not appear
    # against Yarn, YD, Weaving, Greige,
    # FDFP, Washing/Sanfo, or Other Process.
    # It will be assigned separately only
    # to the derived CUT TO PACK row.
    remarks = ""

    return {
        "Process": process_name,
        "Source SKU": display_source_sku,
        "Completed SKU": display_completed_sku,
        "Process Qty": display_required,
        "UOM": uom,
        "Completed": display_completed,
        "Balance": display_balance,
        "Remarks": remarks,
    }

def build_process_summary(results, include_fdfp_greige=False):

    master_result = results["master"]

    if master_result.empty:
        return pd.DataFrame()

    rows = []


    # YARN RAW MATERIAL
    yarn_master = master_process_records(
        master_result,
        "YARN"
    )

    rows.append(
        summarize_process(
            process_name="YARN",
            master_records=yarn_master,
            source_records=results["yarn"],
            required_columns=[
                "Order qty",
                "Qty Required",
                "Bundles/Kgs",
                "Bundles / Kg's",
                "Qty",
            ],
            completed_columns=[
                "Recd qty",
                "Received Qty",
                "Delivered Qty",
                "Kora Yarn Recd Kgs",
            ],
            balance_columns=[
                "Balance",
                "Bal to receive",
                "Balance to deliver",
                "Balance Kora",
            ],
            uom="Kg / Bundles",
        )
    )


    # YARN DYEING
    yd_master = master_process_records(
        master_result,
        "YD"
    )

    rows.append(
        summarize_process(
            process_name="YD",
            master_records=yd_master,
            source_records=results["yd"],
            required_columns=[
                "Order qty",
                "Bundles / Kg's",
            ],
            completed_columns=[
                "Rec Kgs/Bun",
                "Yarn Dyed",
            ],
            balance_columns=[
                "Bal to rec Bun/Kgs",
                "Balance",
            ],
            uom="Kg / Bundles",
        )
    )


    # YD WEAVING
    yd_wvg_master = master_process_records(
        master_result,
        "YD WEAVING"
    )

    rows.append(
        summarize_process(
            process_name="YD WEAVING",
            master_records=yd_wvg_master,
            source_records=results["yd_wvg"],
            required_columns=[
                "Order Qty",
            ],
            completed_columns=[
                "Wvg received qty",
                "Fabric received qty",
            ],
            balance_columns=[
                "balance",
                "Pcs to mtrs balance",
            ],
            uom="Mtrs / Pcs",
        )
    )


    # GREIGE
    if not results["greige_current"].empty:
        greige_records = results["greige_current"].copy()
    else:
        greige_records = results["greige_completed"].copy()

    greige_master = master_process_records(
        master_result,
        "GREIGE"
    )

    rows.append(
        summarize_process(
            process_name="GREIGE",
            master_records=greige_master,
            source_records=greige_records,
            required_columns=[
                "Order Qty",
                "ORDER QNTY.",
            ],
            completed_columns=[
                "Fab received",
                "REC. QNTY.",
                "REC QNTY",
            ],
            balance_columns=[
                "balance",
                "BAL. QNTY.",
                "BAL QNTY",
            ],
            uom="Mtrs",
        )
    )


    # FDFP
    fdfp_master = master_process_records(
        master_result,
        "FDFP"
    )

    rows.append(
        summarize_process(
            process_name="FDFP",
            master_records=fdfp_master,
            source_records=results["fdfp"],
            required_columns=[
                "STICHING QNTY. IN MTRS",
            ],
            completed_columns=[
                "DYED & Print FABRIC RECEIVED QNTY",
                "FAB REC QTY IN PCS",
                "FD REC QTY IN PCS",
            ],
            balance_columns=[
                "Balance To Receive",
            ],
            uom="Mtrs",
        )
    )

    if include_fdfp_greige:
        rows.append(
            summarize_process(
                process_name="FDFP GREIGE",
                master_records=fdfp_master,
                source_records=results["fdfp"],
                required_columns=["Greige Order Qty"],
                completed_columns=["Greige received Qty"],
                balance_columns=[],
                uom="Mtrs",
            )
        )


    # WASH / SANFO
    yd_wvg_source = results[
        "yd_wvg"
    ].copy()

    if not yd_wvg_source.empty:

        source_process_column = (
            first_existing_column(
                yd_wvg_source,
                ["Process"]
            )
        )

        if source_process_column is not None:

            washing_mask = (
                yd_wvg_source[
                    source_process_column
                ]
                .fillna("")
                .astype(str)
                .str.upper()
                .str.contains(
                    "WASH|SANFO|SOFTENER|SOFTNER",
                    regex=True,
                    na=False,
                )
            )

            washing_source = (
                yd_wvg_source[
                    washing_mask
                ].copy()
            )

        else:
            washing_source = (
                pd.DataFrame()
            )

    else:
        washing_source = pd.DataFrame()

    washing_master = master_process_records(
        master_result,
        "WASHING / SANFO"
    )

    rows.append(
        summarize_process(
            process_name="WASHING / SANFO",
            master_records=washing_master,
            source_records=washing_source,
            required_columns=[
                "Process issued",
                "Order Qty",
            ],
            completed_columns=[
                "Process recd",
            ],
            balance_columns=[
                "Process WIP",
                "balance to issue",
            ],
            uom="Mtrs / Pcs",
        )
    )


    # OTHER PROCESS
    other_master = master_process_records(
        master_result,
        "OTHER PROCESS"
    )

    other_required = safe_numeric_sum(
        other_master,
        ["PO QTY"]
    )

    before_vad_received = safe_numeric_sum(
        other_master,
        ["BEFORE VAD REC QTY"]
    )

    after_vad_received = safe_numeric_sum(
        other_master,
        ["AFTER VAD REC QTY"]
    )

    other_completed_values = [
        value
        for value in [
            before_vad_received,
            after_vad_received,
        ]
        if value is not None
    ]

    other_completed = (
        max(other_completed_values)
        if other_completed_values
        else None
    )

    other_balance = (
        max(
            other_required
            - other_completed,
            0
        )
        if (
            other_required is not None
            and other_completed is not None
        )
        else None
    )

    rows.append(
        {
            "Process": "OTHER PROCESS",
                        "Source SKU": 0,
            "Completed SKU": "N/A",
            
            "Process Qty": other_required,
            "UOM": "Pcs",
            "Completed": other_completed,
            "Balance": other_balance,
        }
    )


    # CUT TO PACK
    cut_master = master_process_records(
        master_result,
        "CUT TO PACK"
    )

    cut_required = safe_numeric_sum(
        cut_master,
        ["PO QTY"]
    )

    packed_qty = safe_numeric_sum(
        cut_master,
        [
            "PACKED QTY",
            "CHECKED QTY",
        ],
    )

    packed_balance = safe_numeric_sum(
        cut_master,
        ["PACKED BAL QTY"]
    )

    if (
        packed_balance is None
        and cut_required is not None
        and packed_qty is not None
    ):
        packed_balance = max(
            cut_required - packed_qty,
            0
        )

    cut_to_pack_status = None

    if (
        "CURRENT STATUS"
        in cut_master.columns
    ):

        status_values = (
            cut_master[
                "CURRENT STATUS"
            ]
            .dropna()
            .astype(str)
            .str.strip()
        )

        status_values = (
            status_values[
                status_values != ""
            ]
        )

        if not status_values.empty:

            cut_to_pack_status = (
                " | ".join(
                    status_values
                    .drop_duplicates()
                    .tolist()
                )
            )

    rows.append(
        {
            "Process": "CUT TO PACK",
            "Source SKU": (
                cut_master["_MATCH_KEY"]
                .replace("", pd.NA)
                .dropna()
                .nunique()
                if not cut_master.empty
                else 0
            ),
            "Process Qty": cut_required,
            "Completed SKU": count_completed_skus(
                cut_master,
                ["PO QTY"],
                ["PACKED QTY", "CHECKED QTY"],
                ["PACKED BAL QTY"],
            ),
            "UOM": "Pcs",
            "Completed": packed_qty,
            "Balance": packed_balance,
            "Remarks": cut_to_pack_status,
        }
    )

    return pd.DataFrame(rows)

# =========================================================
# TNA HELPERS
# =========================================================

def safe_date(value):

    if value is None or pd.isna(value):
        return pd.NaT

    return pd.to_datetime(
        value,
        errors="coerce"
    )


def get_tna_status(
    commitment_date,
    completed_date
):

    commitment = safe_date(
        commitment_date
    )

    completed = safe_date(
        completed_date
    )

    today = pd.Timestamp.today().normalize()

    if pd.isna(commitment):

        return (
            "Not Available",
            "NA",
            None
        )

    if not pd.isna(completed):

        delay_days = (
            completed.normalize()
            - commitment.normalize()
        ).days

        if delay_days <= 0:

            return (
                "✅ On Time",
                "ONTIME",
                delay_days
            )

        return (
            f"🔴 Delay {delay_days} Days",
            "DELAY",
            delay_days
        )

    delay_days = (
        today
        - commitment.normalize()
    ).days

    if delay_days > 0:

        return (
            f"🔴 Delay {delay_days} Days",
            "DELAY",
            delay_days
        )

    days_remaining = abs(delay_days)

    return (
        f"🟡 Pending | Due in "
        f"{days_remaining} Days",
        "PENDING",
        delay_days
    )


def get_display_value(
    row,
    column
):

    if (
        column is None
        or column not in row.index
    ):
        return None

    value = row[column]

    if pd.isna(value):
        return None

    return value


def append_source_tna_rows(
    output_rows,
    source_df,
    process_name,
    order_candidates,
    design_candidates,
    commitment_candidates,
    completed_candidates
):

    if (
        source_df is None
        or source_df.empty
    ):
        return

    order_column = first_existing_column(
        source_df,
        order_candidates
    )

    design_column = first_existing_column(
        source_df,
        design_candidates
    )

    commitment_column = (
        first_existing_column(
            source_df,
            commitment_candidates
        )
    )

    completed_column = (
        first_existing_column(
            source_df,
            completed_candidates
        )
    )

    if commitment_column is None:
        return

    buyer_column = first_existing_column(
        source_df,
        ["Buyer", "Buyer No", "BUYER NO", "BUYER"],
    )
    design_name_column = first_existing_column(
        source_df,
        ["Design name", "Design Name", "DESIGN NAME", "STYLE", "Description"],
    )
    card_column = first_existing_column(
        source_df,
        ["Card No", "CARD NO", "Card Number"],
    )
    count_column = first_existing_column(
        source_df,
        ["Count", "Count / Construction", "Construction"],
    )
    quantity_column = first_existing_column(
        source_df,
        [
            "Order qty", "Order Qty", "Qty Required", "PO QTY",
            "QNTY IN MTRS", "Order Quantity", "Quantity",
        ],
    )
    yarn_status_column = first_existing_column(
        source_df,
        ["Yarn", "Yarn status", "YARN STATUS"],
    )
    completed_quantity_column = first_existing_column(
        source_df,
        [
            "Rec Kgs/Bun", "Wvg received qty", "Process recd",
            "DYED & Print FABRIC RECEIVED QNTY", "PACKED QTY",
        ],
    )
    owner_column = first_existing_column(
        source_df,
        [
            "Dyed By", "Controller", "Weaving unit", "SUPPLIER",
            "Supplier", "Process owner", "Owner",
        ],
    )
    pp_meeting_column = first_existing_column(
        source_df,
        [
            "PP Meeting Date", "PP meeting date", "PP MEETING DATE",
            "Initial PP date",
        ],
    )
    pp_commitment_column = first_existing_column(
        source_df,
        [
            "PP meeting commitment date", "PP meeting commit date",
            "PP Meeting Commitment", "PP MEETING COMMITMENT",
            "PPM COMMITMENT",
        ],
    )
    location_column = first_existing_column(
        source_df,
        ["Location", "Cutting unit", "Sewing unit", "Pack location"],
    )
    revised_commitment_column = first_existing_column(
        source_df,
        [
            "Revised Committed date", "REVISED PPM COMMITMENT",
            "Revised commitment date",
        ],
    )

    for _, row in source_df.iterrows():

        order_value = get_display_value(
            row,
            order_column
        )

        design_value = get_display_value(
            row,
            design_column
        )

        commitment_value = (
            get_display_value(
                row,
                commitment_column
            )
        )

        completed_value = (
            get_display_value(
                row,
                completed_column
            )
        )

        status, status_type, delay_days = (
            get_tna_status(
                commitment_value,
                completed_value
            )
        )

        # Yarn: any non-date entry in Recd date (e.g. USE IN OLD STOCK)
        # still means the yarn is received, so it is not pending or delayed.
        if (
            process_name == "YARN"
            and completed_value is not None
            and str(completed_value).strip() != ""
            and pd.isna(safe_date(completed_value))
        ):
            status, status_type, delay_days = (
                "✅ On Time",
                "ONTIME",
                0,
            )

        output_rows.append(
            {
                "Order": (
                    str(order_value)
                    if order_value is not None
                    else "Not Available"
                ),
                "Design": (
                    str(design_value)
                    if design_value is not None
                    else "Not Available"
                ),
                "Process": process_name,
                "Commitment Date":
                    safe_date(
                        commitment_value
                    ),
                "Completed Date":
                    safe_date(
                        completed_value
                    ),
                "Buyer": get_display_value(row, buyer_column),
                "Design Name": get_display_value(row, design_name_column),
                "Card No": get_display_value(row, card_column),
                "Count": get_display_value(row, count_column),
                "Quantity": get_display_value(row, quantity_column),
                "Yarn Status": get_display_value(row, yarn_status_column),
                "Completed Qty": get_display_value(
                    row,
                    completed_quantity_column,
                ),
                "Owner": get_display_value(row, owner_column),
                "Location": get_display_value(row, location_column),
                "PP Meeting Date": safe_date(
                    get_display_value(row, pp_meeting_column)
                ),
                "PP Commitment": safe_date(
                    get_display_value(row, pp_commitment_column)
                ),
                "Latest Revised Commitment": safe_date(
                    get_display_value(row, revised_commitment_column)
                ),
                "Status": status,
                "_STATUS_TYPE": status_type,
                "_DELAY_DAYS": delay_days,
            }
        )


def append_master_tna_rows(
    output_rows,
    master_records,
    process_name,
    commitment_candidates,
    completed_candidates
):

    append_source_tna_rows(
        output_rows=output_rows,
        source_df=master_records,
        process_name=process_name,
        order_candidates=[
            "ORDER NO"
        ],
        design_candidates=[
            "DESIGN NO",
            "DESIGN NAME"
        ],
        commitment_candidates=(
            commitment_candidates
        ),
        completed_candidates=(
            completed_candidates
        )
    )


# =========================================================
# DESIGN-WISE TNA
# =========================================================

def build_design_tna(results):

    rows = []

    master_records = results["master"]


    # -------------------------
    # YARN
    # -------------------------

    append_source_tna_rows(
        output_rows=rows,
        source_df=results["yarn"],
        process_name="YARN",
        order_candidates=[
            "Order No",
            "Order no",
            "ORDER NO"
        ],
        design_candidates=[
            "Design No",
            "Design no",
            "Description",
            "Details"
        ],
        commitment_candidates=[
            "Yarn commitment",
            "Committed date",
            "Requirement date"
        ],
        completed_candidates=[
            "Recd date",
            "Received date"
        ]
    )


    # -------------------------
    # YARN DYEING
    # -------------------------

    append_source_tna_rows(
        output_rows=rows,
        source_df=results["yd"],
        process_name="YD",
        order_candidates=[
            "Order no",
            "Order No"
        ],
        design_candidates=[
            "Design no",
            "Design No",
            "Card No",
            "Colour"
        ],
        commitment_candidates=[
            "Revised Committed date",
            "PP meeting commitment date",
            "Committed date"
        ],
        completed_candidates=[
            "Dyed Yarn received date",
            "Yarn Dyed received date",
            "Received date"
        ]
    )


    # -------------------------
    # YD WEAVING
    # -------------------------

    append_source_tna_rows(
        output_rows=rows,
        source_df=results["yd_wvg"],
        process_name="YD WEAVING",
        order_candidates=[
            "Order No",
            "Order no"
        ],
        design_candidates=[
            "Design no",
            "Design No",
            "Design name"
        ],
        commitment_candidates=[
            "Weaving commitment date",
            "Committed date",
            "Warping Plan"
        ],
        completed_candidates=[
            "Weaving completion date",
            "Wvg completion date",
            "Fabric received date"
        ]
    )


    # -------------------------
    # WASHING / SANFO
    # -------------------------

    yd_wvg_records = results[
        "yd_wvg"
    ].copy()

    if not yd_wvg_records.empty:

        process_column = (
            first_existing_column(
                yd_wvg_records,
                ["Process"]
            )
        )

        if process_column is not None:

            process_mask = (
                yd_wvg_records[
                    process_column
                ]
                .fillna("")
                .astype(str)
                .str.upper()
                .str.contains(
                    (
                        "WASH|WASHING|SANFO|"
                        "SOFTENER|SOFTNER"
                    ),
                    regex=True,
                    na=False
                )
            )

            washing_records = (
                yd_wvg_records[
                    process_mask
                ].copy()
            )

            append_source_tna_rows(
                output_rows=rows,
                source_df=washing_records,
                process_name=
                    "WASHING / SANFO",
                order_candidates=[
                    "Order No",
                    "Order no"
                ],
                design_candidates=[
                    "Design no",
                    "Design No",
                    "Design name"
                ],
                commitment_candidates=[
                    "Process commitment date",
                    "Committed date",
                    "Process Plan"
                ],
                completed_candidates=[
                    "Process completion date",
                    "Process recd date",
                    "Completed date"
                ]
            )


    # -------------------------
    # GREIGE
    # -------------------------

    if not results[
        "greige_current"
    ].empty:

        greige_records = results[
            "greige_current"
        ].copy()

    else:

        greige_records = results[
            "greige_completed"
        ].copy()

    append_source_tna_rows(
        output_rows=rows,
        source_df=greige_records,
        process_name="GREIGE",
        order_candidates=[
            "Work order number",
            "Order No",
            "Order no"
        ],
        design_candidates=[
            "Design No",
            "Design no",
            "Quality",
            "Fab Size"
        ],
        commitment_candidates=[
            "Kora Commitment Date",
            "Kora Commitmen date",
            "Commitment Date",
            "COMMITMENT DATE"
        ],
        completed_candidates=[
            "Received Date",
            "Fab received date",
            "Actual received date"
        ]
    )


    # -------------------------
    # FDFP
    # -------------------------

    append_source_tna_rows(
        output_rows=rows,
        source_df=results["fdfp"],
        process_name="FDFP",
        order_candidates=[
            "PO NO",
            "Order No",
            "Order no"
        ],
        design_candidates=[
            "DESIGN NO",
            "DESIGN NO.",
            "Design No",
            "DESIGN"
        ],
        commitment_candidates=[
            "REVISED PPM COMMITMENT",
            "PPC DATE",
            (
                "Purchase/Stock/ "
                "Weaving Comit Date"
            )
        ],
        completed_candidates=[
            (
                "DYED & Print FABRIC "
                "RECEIVED DATE"
            ),
            "FABRIC RECEIVED DATE",
            "Actual received date"
        ]
    )


    # -------------------------
    # WAREHOUSE
    # -------------------------

    append_master_tna_rows(
        output_rows=rows,
        master_records=master_records,
        process_name="WAREHOUSE",
        commitment_candidates=[
            "WH COMMIT DATE"
        ],
        completed_candidates=[
            "WH ACTUAL ISSUE DATE"
        ]
    )


    # -------------------------
    # CUTTING
    # -------------------------

    append_master_tna_rows(
        output_rows=rows,
        master_records=master_records,
        process_name="CUTTING",
        commitment_candidates=[
            "CUTTING COMMIT DATE"
        ],
        completed_candidates=[
            "CUTTING ACTUAL COM DATE"
        ]
    )


    # -------------------------
    # SEWING
    # -------------------------

    append_master_tna_rows(
        output_rows=rows,
        master_records=master_records,
        process_name="SEWING",
        commitment_candidates=[
            "SEW COMMIT DATE"
        ],
        completed_candidates=[
            "SEW ACTUAL COMMIT DATE"
        ]
    )


    # -------------------------
    # CHECKING
    # -------------------------

    append_master_tna_rows(
        output_rows=rows,
        master_records=master_records,
        process_name="CHECKING",
        commitment_candidates=[
            "CK PK COMMIT DATE"
        ],
        completed_candidates=[
            "CK PK ACTUAL COM DATE",
            "CK ACTUAL COMMIT DATE"
        ]
    )


    # -------------------------
    # FILLING
    # -------------------------

    append_master_tna_rows(
        output_rows=rows,
        master_records=master_records,
        process_name="FILLING",
        commitment_candidates=[
            "FILLING ACTUAL COMMIT DATE"
        ],
        completed_candidates=[
            "FILLING ACTUAL COMMIT DATE"
        ]
    )


    # -------------------------
    # PACKING
    # -------------------------

    append_master_tna_rows(
        output_rows=rows,
        master_records=master_records,
        process_name="PACKING",
        commitment_candidates=[
            "CK PK COMMIT DATE"
        ],
        completed_candidates=[
            "PACK ACTUAL COMMIT DATE",
            "CK PK ACTUAL COM DATE"
        ]
    )


    if not rows:
        return pd.DataFrame(
            columns=[
                "Order",
                "Design",
                "Process",
                "Commitment Date",
                "Completed Date",
                "Status"
            ]
        )

    tna_df = pd.DataFrame(rows)

    tna_df = tna_df.drop_duplicates(
        subset=[
            "Order",
            "Design",
            "Process",
            "Commitment Date",
            "Completed Date"
        ]
    )

    return tna_df


# =========================================================
# ORDER/PROCESS TNA SUMMARY
# =========================================================

def build_tna_summary(
    design_tna_df
):

    if design_tna_df.empty:

        return pd.DataFrame(
            columns=[
                "Order",
                "Design",
                "Process",
                "Commitment Date",
                "Completed Date",
                "Status"
            ]
        )

    rows = []

    group_columns = [
        "Order",
        "Process"
    ]

    for (
        order_no,
        process_name
    ), group in design_tna_df.groupby(
        group_columns,
        dropna=False
    ):

        commitment_values = (
            group["Commitment Date"]
            .dropna()
        )

        latest_commitment = (
            commitment_values.max()
            if not commitment_values.empty
            else pd.NaT
        )

        completed_values = (
            group["Completed Date"]
            .dropna()
        )

        all_completed = (
            len(completed_values)
            ==
            len(group)
            and len(group) > 0
        )

        latest_completed = (
            completed_values.max()
            if all_completed
            else pd.NaT
        )

        delayed_rows = group[
            group["_STATUS_TYPE"]
            == "DELAY"
        ]

        pending_rows = group[
            group["_STATUS_TYPE"]
            == "PENDING"
        ]

        if not delayed_rows.empty:

            max_delay = (
                pd.to_numeric(
                    delayed_rows[
                        "_DELAY_DAYS"
                    ],
                    errors="coerce"
                )
                .dropna()
                .max()
            )

            status = (
                f"🔴 Delay "
                f"{int(max_delay)} Days"
            )

            status_type = "DELAY"

        elif not pending_rows.empty:

            status = "🟡 Pending"
            status_type = "PENDING"

        else:

            status = "✅ On Time"
            status_type = "ONTIME"

        rows.append(
            {
                "Order": order_no,
                "Design": "ALL",
                "Process": process_name,
                "Commitment Date":
                    latest_commitment,
                "Completed Date":
                    latest_completed,
                "Status": status,
                "_STATUS_TYPE": status_type,
            }
        )

    return pd.DataFrame(rows)


TNA_WORKSPACE_INDEX = [
    "YARN",
    "YD IN",
    "YD OSD",
    "YD WVG IN",
    "YDWVG OSW",
    "GREIGE",
    "FDFP APM",
    "FDFP OUTSIDE",
    "OTHER PROCESS",
    "CUT TO PACK BY LOCATION WISE",
]


def _tna_workspace_entity_key(order_no, design_no, process):
    return "|".join(
        [
            normalize_order_number(order_no),
            normalize_text(design_no),
            normalize_text(process),
        ]
    )


def _build_tna_workspace_data(results):
    source = build_design_tna(results)
    if source.empty:
        return source

    overrides = load_tna_commitments()
    source = source.copy()
    source["_ENTITY_KEY"] = source.apply(
        lambda row: _tna_workspace_entity_key(
            row["Order"],
            row["Design"],
            row["Process"],
        ),
        axis=1,
    )
    source = source.drop_duplicates(
        subset=["_ENTITY_KEY"],
        keep="last",
    ).copy()

    if "PP Commitment" not in source.columns:
        source["PP Commitment"] = pd.NaT
    if "PP Meeting Date" not in source.columns:
        source["PP Meeting Date"] = pd.NaT
    original_commitments = pd.to_datetime(
        source["Commitment Date"],
        errors="coerce",
    )
    pp_commitments = pd.to_datetime(
        source["PP Commitment"],
        errors="coerce",
    )
    source["PP Meeting Commitment"] = pp_commitments.where(
        pp_commitments.notna(),
        original_commitments,
    )

    # Fill PP Meeting Date from the master sheet when the process sheet
    # has no such column.
    master_pp = results.get("master")
    if (
        master_pp is not None
        and not master_pp.empty
        and "PP MEETING DATE" in master_pp.columns
        and "ORDER NO" in master_pp.columns
    ):
        pp_by_order = (
            pd.DataFrame(
                {
                    "key": master_pp["ORDER NO"].map(normalize_order_number),
                    "pp": pd.to_datetime(
                        master_pp["PP MEETING DATE"],
                        errors="coerce",
                    ),
                }
            )
            .dropna(subset=["pp"])
            .groupby("key")["pp"]
            .max()
        )
        fallback = source["Order"].map(normalize_order_number).map(pp_by_order)
        source["PP Meeting Date"] = pd.to_datetime(
            source["PP Meeting Date"],
            errors="coerce",
        )
        source["PP Meeting Date"] = source["PP Meeting Date"].where(
            source["PP Meeting Date"].notna(),
            fallback,
        )
    source["Latest Revised Commitment"] = pd.to_datetime(
        source["Latest Revised Commitment"],
        errors="coerce",
    )
    source["Feedback"] = ""
    current_commitments = []
    for _, row in source.iterrows():
        override = overrides.get(row["_ENTITY_KEY"])
        saved_commitment = (
            pd.to_datetime(override["revised_commitment"], errors="coerce")
            if override
            else pd.NaT
        )
        if pd.notna(saved_commitment):
            current_commitments.append(saved_commitment)
            source.at[row.name, "Latest Revised Commitment"] = saved_commitment
            source.at[row.name, "Feedback"] = override["feedback"]
        elif pd.notna(row["Latest Revised Commitment"]):
            current_commitments.append(row["Latest Revised Commitment"])
        else:
            current_commitments.append(row["PP Meeting Commitment"])
    source["Current Commitment"] = current_commitments

    status_rows = [
        get_tna_status(row["Current Commitment"], row["Completed Date"])
        for _, row in source.iterrows()
    ]
    source["Status"] = [status[0] for status in status_rows]
    source["_STATUS_TYPE"] = [status[1] for status in status_rows]
    source["_DELAY_DAYS"] = [status[2] for status in status_rows]
    group_today = pd.Timestamp.today().normalize()

    def _status_group(commitment, completed):
        commitment = pd.to_datetime(commitment, errors="coerce")
        completed = pd.to_datetime(completed, errors="coerce")
        if pd.isna(commitment):
            return "Yet to commit"
        if pd.isna(completed):
            if group_today > commitment.normalize():
                return "Pending over due"
            return "Pending on track"
        if completed.normalize() > commitment.normalize():
            return "Completed in delay"
        return "Completed on time"

    source["Status Group"] = [
        _status_group(commitment, completed)
        for commitment, completed in zip(
            source["Current Commitment"],
            source["Completed Date"],
        )
    ]
    today = pd.Timestamp.today().normalize()
    source["Ageing Days"] = [
        max(0, int((today - commitment.normalize()).days))
        if pd.isna(completed) and pd.notna(commitment)
        else max(0, int(delay_days))
        if pd.notna(delay_days)
        else 0
        for commitment, completed, delay_days in zip(
            source["Current Commitment"],
            source["Completed Date"],
            source["_DELAY_DAYS"],
        )
    ]
    source["Order"] = source["Order"].fillna("Not Available").astype(str)
    source["Design"] = source["Design"].fillna("Not Available").astype(str)
    for column in [
        "Buyer",
        "Design Name",
        "Card No",
        "Count",
        "Quantity",
        "Yarn Status",
        "Completed Qty",
        "Owner",
        "Location",
    ]:
        source[column] = source[column].fillna("").astype(str).str.strip()
    return source


def _tna_workspace_category_mask(source, category):
    process = source["Process"].fillna("").astype(str).str.strip().str.upper()
    owner = source["Owner"].fillna("").astype(str).str.strip().str.upper()
    if category == "YARN":
        return process.eq("YARN")
    if category == "YD IN":
        return process.eq("YD") & owner.eq("APM")
    if category == "YD OSD":
        return process.eq("YD") & owner.ne("APM")
    if category == "YD WVG IN":
        return process.eq("YD WEAVING") & owner.str.contains(
            "A4|RAGUPATHI", na=False, regex=True
        )
    if category == "YDWVG OSW":
        return process.eq("YD WEAVING") & ~owner.str.contains(
            "A4|RAGUPATHI", na=False, regex=True
        )
    if category == "GREIGE":
        return process.eq("GREIGE")
    if category == "FDFP APM":
        return process.eq("FDFP") & owner.eq("APM")
    if category == "FDFP OUTSIDE":
        return process.eq("FDFP") & owner.ne("APM")
    if category == "CUT TO PACK BY LOCATION WISE":
        return process.isin(["CUTTING", "CHECKING", "FILLING", "PACKING"])
    if category == "OTHER PROCESS":
        known_processes = {
            "YARN",
            "YD",
            "YD WEAVING",
            "GREIGE",
            "FDFP",
            "CUTTING",
            "CHECKING",
            "FILLING",
            "PACKING",
        }
        return ~process.isin(known_processes)
    raise ValueError(f"Unknown TNA workspace category: {category}")
# =========================================================
# SOURCE DASHBOARD CONFIG
# =========================================================

SOURCE_CONFIG = {
    "MASTER": {
        "df": lambda: master_df,
        "qty_col": "PO QTY",
        "group_col": "BUYER NO"
    },

    "YARN": {
        "df": lambda: yarn_df,
        "required_cols": [
            "Qty Required",
            "Order qty",
        ],
        "completed_cols": [
            "Recd qty",
            "Received Qty",
        ]
    },

    "YD": {
        "df": lambda: yd_df,
    },

    "YD WEAVING": {
        "df": lambda: yd_wvg_df,
    },

    "GREIGE CURRENT": {
        "df": lambda: greige_current_df,
    },

    "GREIGE COMPLETED": {
        "df": lambda: greige_completed_df,
    },

    "FDFP": {
        "df": lambda: fdfp_df,
    },

    "CUT TO PACK": {
        "df": lambda: master_df,
    }
}
def build_source_kpis(df):

    if df is None or df.empty:
        return {}

    kpis = {}

    kpis["Rows"] = len(df)

    for col in [
        "BUYER NO",
        "BUYER"
    ]:
        if col in df.columns:
            kpis["Buyers"] = df[col].nunique()
            break

    if "ORDER NO" in df.columns:
        kpis["Orders"] = df["ORDER NO"].nunique()

    if "DESIGN NO" in df.columns:
        kpis["Designs"] = df["DESIGN NO"].nunique()

    return kpis
def render_source_charts(df):

    if df.empty:
        st.info("No data available")
        return

    display_df = make_unique_display_columns(df)
    numeric_cols = (
        display_df.select_dtypes(include="number")
        .columns
        .tolist()
    )

    if not numeric_cols:
        st.info("No numeric columns available")
        return

    selected_col = st.selectbox(
        "Chart Measure",
        numeric_cols
    )

    st.bar_chart(
        display_df[selected_col]
        .head(20)
    )


def make_unique_display_columns(df):

    display_df = df.copy()
    seen = {}
    unique_columns = []

    for column in display_df.columns.astype(str):
        occurrence = seen.get(column, 0) + 1
        seen[column] = occurrence
        unique_columns.append(
            column
            if occurrence == 1
            else f"{column} ({occurrence})"
        )

    display_df.columns = unique_columns
    return display_df

def render_source_table(df):

    hidden_cols = [
        c for c in df.columns
        if str(c).startswith("_")
    ]

    display_df = (
        df.drop(
            columns=hidden_cols,
            errors="ignore"
        )
    )
    display_df = make_unique_display_columns(
        display_df
    )

    st.dataframe(
        display_df,
        width="stretch",
        hide_index=True
    )


def filter_dashboard_master(
    selected_buyers,
    selected_processes,
    selected_delivery_month,
):

    filtered = master_df
    buyer_column = first_existing_column(
        filtered,
        ["BUYER NO", "BUYER"]
    )

    if selected_buyers and "ALL" not in selected_buyers:
        if buyer_column is None:
            return filtered.iloc[0:0].copy()
        filtered = filtered[
            filtered[buyer_column]
            .astype(str)
            .isin(selected_buyers)
        ]

    if selected_processes and "ALL" not in selected_processes:
        process_mask = pd.Series(
            False,
            index=filtered.index,
        )
        for process_name in selected_processes:
            flag_column = process_flag_name(process_name)
            if flag_column in filtered.columns:
                process_mask |= filtered[flag_column].fillna(False)
        filtered = filtered[process_mask]

    if selected_delivery_month != "ALL":
        ex_factory_column = first_existing_column(
            filtered,
            ["EX FACTORY"]
        )
        if ex_factory_column is None:
            return filtered.iloc[0:0].copy()
        ex_factory = pd.to_datetime(
            filtered[ex_factory_column],
            errors="coerce"
        )
        filtered = filtered[
            ex_factory.dt.strftime("%Y-%m")
            == selected_delivery_month
        ]

    return filtered.copy()


def render_dashboard_filters(page_key):

    buyer_column = first_existing_column(
        master_df,
        ["BUYER NO", "BUYER"]
    )
    buyers = ["ALL"]
    if buyer_column is not None:
        buyers.extend(
            sorted(
                master_df[buyer_column]
                .dropna()
                .astype(str)
                .unique()
                .tolist()
            )
        )

    processes = [
        "ALL",
        "YARN",
        "YD",
        "YD WEAVING",
        "GREIGE",
        "FDFP",
        "WASHING / SANFO",
        "OTHER PROCESS",
        "CUT TO PACK",
    ]

    filter_columns = st.columns([1, 1, 1])
    selected_buyers = filter_columns[0].multiselect(
        "Buyer",
        buyers,
        default=["ALL"],
        key=f"{page_key}_buyers",
    )
    selected_processes = filter_columns[1].multiselect(
        "Process",
        processes,
        default=["ALL"],
        key=f"{page_key}_processes",
    )

    month_source = master_df
    if selected_buyers and "ALL" not in selected_buyers:
        if buyer_column is not None:
            month_source = month_source[
                month_source[buyer_column]
                .astype(str)
                .isin(selected_buyers)
            ]

    if selected_processes and "ALL" not in selected_processes:
        process_mask = pd.Series(
            False,
            index=month_source.index,
        )
        for process_name in selected_processes:
            flag_column = process_flag_name(process_name)
            if flag_column in month_source.columns:
                process_mask |= month_source[flag_column].fillna(False)
        month_source = month_source[process_mask]

    ex_factory_column = first_existing_column(
        month_source,
        ["EX FACTORY"]
    )
    delivery_months = ["ALL"]
    if ex_factory_column is not None:
        dates = pd.to_datetime(
            month_source[ex_factory_column],
            errors="coerce"
        ).dropna()
        delivery_months.extend(
            sorted(
                dates.dt.strftime("%Y-%m")
                .unique()
                .tolist(),
                reverse=True
            )
        )

    month_widget_key = f"{page_key}_delivery_month"
    if (
        st.session_state.get(month_widget_key)
        not in delivery_months
    ):
        st.session_state[month_widget_key] = "ALL"

    selected_delivery_month = filter_columns[2].selectbox(
        "Delivery Month",
        delivery_months,
        key=month_widget_key,
        format_func=lambda value: (
            pd.to_datetime(value).strftime("%B %Y")
            if value != "ALL"
            else value
        ),
    )

    return filter_dashboard_master(
        selected_buyers,
        selected_processes,
        selected_delivery_month,
    ), selected_processes


def process_wip_values(
    master_records,
    results,
    process_name,
    all_master_records,
):
    wip_values = pd.Series(
        float("nan"),
        index=master_records.index,
        dtype="float64",
    )

    if process_name == "OTHER PROCESS":
        wip_columns = [
            column
            for column in [
                first_existing_column(
                    master_records,
                    ["BEFORE VAD WIP"],
                ),
                first_existing_column(
                    master_records,
                    ["AFTER VAD WIP"],
                ),
            ]
            if column is not None
        ]
        if wip_columns:
            wip_values = (
                master_records[wip_columns]
                .apply(pd.to_numeric, errors="coerce")
                .sum(axis=1, min_count=1)
                .clip(lower=0)
            )
        return wip_values

    if process_name != "WASHING / SANFO":
        return wip_values

    source_records = results["yd_wvg"]
    if source_records.empty or "_ORDER_KEY" not in source_records.columns:
        return wip_values

    wip_column = first_existing_column(
        source_records,
        ["Process WIP"],
    )
    if wip_column is None:
        return wip_values

    source_process_column = first_existing_column(
        source_records,
        ["Process"],
    )
    if source_process_column is None:
        return wip_values

    process_text = (
        source_records[source_process_column]
        .fillna("")
        .astype(str)
        .str.upper()
    )
    process_mask = process_text.str.contains(
        "WASH|SANFO|SOFTENER|SOFTNER",
        regex=True,
        na=False,
    )

    source_wip = source_records.loc[
        process_mask,
        ["_ORDER_KEY", wip_column],
    ].copy()
    source_wip["_WIP_QTY"] = pd.to_numeric(
        source_wip[wip_column],
        errors="coerce",
    )
    source_wip = source_wip[
        source_wip["_WIP_QTY"].notna()
        & source_wip["_ORDER_KEY"].notna()
        & source_wip["_ORDER_KEY"].astype(str).ne("")
    ]
    if source_wip.empty:
        return wip_values

    wip_by_order = source_wip.groupby(
        "_ORDER_KEY"
    )["_WIP_QTY"].sum()
    all_date_column = first_existing_column(
        all_master_records,
        ["EX FACTORY"],
    )
    if (
        "_ORDER_KEY" not in all_master_records.columns
        or all_date_column is None
    ):
        return wip_values

    all_master = all_master_records.copy()
    all_master["_DELIVERY_DATE_FOR_WIP"] = pd.to_datetime(
        all_master[all_date_column],
        errors="coerce",
    )
    date_counts_by_order = all_master.groupby(
        "_ORDER_KEY",
        dropna=False,
    )["_DELIVERY_DATE_FOR_WIP"].nunique(dropna=False)
    safe_orders = set(
        date_counts_by_order[date_counts_by_order == 1].index
    )

    for order_key, order_rows in master_records.groupby(
        "_ORDER_KEY",
        dropna=False,
    ):
        if order_key not in safe_orders or order_key not in wip_by_order.index:
            continue
        wip_values.loc[order_rows.index[0]] = max(
            float(wip_by_order.loc[order_key]),
            0,
        )

    return wip_values


def build_process_delivery_bucket_data(
    filtered_master,
    process_names,
    results,
    process_summary,
    all_master_records,
):
    date_column = first_existing_column(
        filtered_master,
        ["EX FACTORY"],
    )
    balance_column = first_existing_column(
        filtered_master,
        ["BALANCE TO SHIP QTY"],
    )
    order_qty_column = first_existing_column(
        filtered_master,
        ["PO QTY"],
    )
    shipped_qty_column = first_existing_column(
        filtered_master,
        ["SHIPPED QTY"],
    )

    if date_column is None or order_qty_column is None:
        return pd.DataFrame(), pd.DataFrame()

    source = filtered_master.copy()
    source["_DELIVERY_DATE"] = pd.to_datetime(
        source[date_column],
        errors="coerce",
    )
    source["_ORDER_QTY_NUM"] = pd.to_numeric(
        source[order_qty_column],
        errors="coerce",
    ).fillna(0)
    source["_SHIPPED_QTY_NUM"] = (
        pd.to_numeric(
            source[shipped_qty_column],
            errors="coerce",
        ).fillna(0)
        if shipped_qty_column is not None
        else 0
    )
    calculated_balance = (
        source["_ORDER_QTY_NUM"] - source["_SHIPPED_QTY_NUM"]
    )
    source["_DELIVERY_BALANCE"] = (
        pd.to_numeric(
            source[balance_column],
            errors="coerce",
        )
        if balance_column is not None
        else calculated_balance
    )
    source["_DELIVERY_BALANCE"] = (
        source["_DELIVERY_BALANCE"]
        .fillna(calculated_balance)
        .clip(lower=0)
    )

    today = pd.Timestamp.today().normalize()
    source["_DELIVERY_BUCKET"] = "No delivery date"
    dated = source["_DELIVERY_DATE"].notna()
    source.loc[
        dated & (source["_DELIVERY_DATE"] < today),
        "_DELIVERY_BUCKET",
    ] = "Delayed"
    source.loc[
        dated
        & source["_DELIVERY_DATE"].between(
            today,
            today + pd.Timedelta(days=14),
        ),
        "_DELIVERY_BUCKET",
    ] = "Due in next 14 days"
    source.loc[
        dated & (source["_DELIVERY_DATE"] > today + pd.Timedelta(days=14)),
        "_DELIVERY_BUCKET",
    ] = "Later"

    bucket_order = [
        "Delayed",
        "Due in next 14 days",
        "Later",
        "No delivery date",
    ]
    summary_uom = process_summary.set_index("Process")["UOM"].to_dict()
    wip_sources = {
        "WASHING / SANFO": "YD fabrics status.xlsx (YD-Wvg: Process WIP)",
        "OTHER PROCESS": (
            "OVER ALL MEETING FILE.xlsx "
            "(BEFORE VAD WIP / AFTER VAD WIP)"
        ),
    }
    chart_rows = []
    table_rows = []

    for process_name in process_names:
        flag_column = process_flag_name(process_name)
        if flag_column not in source.columns:
            continue
        process_records = source[
            source[flag_column].fillna(False)
        ].copy()
        if process_records.empty:
            continue

        process_records["_WIP_QTY"] = process_wip_values(
            process_records,
            results,
            process_name,
            all_master_records,
        )
        for bucket in bucket_order:
            bucket_records = process_records[
                process_records["_DELIVERY_BUCKET"] == bucket
            ]
            balance_qty = bucket_records[
                "_DELIVERY_BALANCE"
            ].sum()
            wip_qty = bucket_records["_WIP_QTY"].sum(min_count=1)
            chart_rows.append(
                {
                    "Process": process_name,
                    "Delivery Window": bucket,
                    "Delivery Balance Qty": balance_qty,
                    "Source WIP Qty": (
                        wip_qty if pd.notna(wip_qty) else None
                    ),
                    "WIP UOM": (
                        summary_uom.get(process_name, "Not Available")
                        if pd.notna(wip_qty)
                        else "Not Available"
                    ),
                }
            )
            table_rows.append(
                {
                    "Process": process_name,
                    "Delivery Window": bucket,
                    "Delivery Balance Qty": balance_qty,
                    "Source WIP Qty": (
                        wip_qty
                        if pd.notna(wip_qty)
                        else "Not Available"
                    ),
                    "WIP UOM": (
                        summary_uom.get(process_name, "Not Available")
                        if pd.notna(wip_qty)
                        else "Not Available"
                    ),
                    "WIP Source": wip_sources.get(
                        process_name,
                        "Not Available in source files",
                    ),
                }
            )

    return pd.DataFrame(chart_rows), pd.DataFrame(table_rows)


def build_shipment_date_details(filtered_master, process_names):
    actual_shipped_column = first_existing_column(
        filtered_master,
        ["ACTUAL SHIPPED DATE"],
    )
    planned_delivery_column = first_existing_column(
        filtered_master,
        ["EX FACTORY"],
    )
    order_qty_column = first_existing_column(
        filtered_master,
        ["PO QTY"],
    )
    shipped_qty_column = first_existing_column(
        filtered_master,
        ["SHIPPED QTY"],
    )
    balance_column = first_existing_column(
        filtered_master,
        ["BALANCE TO SHIP QTY"],
    )

    if actual_shipped_column is None:
        return pd.DataFrame()

    source = filtered_master.copy()
    source["_ACTUAL_SHIPMENT_DATE"] = pd.to_datetime(
        source[actual_shipped_column],
        errors="coerce",
    )
    source["_PLANNED_DELIVERY_DATE"] = (
        pd.to_datetime(
            source[planned_delivery_column],
            errors="coerce",
        )
        if planned_delivery_column is not None
        else pd.NaT
    )
    source["_SHIPPED_QTY_NUM"] = (
        pd.to_numeric(
            source[shipped_qty_column],
            errors="coerce",
        ).fillna(0)
        if shipped_qty_column is not None
        else 0
    )
    order_qty = (
        pd.to_numeric(
            source[order_qty_column],
            errors="coerce",
        ).fillna(0)
        if order_qty_column is not None
        else 0
    )
    source["_PROCESS_QTY_NUM"] = order_qty
    source["_DELIVERY_BALANCE"] = (
        pd.to_numeric(
            source[balance_column],
            errors="coerce",
        )
        if balance_column is not None
        else order_qty - source["_SHIPPED_QTY_NUM"]
    )
    source["_DELIVERY_BALANCE"] = (
        source["_DELIVERY_BALANCE"]
        .fillna(order_qty - source["_SHIPPED_QTY_NUM"])
        .clip(lower=0)
    )
    rows = []
    for process_name in process_names:
        flag_column = process_flag_name(process_name)
        if flag_column not in source.columns:
            continue
        process_records = source[
            source[flag_column].fillna(False)
        ].copy()
        if process_records.empty:
            continue
        process_records["_PROCESS"] = process_name
        process_records["_SKU"] = (
            process_records["_MATCH_KEY"]
            .replace("", pd.NA)
        )
        if "_ORDER_KEY" not in process_records.columns:
            process_records["_ORDER_KEY"] = ""
        rows.append(process_records)

    if not rows:
        return pd.DataFrame()

    shipment_records = pd.concat(rows, ignore_index=True)
    result = (
        shipment_records        .groupby(
            ["_ACTUAL_SHIPMENT_DATE", "_PROCESS"],
            dropna=False,
        )
        .agg(
            Orders=("_ORDER_KEY", "nunique"),
            SKUs=("_SKU", "nunique"),
            **{
                "Process Qty": ("_PROCESS_QTY_NUM", "sum"),
                "Completed Qty": ("_SHIPPED_QTY_NUM", "sum"),
                "Balance Qty": ("_DELIVERY_BALANCE", "sum"),
                "Planned Delivery Date": ("_PLANNED_DELIVERY_DATE", "min"),
            },
        )
        .reset_index()
        .rename(
            columns={
                "_ACTUAL_SHIPMENT_DATE": "Actual Shipment Date",
                "_PROCESS": "Process",
            }
        )
        .sort_values(
            ["Actual Shipment Date", "Process"],
            ascending=[False, True],
        )
    )
    result["Actual Shipment Date"] = pd.to_datetime(
        result["Actual Shipment Date"],
        errors="coerce",
    ).dt.strftime("%d %b %Y")
    result["Actual Shipment Date"] = result[
        "Actual Shipment Date"
    ].fillna("Not shipped / no actual date")
    result["Planned Delivery Date"] = pd.to_datetime(
        result["Planned Delivery Date"],
        errors="coerce",
    ).dt.strftime("%d %b %Y")
    result["Planned Delivery Date"] = result[
        "Planned Delivery Date"
    ].fillna("Not Available")
    result.insert(1, "Source File", "OVER ALL MEETING FILE.xlsx")
    result.insert(3, "UOM", "Pcs")
    return result


CUT_TO_PACK_STAGE_CONFIG = {
    "Cutting": {
        "completed_column": ["CUTTING QTY"],
        "previous_column": ["WH QTY"],
    },
    "Sewing": {
        "completed_column": ["STITCHED QTY"],
        "previous_column": ["CUTTING QTY"],
    },
    "Filling": {
        "completed_column": ["FILLING QTY"],
        "previous_column": ["STITCHED QTY"],
    },
    "Checking": {
        "completed_column": ["CHECKED QTY"],
        "previous_column": ["FILLING QTY"],
    },
    "Packing": {
        "completed_column": ["PACKED QTY"],
        "previous_column": ["CHECKED QTY"],
    },
}

CUT_TO_PACK_BUCKET_COLORS = {
    "Completed": "#5F8F59",
    "Previous stage complete, current stage pending": "#A6C49F",
    "WH received, cutting pending": "#A6C49F",
    "WH received, earlier stages pending": "#6D8FB6",
    "Delayed, yet to receive": "#C47E91",
    "On track, yet to receive": "#B89A5A",
    "Delivery date unavailable": "#87919B",
}


def build_cut_to_pack_stage_buckets(
    source_records,
    stage_name,
    period_dimension,
):
    if stage_name not in CUT_TO_PACK_STAGE_CONFIG:
        raise ValueError(f"Unsupported Cut to Pack stage: {stage_name}")

    config = CUT_TO_PACK_STAGE_CONFIG[stage_name]
    order_column = first_existing_column(
        source_records,
        ["PO QTY"],
    )
    date_column = first_existing_column(
        source_records,
        ["EX FACTORY"],
    )
    warehouse_column = first_existing_column(
        source_records,
        ["WH QTY"],
    )
    completed_column = first_existing_column(
        source_records,
        config["completed_column"],
    )
    previous_column = first_existing_column(
        source_records,
        config["previous_column"],
    )

    required_columns = {
        "PO QTY": order_column,
        "EX FACTORY": date_column,
        "WH QTY": warehouse_column,
        f"{stage_name} completed quantity": completed_column,
        f"{stage_name} previous-stage quantity": previous_column,
    }
    missing_columns = [
        name for name, column in required_columns.items()
        if column is None
    ]
    if missing_columns:
        raise KeyError(
            "Missing Cut to Pack source columns: "
            + ", ".join(missing_columns)
        )

    stage_data = source_records.copy()
    stage_data["_ORDER_QTY"] = (
        pd.to_numeric(stage_data[order_column], errors="coerce")
        .fillna(0)
        .clip(lower=0)
    )
    stage_data["_WH_RECEIVED_QTY"] = (
        pd.to_numeric(stage_data[warehouse_column], errors="coerce")
        .fillna(0)
        .clip(lower=0)
        .clip(upper=stage_data["_ORDER_QTY"])
    )
    stage_data["_STAGE_COMPLETED_QTY"] = (
        pd.to_numeric(stage_data[completed_column], errors="coerce")
        .fillna(0)
        .clip(lower=0)
        .clip(upper=stage_data["_ORDER_QTY"])
    )
    stage_data["_PREVIOUS_STAGE_QTY"] = (
        pd.to_numeric(stage_data[previous_column], errors="coerce")
        .fillna(0)
        .clip(lower=0)
        .clip(upper=stage_data["_ORDER_QTY"])
    )
    stage_data["_PREVIOUS_STAGE_QTY"] = stage_data[
        ["_PREVIOUS_STAGE_QTY", "_STAGE_COMPLETED_QTY"]
    ].max(axis=1)
    stage_data["_RECEIVED_TO_FLOW_QTY"] = stage_data[
        ["_WH_RECEIVED_QTY", "_PREVIOUS_STAGE_QTY"]
    ].max(axis=1)

    if stage_name == "Cutting":
        stage_data["_RECEIVED_TO_FLOW_QTY"] = stage_data[
            ["_RECEIVED_TO_FLOW_QTY", "_STAGE_COMPLETED_QTY"]
        ].max(axis=1)
        stage_data["WH received, cutting pending"] = (
            stage_data["_RECEIVED_TO_FLOW_QTY"]
            - stage_data["_STAGE_COMPLETED_QTY"]
        ).clip(lower=0)
    else:
        stage_data["Previous stage complete, current stage pending"] = (
            stage_data["_PREVIOUS_STAGE_QTY"]
            - stage_data["_STAGE_COMPLETED_QTY"]
        ).clip(lower=0)
        stage_data["WH received, earlier stages pending"] = (
            stage_data["_RECEIVED_TO_FLOW_QTY"]
            - stage_data["_PREVIOUS_STAGE_QTY"]
        ).clip(lower=0)

    stage_data["Completed"] = stage_data["_STAGE_COMPLETED_QTY"]
    stage_data["_YET_TO_RECEIVE_QTY"] = (
        stage_data["_ORDER_QTY"]
        - stage_data["_RECEIVED_TO_FLOW_QTY"]
    ).clip(lower=0)
    today = pd.Timestamp.today().normalize()
    stage_data["_DELIVERY_DATE"] = pd.to_datetime(
        stage_data[date_column],
        errors="coerce",
    )
    stage_data.loc[
        stage_data["_DELIVERY_DATE"] < pd.Timestamp("2000-01-01"),
        "_DELIVERY_DATE",
    ] = pd.NaT
    delayed = (
        stage_data["_DELIVERY_DATE"].notna()
        & (stage_data["_DELIVERY_DATE"] < today)
    )
    on_track = (
        stage_data["_DELIVERY_DATE"].notna()
        & (stage_data["_DELIVERY_DATE"] >= today)
    )
    no_date = stage_data["_DELIVERY_DATE"].isna()
    stage_data["Delayed, yet to receive"] = (
        stage_data["_YET_TO_RECEIVE_QTY"].where(delayed, 0)
    )
    stage_data["On track, yet to receive"] = (
        stage_data["_YET_TO_RECEIVE_QTY"].where(on_track, 0)
    )
    stage_data["Delivery date unavailable"] = (
        stage_data["_YET_TO_RECEIVE_QTY"].where(no_date, 0)
    )

    if period_dimension == "Month":
        stage_data["_PERIOD_START"] = (
            stage_data["_DELIVERY_DATE"]
            .dt.to_period("M")
            .dt.start_time
        )
        stage_data["Period"] = (
            stage_data["_PERIOD_START"].dt.strftime("%b %Y")
        ).fillna("No delivery date")
    elif period_dimension == "Week":
        week_period = stage_data["_DELIVERY_DATE"].dt.to_period("W-SUN")
        stage_data["_PERIOD_START"] = week_period.dt.start_time
        week_end = week_period.dt.end_time.dt.normalize()
        stage_data["Period"] = (
            stage_data["_PERIOD_START"].dt.strftime("%d %b")
            + " - "
            + week_end.dt.strftime("%d %b %Y")
        ).fillna("No delivery date")
    else:
        raise ValueError(
            f"Unsupported Cut to Pack period dimension: {period_dimension}"
        )

    bucket_columns = [
        "Completed",
        "Previous stage complete, current stage pending",
        "WH received, earlier stages pending",
        "WH received, cutting pending",
        "Delayed, yet to receive",
        "On track, yet to receive",
        "Delivery date unavailable",
    ]
    bucket_columns = [
        column for column in bucket_columns
        if column in stage_data.columns
    ]
    period_rows = (
        stage_data.groupby(
            ["Period", "_PERIOD_START"],
            dropna=False,
        )[bucket_columns]
        .sum()
        .reset_index()
        .sort_values(
            ["_PERIOD_START", "Period"],
            na_position="last",
        )
    )
    if "No delivery date" in period_rows["Period"].values:
        period_rows["_PERIOD_SORT"] = period_rows["_PERIOD_START"].fillna(
            pd.Timestamp.max
        )
        period_rows = period_rows.sort_values(
            ["_PERIOD_SORT", "Period"]
        ).drop(columns="_PERIOD_SORT")

    overall = {
        "Period": "Overall",
        "_PERIOD_START": pd.NaT,
        **stage_data[bucket_columns].sum().to_dict(),
    }
    return pd.concat(
        [period_rows, pd.DataFrame([overall])],
        ignore_index=True,
    ), stage_data


CUT_TO_PACK_PROCESS_OPTIONS = [
    "Cutting",
    "Sewing",
    "Filling",
    "Other Process",
    "Ring",
    "Baby O/L",
    "Embroidery",
    "Hole Stitch",
    "Washing",
    "Fabric washing",
]

CUT_TO_PACK_PROCESS_PATTERNS = {
    "Other Process": (
        r"RING|BABY\s*(?:O\s*/?\s*L|O\s*LOCK|OVER\s*LOCK)|EMB|HOLE|"
        r"TASSEL|FRING|KNOT|TUCK|QUILT|BUTTON|LACE|PICOT|"
        r"SCALLOP|FUSH|IRON|VAD"
    ),
    "Ring": r"RING",
    "Baby O/L": r"BABY\s*(?:O\s*/?\s*L|O\s*LOCK|OVER\s*LOCK)",
    "Embroidery": r"EMB",
    "Hole Stitch": r"HOLE",
    "Washing": r"WASH|SANFO|SOFTNER|SOFTENER|FUSH",
}

FABRIC_WASHING_BUCKET_COLORS = {
    "Fabric washing completed": "#5F8F59",
    "Weaving complete, awaiting fabric washing": "#A6C49F",
    "Yet to receive, on track": "#B89A5A",
    "Yet to receive, delayed": "#C47E91",
    "Delivery date unavailable": "#87919B",
}


def cut_to_pack_process_mapping_mask(records, selected_processes):
    mask = pd.Series(True, index=records.index)
    mapping_selections = [
        process_name
        for process_name in selected_processes
        if process_name in CUT_TO_PACK_PROCESS_PATTERNS
    ]
    if not mapping_selections:
        return mask

    process_column = first_existing_column(records, ["PROCESS"])
    if process_column is None:
        return pd.Series(False, index=records.index)

    process_text = (
        records[process_column]
        .fillna("")
        .astype(str)
        .str.upper()
    )
    matched = pd.Series(False, index=records.index)
    for process_name in mapping_selections:
        matched |= process_text.str.contains(
            CUT_TO_PACK_PROCESS_PATTERNS[process_name],
            regex=True,
            na=False,
        )
    return matched


def build_fabric_washing_stage_buckets(source_records, period_dimension):
    order_column = first_existing_column(source_records, ["Order Qty"])
    date_column = first_existing_column(source_records, ["EX FACTORY"])
    uom_column = first_existing_column(source_records, ["UOM", "UNIT"])
    weaving_column = first_existing_column(
        source_records,
        ["Wvg received qty"],
    )
    completed_column = first_existing_column(
        source_records,
        ["Process recd"],
    )
    required_columns = {
        "Order Qty": order_column,
        "EX FACTORY": date_column,
        "Wvg received qty": weaving_column,
        "Process recd": completed_column,
    }
    missing_columns = [
        name for name, column in required_columns.items()
        if column is None
    ]
    if missing_columns:
        raise KeyError(
            "Missing Fabric washing source columns: "
            + ", ".join(missing_columns)
        )

    stage_data = source_records.copy()
    stage_data["_ORDER_QTY"] = (
        pd.to_numeric(stage_data[order_column], errors="coerce")
        .fillna(0)
        .clip(lower=0)
    )
    stage_data["_WEAVING_COMPLETED_QTY"] = (
        pd.to_numeric(stage_data[weaving_column], errors="coerce")
        .fillna(0)
        .clip(lower=0)
        .clip(upper=stage_data["_ORDER_QTY"])
    )
    stage_data["Fabric washing completed"] = (
        pd.to_numeric(stage_data[completed_column], errors="coerce")
        .fillna(0)
        .clip(lower=0)
        .clip(upper=stage_data["_ORDER_QTY"])
    )
    stage_data["_WEAVING_COMPLETED_QTY"] = stage_data[
        ["_WEAVING_COMPLETED_QTY", "Fabric washing completed"]
    ].max(axis=1)
    stage_data["Weaving complete, awaiting fabric washing"] = (
        stage_data["_WEAVING_COMPLETED_QTY"]
        - stage_data["Fabric washing completed"]
    ).clip(lower=0)
    stage_data["_YET_TO_RECEIVE_QTY"] = (
        stage_data["_ORDER_QTY"]
        - stage_data["_WEAVING_COMPLETED_QTY"]
    ).clip(lower=0)
    stage_data["_DELIVERY_DATE"] = pd.to_datetime(
        stage_data[date_column],
        errors="coerce",
    )
    stage_data.loc[
        stage_data["_DELIVERY_DATE"] < pd.Timestamp("2000-01-01"),
        "_DELIVERY_DATE",
    ] = pd.NaT
    today = pd.Timestamp.today().normalize()
    delayed = (
        stage_data["_DELIVERY_DATE"].notna()
        & (stage_data["_DELIVERY_DATE"] < today)
    )
    on_track = (
        stage_data["_DELIVERY_DATE"].notna()
        & (stage_data["_DELIVERY_DATE"] >= today)
    )
    no_date = stage_data["_DELIVERY_DATE"].isna()
    stage_data["Yet to receive, on track"] = (
        stage_data["_YET_TO_RECEIVE_QTY"].where(on_track, 0)
    )
    stage_data["Yet to receive, delayed"] = (
        stage_data["_YET_TO_RECEIVE_QTY"].where(delayed, 0)
    )
    stage_data["Delivery date unavailable"] = (
        stage_data["_YET_TO_RECEIVE_QTY"].where(no_date, 0)
    )
    if uom_column is None:
        stage_data["_UOM_LABEL"] = "Unit not specified"
    else:
        stage_data["_UOM_LABEL"] = (
            stage_data[uom_column]
            .fillna("")
            .astype(str)
            .str.strip()
            .replace("", "Unit not specified")
            .str.casefold()
            .str.capitalize()
        )

    if period_dimension == "Month":
        stage_data["_PERIOD_START"] = (
            stage_data["_DELIVERY_DATE"]
            .dt.to_period("M")
            .dt.start_time
        )
        stage_data["Period"] = (
            stage_data["_PERIOD_START"].dt.strftime("%b %Y")
        ).fillna("No delivery date")
    elif period_dimension == "Week":
        week_period = stage_data["_DELIVERY_DATE"].dt.to_period("W-SUN")
        stage_data["_PERIOD_START"] = week_period.dt.start_time
        stage_data["Period"] = (
            stage_data["_PERIOD_START"].dt.strftime("%d %b")
            + " - "
            + week_period.dt.end_time.dt.normalize().dt.strftime("%d %b %Y")
        ).fillna("No delivery date")
    else:
        raise ValueError(
            f"Unsupported Fabric washing period: {period_dimension}"
        )

    stage_data["Period"] = (
        stage_data["Period"] + " · " + stage_data["_UOM_LABEL"]
    )
    bucket_columns = list(FABRIC_WASHING_BUCKET_COLORS)
    period_rows = (
        stage_data.groupby(
            ["Period", "_PERIOD_START"],
            dropna=False,
        )[bucket_columns]
        .sum()
        .reset_index()
        .sort_values(
            ["_PERIOD_START", "Period"],
            na_position="last",
        )
    )
    overall = (
        stage_data.groupby("_UOM_LABEL", dropna=False)[bucket_columns]
        .sum()
        .reset_index()
        .rename(columns={"_UOM_LABEL": "UOM"})
    )
    overall["Period"] = "Overall · " + overall["UOM"].astype(str)
    overall["_PERIOD_START"] = pd.NaT
    overall = overall[["Period", "_PERIOD_START", *bucket_columns]]
    return pd.concat(
        [period_rows, overall],
        ignore_index=True,
    ), stage_data


def build_cut_to_pack_selection_detail(
    stage_records,
    selected_period,
    selected_bucket,
    owner_column,
    owner_label,
):
    detail = stage_records.copy()
    if str(selected_period).startswith("Overall · "):
        selected_uom = str(selected_period).split(" · ", 1)[1]
        detail_uom_column = first_existing_column(detail, ["UOM", "UNIT"])
        if detail_uom_column is None:
            return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
        detail = detail[
            detail[detail_uom_column]
            .fillna("Unit not specified")
            .astype(str)
            .str.strip()
            .replace("", "Unit not specified")
            .str.casefold()
            == selected_uom.casefold()
        ].copy()
    elif selected_period != "Overall":
        detail = detail[detail["Period"] == selected_period].copy()
    if selected_bucket not in detail.columns:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

    detail["_SELECTED_QTY"] = pd.to_numeric(
        detail[selected_bucket],
        errors="coerce",
    ).fillna(0)
    detail = detail[detail["_SELECTED_QTY"] > 0].copy()
    if detail.empty:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

    order_column = first_existing_column(
        detail,
        ["ORDER NO", "Order No"],
    )
    buyer_column = first_existing_column(
        detail,
        ["BUYER NO", "BUYER", "Buyer"],
    )
    location_column = first_existing_column(
        detail,
        ["SEW LOCATION", "FACTORY"],
    )
    process_column = first_existing_column(detail, ["PROCESS", "Process"])
    uom_column = first_existing_column(detail, ["UOM", "UNIT"])
    sku_column = "_MATCH_KEY" if "_MATCH_KEY" in detail.columns else None
    owner_values = (
        detail[owner_column].fillna("").astype(str).str.strip()
        if owner_column is not None
        else pd.Series("", index=detail.index)
    )
    detail[owner_label] = owner_values.replace("", "Not assigned")
    detail["Process Mapping"] = (
        detail[process_column].fillna("").astype(str).str.strip()
        if process_column is not None
        else "Cut to Pack"
    )
    detail["Process Mapping"] = detail["Process Mapping"].replace(
        "",
        "Not mapped",
    )
    detail["Order Number"] = (
        detail[order_column].astype(str)
        if order_column is not None
        else "Not available"
    )
    detail["Buyer"] = (
        detail[buyer_column].astype(str)
        if buyer_column is not None
        else "Not available"
    )
    detail["Location"] = (
        detail[location_column].astype(str)
        if location_column is not None
        else "Not available"
    )
    detail["UOM"] = (
        detail[uom_column]
        .fillna("")
        .astype(str)
        .str.strip()
        .str.casefold()
        .str.capitalize()
        if uom_column is not None
        else ""
    )
    detail["SKU"] = (
        detail[sku_column].replace("", pd.NA)
        if sku_column is not None
        else pd.NA
    )
    group_columns = [
        "Order Number",
        "Buyer",
        "Location",
        "UOM",
        "Process Mapping",
        owner_label,
    ]
    order_table = (
        detail.groupby(group_columns, dropna=False)
        .agg(
            **{
                "SKU Count": ("SKU", "nunique"),
                "Selected Bucket Qty": ("_SELECTED_QTY", "sum"),
            }
        )
        .reset_index()
        .sort_values("Selected Bucket Qty", ascending=False)
    )
    mapping_summary = (
        detail.groupby("Process Mapping")["_SELECTED_QTY"]
        .sum()
        .sort_values(ascending=False)
        .rename("Quantity")
        .to_frame()
    )
    owner_summary = (
        detail.groupby(owner_label)["_SELECTED_QTY"]
        .sum()
        .sort_values(ascending=False)
        .rename("Quantity")
        .to_frame()
    )
    return order_table, mapping_summary, owner_summary


def render_interactive_cut_to_pack_buckets(
    buckets,
    stage_records,
    bucket_colors,
    chart_key,
    owner_column,
    owner_label,
):
    bucket_columns = [
        column
        for column in bucket_colors
        if column in buckets.columns
    ]
    chart_data = buckets.melt(
        id_vars=["Period", "_PERIOD_START"],
        value_vars=bucket_columns,
        var_name="Bucket",
        value_name="Quantity",
    )
    chart_data = chart_data[chart_data["Quantity"] > 0]
    if chart_data.empty:
        st.info("No quantities are available for the selected filters.")
        return

    st.caption(
        "Click a colored bar segment to open its order, process, and "
        "owner breakdown. Double-click the chart to clear the selection."
    )
    chart_event = st.vega_lite_chart(
        chart_data,
        {
            "params": [
                {
                    "name": "bucket_segment",
                    "select": {
                        "type": "point",
                        "fields": ["Period", "Bucket"],
                        "on": "click",
                        "clear": "dblclick",
                    },
                }
            ],
            "mark": {"type": "bar"},
            "encoding": {
                "x": {
                    "field": "Period",
                    "type": "nominal",
                    "sort": buckets["Period"].tolist(),
                    "axis": {"labelAngle": -35},
                },
                "y": {
                    "field": "Quantity",
                    "type": "quantitative",
                    "title": "Quantity",
                    "stack": "zero",
                },
                "color": {
                    "field": "Bucket",
                    "type": "nominal",
                    "scale": {
                        "domain": list(bucket_colors),
                        "range": list(bucket_colors.values()),
                    },
                    "legend": {"title": "Production status"},
                },
                "order": {
                    "field": "Bucket",
                    "type": "nominal",
                    "sort": list(bucket_colors),
                },
                "tooltip": [
                    {"field": "Period", "type": "nominal"},
                    {"field": "Bucket", "type": "nominal"},
                    {
                        "field": "Quantity",
                        "type": "quantitative",
                        "format": ",.0f",
                    },
                ],
            },
        },
        use_container_width=True,
        key=chart_key,
        on_select="rerun",
    )

    selection_rows = chart_event.selection.get("bucket_segment", [])
    selected_segment = selection_rows[-1] if selection_rows else None
    if selected_segment and isinstance(selected_segment, dict):
        selected_period = selected_segment.get("Period")
        selected_bucket = selected_segment.get("Bucket")
        if selected_period is not None and selected_bucket is not None:
            order_table, mapping_summary, owner_summary = (
                build_cut_to_pack_selection_detail(
                    stage_records,
                    selected_period,
                    selected_bucket,
                    owner_column,
                    owner_label,
                )
            )
            st.subheader(
                f"{selected_bucket} — {selected_period} breakdown"
            )
            if order_table.empty:
                st.info("No order-level quantities exist for this segment.")
            else:
                display_order_table = order_table.copy()
                display_order_table["Selected Bucket Qty"] = (
                    display_order_table["Selected Bucket Qty"].apply(
                        format_qty
                    )
                )
                st.dataframe(
                    display_order_table,
                    width="stretch",
                    hide_index=True,
                )
                mapping_chart, owner_chart = st.columns(2)
                with mapping_chart:
                    st.markdown("**Quantity by process mapping**")
                    st.bar_chart(
                        mapping_summary,
                        width="stretch",
                    )
                with owner_chart:
                    st.markdown(f"**Quantity by {owner_label.lower()}**")
                    st.bar_chart(
                        owner_summary,
                        width="stretch",
                    )

    display_buckets = buckets.drop(columns="_PERIOD_START").copy()
    for column in bucket_columns:
        display_buckets[column] = display_buckets[column].apply(format_qty)
    st.dataframe(
        display_buckets,
        width="stretch",
        hide_index=True,
    )


def render_cut_to_pack_dashboard_page():
    _render_dashboard_title("CUT TO PACK")
    st.caption(
        "Stage bucket logic follows the Sheet3 instructions in "
        "OVER ALL MEETING FILE.xlsx. Month/week buckets use EX FACTORY; "
        "the rolling view covers this month and the next two calendar months. "
        "Undated rows remain in a separate bucket and the overall total."
    )
    st.caption(
        "Sheet3 names checking and packing without separate bucket rules; "
        "those stages use the same sequential hand-off logic as filling."
    )

    master_date_column = first_existing_column(master_df, ["EX FACTORY"])
    washing_date_column = first_existing_column(
        yd_wvg_df,
        ["EX FACTORY"],
    )
    if master_date_column is None or washing_date_column is None:
        st.error("The master source does not contain an EX FACTORY date.")
        return

    source = master_df.copy()
    source["_DASHBOARD_DATE"] = pd.to_datetime(
        source[master_date_column],
        errors="coerce",
    )
    source.loc[
        source["_DASHBOARD_DATE"] < pd.Timestamp("2000-01-01"),
        "_DASHBOARD_DATE",
    ] = pd.NaT
    washing_source = yd_wvg_df.copy()
    washing_source["_DASHBOARD_DATE"] = pd.to_datetime(
        washing_source[washing_date_column],
        errors="coerce",
    )
    washing_source.loc[
        washing_source["_DASHBOARD_DATE"] < pd.Timestamp("2000-01-01"),
        "_DASHBOARD_DATE",
    ] = pd.NaT
    valid_dates = pd.concat(
        [
            source["_DASHBOARD_DATE"].dropna(),
            washing_source["_DASHBOARD_DATE"].dropna(),
        ],
        ignore_index=True,
    )
    if valid_dates.empty:
        st.error("No valid delivery dates are available in the master source.")
        return

    today = pd.Timestamp.today().normalize()
    rolling_start = today.to_period("M").start_time
    rolling_end = (
        rolling_start + pd.DateOffset(months=3) - pd.Timedelta(days=1)
    ).normalize()

    def filter_values(frames, candidates):
        values = {}
        for frame in frames:
            column = first_existing_column(frame, candidates)
            if column is None:
                continue
            clean_values = (
                frame[column]
                .dropna()
                .astype(str)
                .str.replace(r"\s+", " ", regex=True)
                .str.strip()
            )
            for value in clean_values.unique():
                if value:
                    values.setdefault(value.casefold(), value)
        return sorted(values.values(), key=str.casefold)

    filter_columns = st.columns([1, 1, 1, 1, 1])
    date_scope = filter_columns[0].selectbox(
        "Delivery window",
        ["Rolling 3 months", "All dates", "Custom dates"],
        key="cut_to_pack_date_scope",
    )
    if date_scope == "Rolling 3 months":
        date_start, date_end = rolling_start, rolling_end
    elif date_scope == "Custom dates":
        min_date = valid_dates.min().date()
        max_date = valid_dates.max().date()
        default_start = min(
            max(today.date(), min_date),
            max_date,
        )
        default_end = min(
            max_date,
            (
                pd.Timestamp(default_start)
                + pd.DateOffset(months=3)
            ).date(),
        )
        selected_range = filter_columns[0].date_input(
            "Custom delivery dates",
            value=(default_start, default_end),
            min_value=min_date,
            max_value=max_date,
            key="cut_to_pack_custom_dates",
        )
        if isinstance(selected_range, tuple) and len(selected_range) == 2:
            date_start = pd.Timestamp(selected_range[0])
            date_end = pd.Timestamp(selected_range[1])
        else:
            date_start = pd.Timestamp(selected_range)
            date_end = date_start
    else:
        date_start = valid_dates.min().normalize()
        date_end = valid_dates.max().normalize()

    location_options = [
        *[
            f"Cut to Pack: {value}"
            for value in filter_values([source], ["SEW LOCATION"])
        ],
        *[
            f"Fabric washing: {value}"
            for value in filter_values([washing_source], ["FACTORY"])
        ],
    ]
    source_options = [
        *[
            f"Cut to Pack: {value}"
            for value in filter_values([source], ["SEW SOURCE"])
        ],
        *[
            f"Fabric washing: {value}"
            for value in filter_values([washing_source], ["Process Unit"])
        ],
    ]
    buyers = filter_values(
        [source, washing_source],
        ["BUYER NO", "BUYER", "Buyer"],
    )
    selected_buyer = filter_columns[1].selectbox(
        "Buyer",
        ["All buyers", *buyers],
        key="cut_to_pack_buyer",
    )
    selected_source = filter_columns[3].selectbox(
        "Source",
        ["All sources", *source_options],
        key="cut_to_pack_source",
    )
    selected_processes = filter_columns[4].multiselect(
        "Process selection",
        ["All processes", *CUT_TO_PACK_PROCESS_OPTIONS],
        default=["All processes"],
        key="cut_to_pack_process_selection",
    )
    selected_location = filter_columns[2].selectbox(
        "Location",
        ["All locations", *location_options],
        key="cut_to_pack_location",
    )

    period_dimension = st.session_state.get(
        "cut_to_pack_period_dimension",
        "Month",
    )
    if st.button(
        (
            "Drill down to week"
            if period_dimension == "Month"
            else "Roll up to month"
        ),
        key="cut_to_pack_period_drilldown",
    ):
        st.session_state["cut_to_pack_period_dimension"] = (
            "Week" if period_dimension == "Month" else "Month"
        )
        st.rerun()
    period_dimension = st.session_state.get(
        "cut_to_pack_period_dimension",
        "Month",
    )
    st.caption(
        f"Showing {period_dimension.lower()} buckets and an overall total."
    )

    def apply_date_filter(frame):
        if date_scope == "All dates":
            return frame.copy()
        date_mask = (
            frame["_DASHBOARD_DATE"].between(
                date_start,
                date_end
                + pd.Timedelta(days=1)
                - pd.Timedelta(microseconds=1),
            )
            | frame["_DASHBOARD_DATE"].isna()
        )
        return frame[date_mask].copy()

    def apply_value_filter(frame, candidates, selection, all_label):
        if selection == all_label:
            return frame.copy()
        column = first_existing_column(frame, candidates)
        if column is None:
            return frame.iloc[0:0].copy()
        values = (
            frame[column]
            .fillna("")
            .astype(str)
            .str.replace(r"\s+", " ", regex=True)
            .str.strip()
        )
        return frame[values.str.casefold() == selection.casefold()].copy()

    def split_scoped_filter(selection, all_label):
        if selection == all_label:
            return None, None
        for scope in ("Cut to Pack", "Fabric washing"):
            prefix = f"{scope}: "
            if selection.startswith(prefix):
                return scope, selection[len(prefix):]
        return None, selection

    active_processes = (
        []
        if not selected_processes
        or "All processes" in selected_processes
        else selected_processes
    )
    stage_names = [
        stage_name
        for stage_name in CUT_TO_PACK_STAGE_CONFIG
        if stage_name in active_processes
    ]
    if not stage_names:
        stage_names = list(CUT_TO_PACK_STAGE_CONFIG)
    show_cut_to_pack = (
        not active_processes
        or any(
            process_name != "Fabric washing"
            for process_name in active_processes
        )
    )
    show_fabric_washing = (
        not active_processes
        or "Fabric washing" in active_processes
        or "Washing" in active_processes
    )

    location_scope, location_value = split_scoped_filter(
        selected_location,
        "All locations",
    )
    source_scope, source_value = split_scoped_filter(
        selected_source,
        "All sources",
    )
    selected_scopes = {
        scope
        for scope in (location_scope, source_scope)
        if scope is not None
    }
    filtered = apply_date_filter(source)
    filtered = apply_value_filter(
        filtered,
        ["BUYER NO", "BUYER"],
        selected_buyer,
        "All buyers",
    )
    if "Fabric washing" in selected_scopes:
        filtered = filtered.iloc[0:0].copy()
    else:
        if location_scope == "Cut to Pack":
            filtered = apply_value_filter(
                filtered,
                ["SEW LOCATION"],
                location_value,
                "All locations",
            )
        if source_scope == "Cut to Pack":
            filtered = apply_value_filter(
                filtered,
                ["SEW SOURCE"],
                source_value,
                "All sources",
            )
    filtered = filtered[
        cut_to_pack_process_mapping_mask(
            filtered,
            active_processes,
        )
    ].copy()

    filtered_washing = apply_date_filter(washing_source)
    filtered_washing = apply_value_filter(
        filtered_washing,
        ["Buyer"],
        selected_buyer,
        "All buyers",
    )
    if "Cut to Pack" in selected_scopes:
        filtered_washing = filtered_washing.iloc[0:0].copy()
    else:
        if location_scope == "Fabric washing":
            filtered_washing = apply_value_filter(
                filtered_washing,
                ["FACTORY"],
                location_value,
                "All locations",
            )
        if source_scope == "Fabric washing":
            filtered_washing = apply_value_filter(
                filtered_washing,
                ["Process Unit"],
                source_value,
                "All sources",
            )
    washing_process_column = first_existing_column(
        filtered_washing,
        ["Process"],
    )
    if not show_fabric_washing or washing_process_column is None:
        filtered_washing = filtered_washing.iloc[0:0].copy()
    else:
        filtered_washing = filtered_washing[
            filtered_washing[washing_process_column]
            .fillna("")
            .astype(str)
            .str.contains("FABRIC\\s*WASHING", case=False, regex=True, na=False)
        ].copy()

    if filtered.empty and filtered_washing.empty:
        st.info("No Cut to Pack records match these filters.")
        return

    kpi_source = filtered if show_cut_to_pack else filtered_washing
    order_count = (
        kpi_source["_ORDER_KEY"].replace("", pd.NA).dropna().nunique()
        if "_ORDER_KEY" in kpi_source.columns
        else 0
    )
    sku_count = (
        kpi_source["_MATCH_KEY"].replace("", pd.NA).dropna().nunique()
        if "_MATCH_KEY" in kpi_source.columns
        else len(kpi_source)
    )
    order_qty = safe_numeric_sum(
        kpi_source,
        ["PO QTY", "Order Qty"],
    ) or 0
    _render_dashboard_kpis(
        [
            ("Orders", f"{order_count:,}"),
            ("SKUs", f"{sku_count:,}"),
            ("Order Qty", format_qty(order_qty)),
        ],
        "cut-to-pack",
    )

    active_tabs = stage_names if show_cut_to_pack else []
    tab_names = [
        *active_tabs,
        *(["Fabric washing"] if show_fabric_washing else []),
    ]
    if not tab_names:
        st.info("Select a process mapping to show its chart.")
        return

    tabs = st.tabs(tab_names)
    for tab, stage_name in zip(tabs, tab_names):
        with tab:
            if stage_name == "Fabric washing":
                st.subheader(
                    f"Fabric washing — {period_dimension} buckets"
                )
                st.caption(
                    "Green: fabric washing received; light green: weaving "
                    "received and waiting for washing; yellow/red: not yet "
                    "received from weaving, based on EX FACTORY."
                )
                washing_buckets, washing_records = (
                    build_fabric_washing_stage_buckets(
                        filtered_washing,
                        period_dimension,
                    )
                )
                render_interactive_cut_to_pack_buckets(
                    washing_buckets,
                    washing_records,
                    FABRIC_WASHING_BUCKET_COLORS,
                    "cut_to_pack_fabric_washing_chart",
                    first_existing_column(
                        washing_records,
                        ["Controller", "Process Unit", "Weaving unit"],
                    ),
                    "Process owner",
                )
                continue

            st.subheader(f"{stage_name} — {period_dimension} buckets")
            if stage_name == "Cutting":
                st.caption(
                    "Green: cutting complete; light green: warehouse "
                    "received, cutting pending; red/yellow: warehouse "
                    "quantity yet to receive, split by EX FACTORY date."
                )
            else:
                previous_stage = {
                    "Sewing": "cutting",
                    "Filling": "sewing",
                    "Checking": "filling",
                    "Packing": "checking",
                }[stage_name]
                st.caption(
                    f"Green: {stage_name.lower()} complete; light green: "
                    f"{previous_stage} complete, {stage_name.lower()} "
                    "pending; blue: warehouse received with earlier stages "
                    "pending; red/yellow: warehouse quantity yet to receive, "
                    "split by EX FACTORY date."
                )
            buckets, stage_records = build_cut_to_pack_stage_buckets(
                filtered,
                stage_name,
                period_dimension,
            )
            render_interactive_cut_to_pack_buckets(
                buckets,
                stage_records,
                CUT_TO_PACK_BUCKET_COLORS,
                f"cut_to_pack_{stage_name.lower()}_chart",
                first_existing_column(
                    stage_records,
                    ["SEW SOURCE"],
                ),
                "Process owner / source",
            )


def render_process_dashboard_page():

    _render_dashboard_title("PROCESS DASHBOARD")
    filtered_master, selected_processes = render_dashboard_filters(
        "process_dashboard"
    )

    if filtered_master.empty:
        st.info("No orders match the selected buyer and delivery month.")
        return

    results = get_results_for_master_subset(
        filtered_master
    )
    summary = build_process_summary(results)

    display_summary = summary[
        [
            "Process",
            "UOM",
            "Process Qty",
            "Completed",
            "Balance",
        ]
    ].rename(
        columns={
            "Process Qty": "Process Qty",
            "Completed": "Completed Qty",
            "Balance": "Balance Qty",
        }
    )
    source_labels = {
        "YARN": "YD fabrics status.xlsx (Yarn)",
        "YD": "YD fabrics status.xlsx (YD)",
        "YD WEAVING": "YD fabrics status.xlsx (YD-Wvg)",
        "GREIGE": "GREIGE FABRIC STATUS.xlsx",
        "FDFP": "FDFP STATUS.xlsx",
        "WASHING / SANFO": "YD fabrics status.xlsx (YD-Wvg)",
        "OTHER PROCESS": "OVER ALL MEETING FILE.xlsx",
        "CUT TO PACK": "OVER ALL MEETING FILE.xlsx",
    }
    display_summary.insert(
        1,
        "Source File",
        display_summary["Process"].map(source_labels),
    )
    if selected_processes and "ALL" not in selected_processes:
        display_summary = display_summary[
            display_summary["Process"].isin(selected_processes)
        ].copy()

    process_qty = safe_numeric_sum(display_summary, ["Process Qty"]) or 0
    completed_qty = safe_numeric_sum(display_summary, ["Completed Qty"]) or 0
    balance_qty = safe_numeric_sum(display_summary, ["Balance Qty"]) or 0
    _render_dashboard_kpis(
        [
            ("Orders", f"{filtered_master['_ORDER_KEY'].nunique():,}"),
            ("Processes", f"{len(display_summary):,}"),
            ("Process Qty", format_qty(process_qty)),
            ("Completed Qty", format_qty(completed_qty)),
            ("Balance Qty", format_qty(balance_qty)),
        ],
        "process",
    )

    show_shipment_details = st.session_state.get(
        "process_dashboard_shipment_details",
        False,
    )
    if st.button(
        (
            "Show source-file process summary"
            if show_shipment_details
            else "Show details by actual shipment date"
        ),
        key="process_dashboard_shipment_details_button",
        help=(
            "Switches between process-source quantities and quantities "
            "grouped by ACTUAL SHIPPED DATE."
        ),
    ):
        st.session_state["process_dashboard_shipment_details"] = (
            not show_shipment_details
        )
        st.rerun()

    show_shipment_details = st.session_state.get(
        "process_dashboard_shipment_details",
        False,
    )
    if show_shipment_details:
        shipment_details = build_shipment_date_details(
            filtered_master,
            display_summary["Process"].tolist(),
        )
        st.subheader("Process Details by Actual Shipment Date")
        if shipment_details.empty:
            st.info("Actual shipment date data is not available.")
        else:
            for column in ["Process Qty", "Completed Qty", "Balance Qty"]:
                shipment_details[column] = shipment_details[column].apply(
                    format_qty
                )
            st.dataframe(
                shipment_details,
                width="stretch",
                hide_index=True,
            )
    else:
        st.subheader("Process Quantities from Source Files")
        formatted_summary = display_summary.copy()
        for column in ["Process Qty", "Completed Qty", "Balance Qty"]:
            formatted_summary[column] = formatted_summary[column].apply(
                format_qty
            )
        st.dataframe(
            formatted_summary,
            width="stretch",
            hide_index=True,
        )

    chart_data, bucket_table = build_process_delivery_bucket_data(
        filtered_master,
        display_summary["Process"].tolist(),
        results,
        summary,
        master_df,
    )
    chart1, chart2 = st.columns(2)
    with chart1:
        st.subheader("Process Balance by Delivery Bucket")
        st.caption(
            "Balance to ship by EX FACTORY date: muted pink = delayed, "
            "soft amber = due within 14 days, muted green = later. "
            "No-date records are shown in grey. Purple diamonds mark "
            "source-reported WIP."
        )
        if chart_data.empty:
            st.info("Delivery dates or delivery quantities are not available.")
        else:
            st.vega_lite_chart(
                chart_data,
                {
                    "layer": [
                        {
                            "mark": {"type": "bar"},
                            "encoding": {
                                "x": {
                                    "field": "Process",
                                    "type": "nominal",
                                    "sort": display_summary["Process"].tolist(),
                                    "axis": {"labelAngle": -35},
                                },
                                "xOffset": {
                                    "field": "Delivery Window",
                                    "sort": [
                                        "Delayed",
                                        "Due in next 14 days",
                                        "Later",
                                        "No delivery date",
                                    ],
                                },
                                "y": {
                                    "field": "Delivery Balance Qty",
                                    "type": "quantitative",
                                    "title": "Balance to Ship Qty",
                                },
                                "color": {
                                    "field": "Delivery Window",
                                    "type": "nominal",
                                    "scale": {
                                        "domain": [
                                            "Delayed",
                                            "Due in next 14 days",
                                            "Later",
                                            "No delivery date",
                                        ],
                                        "range": [
                                            "#C47E91",
                                            "#B89A5A",
                                            "#6F9867",
                                            "#87919B",
                                        ],
                                    },
                                    "legend": {"title": "Delivery Window"},
                                },
                                "tooltip": [
                                    {"field": "Process", "type": "nominal"},
                                    {
                                        "field": "Delivery Window",
                                        "type": "nominal",
                                    },
                                    {
                                        "field": "Delivery Balance Qty",
                                        "type": "quantitative",
                                        "format": ",.2f",
                                    },
                                ],
                            },
                        },
                        {
                            "transform": [
                                {
                                    "filter": (
                                        "isValid(datum['Source WIP Qty']) "
                                        "&& datum['Source WIP Qty'] > 0"
                                    )
                                }
                            ],
                            "mark": {
                                "type": "point",
                                "shape": "diamond",
                                "filled": True,
                                "size": 110,
                                "color": "#9482A7",
                            },
                            "encoding": {
                                "x": {
                                    "field": "Process",
                                    "type": "nominal",
                                    "sort": display_summary["Process"].tolist(),
                                },
                                "xOffset": {"field": "Delivery Window"},
                                "y": {
                                    "field": "Delivery Balance Qty",
                                    "type": "quantitative",
                                },
                                "tooltip": [
                                    {"field": "Process", "type": "nominal"},
                                    {
                                        "field": "Delivery Window",
                                        "type": "nominal",
                                    },
                                    {
                                        "field": "Source WIP Qty",
                                        "type": "quantitative",
                                        "format": ",.2f",
                                    },
                                    {"field": "WIP UOM", "type": "nominal"},
                                ],
                            },
                        },
                    ],
                },
                use_container_width=True,
                key="process_dashboard_delivery_bucket_chart",
            )
            st.caption(
                "WIP is reported separately below and is only shown where "
                "the source files provide an explicit WIP field."
            )
            formatted_buckets = bucket_table.copy()
            formatted_buckets["Delivery Balance Qty"] = (
                formatted_buckets["Delivery Balance Qty"].apply(format_qty)
            )
            formatted_buckets["Source WIP Qty"] = (
                formatted_buckets["Source WIP Qty"].apply(format_qty)
            )
            st.dataframe(
                formatted_buckets,
                width="stretch",
                hide_index=True,
            )

    with chart2:
        st.subheader("Completed vs Balance by Process")
        numeric_summary = display_summary[
            ["Process", "Completed Qty", "Balance Qty"]
        ].copy()
        for column in ["Completed Qty", "Balance Qty"]:
            numeric_summary[column] = pd.to_numeric(
                numeric_summary[column],
                errors="coerce",
            )
        chart2_data = numeric_summary.melt(
            id_vars="Process",
            var_name="Quantity Type",
            value_name="Quantity",
        ).dropna(subset=["Quantity"])
        if chart2_data.empty:
            st.info("No completed or balance quantities are available.")
        else:
            st.vega_lite_chart(
                chart2_data,
                {
                    "mark": {"type": "bar"},
                    "encoding": {
                        "x": {
                            "field": "Process",
                            "type": "nominal",
                            "sort": display_summary["Process"].tolist(),
                            "axis": {"labelAngle": -35},
                        },
                        "xOffset": {"field": "Quantity Type"},
                        "y": {
                            "field": "Quantity",
                            "type": "quantitative",
                            "title": "Quantity",
                        },
                        "color": {
                            "field": "Quantity Type",
                            "type": "nominal",
                            "scale": {
                                "domain": ["Completed Qty", "Balance Qty"],
                                "range": ["#6F9867", "#C47E91"],
                            },
                            "legend": {"title": None},
                        },
                        "tooltip": [
                            {"field": "Process", "type": "nominal"},
                            {
                                "field": "Quantity Type",
                                "type": "nominal",
                            },
                            {
                                "field": "Quantity",
                                "type": "quantitative",
                                "format": ",.2f",
                            },
                        ],
                    },
                },
                use_container_width=True,
                key="process_dashboard_completed_balance_chart",
            )

    st.subheader("Delivery Balance by Month")
    delivery_source = filtered_master.copy()
    ex_factory_column = first_existing_column(
        delivery_source,
        ["EX FACTORY"],
    )
    order_qty_column = first_existing_column(
        delivery_source,
        ["PO QTY"],
    )
    shipped_column = first_existing_column(
        delivery_source,
        ["SHIPPED QTY"],
    )
    balance_column = first_existing_column(
        delivery_source,
        ["BALANCE TO SHIP QTY"],
    )

    if ex_factory_column is None or order_qty_column is None:
        st.info("Delivery dates or order quantities are not available.")
    else:
        delivery_source["_DELIVERY_DATE"] = pd.to_datetime(
            delivery_source[ex_factory_column],
            errors="coerce",
        )
        delivery_source["_ORDER_QTY_NUM"] = pd.to_numeric(
            delivery_source[order_qty_column],
            errors="coerce",
        ).fillna(0)
        delivery_source["_SHIPPED_QTY_NUM"] = (
            pd.to_numeric(
                delivery_source[shipped_column],
                errors="coerce",
            ).fillna(0)
            if shipped_column is not None
            else 0
        )
        delivery_source["_DELIVERY_BALANCE"] = (
            pd.to_numeric(
                delivery_source[balance_column],
                errors="coerce",
            )
            if balance_column is not None
            else (
                delivery_source["_ORDER_QTY_NUM"]
                - delivery_source["_SHIPPED_QTY_NUM"]
            )
        )
        delivery_source["_DELIVERY_BALANCE"] = (
            delivery_source["_DELIVERY_BALANCE"]
            .fillna(
                delivery_source["_ORDER_QTY_NUM"]
                - delivery_source["_SHIPPED_QTY_NUM"]
            )
            .clip(lower=0)
        )
        dated_delivery = delivery_source[
            delivery_source["_DELIVERY_DATE"].notna()
        ].copy()
        dated_delivery["_DELIVERY_MONTH"] = (
            dated_delivery["_DELIVERY_DATE"]
            .dt.to_period("M")
            .astype(str)
        )

        month_report = (
            dated_delivery.groupby("_DELIVERY_MONTH")
            .agg(
                **{
                    "Order Qty": ("_ORDER_QTY_NUM", "sum"),
                    "Shipped Qty": ("_SHIPPED_QTY_NUM", "sum"),
                    "Delivery Balance": ("_DELIVERY_BALANCE", "sum"),
                }
            )
            .reset_index()
            .rename(columns={"_DELIVERY_MONTH": "Delivery Month"})
            .sort_values("Delivery Month")
        )

        if month_report.empty:
            st.info("No dated deliveries match these filters.")
        else:
            month_report["Delivery Month"] = pd.to_datetime(
                month_report["Delivery Month"]
            ).dt.strftime("%B %Y")
            st.dataframe(
                month_report,
                width="stretch",
                hide_index=True,
            )

            month_labels = month_report["Delivery Month"].tolist()
            drill_month = st.selectbox(
                "Drill down to delivery week",
                month_labels,
                key="process_dashboard_drill_month",
            )
            drill_period = pd.to_datetime(drill_month).to_period("M")
            month_dates = dated_delivery[
                dated_delivery["_DELIVERY_DATE"].dt.to_period("M")
                == drill_period
            ].copy()
            month_dates["_DELIVERY_WEEK"] = (
                month_dates["_DELIVERY_DATE"]
                .dt.to_period("W-SUN")
                .dt.start_time
            )
            week_report = (
                month_dates.groupby("_DELIVERY_WEEK")
                .agg(
                    **{
                        "Order Qty": ("_ORDER_QTY_NUM", "sum"),
                        "Shipped Qty": ("_SHIPPED_QTY_NUM", "sum"),
                        "Delivery Balance": ("_DELIVERY_BALANCE", "sum"),
                    }
                )
                .reset_index()
                .rename(columns={"_DELIVERY_WEEK": "Delivery Week"})
                .sort_values("Delivery Week")
            )
            week_report["Delivery Week"] = (
                week_report["Delivery Week"].dt.strftime("%d %b %Y")
            )
            st.dataframe(
                week_report,
                width="stretch",
                hide_index=True,
            )

    st.subheader("Production Stage Progress")
    stage_definitions = [
        (
            "Fabric",
            ["WH ISSUED QTY", "DYED & Print FABRIC RECEIVED QNTY", "FAB REC QTY IN PCS"],
            ["WH BALANCE TO REC", "BALANCE TO RECEIVE"],
        ),
        ("Cutting", ["CUTTING QTY"], ["CUTTING BAL"]),
        ("Sewing", ["STITCHED QTY"], ["SEW BLANCE QTY"]),
        ("Packing", ["PACKED QTY"], ["PACKED BAL QTY"]),
        ("Shipping", ["SHIPPED QTY"], ["BALANCE TO SHIP QTY"]),
    ]
    stage_columns = st.columns(3)
    for index, (stage, completed_candidates, balance_candidates) in enumerate(
        stage_definitions
    ):
        completed = safe_numeric_sum(
            filtered_master,
            completed_candidates,
        )
        balance = safe_numeric_sum(
            filtered_master,
            balance_candidates,
        )
        stage_data = pd.DataFrame(
            {
                "Quantity": [
                    completed or 0,
                    balance or 0,
                ]
            },
            index=["Completed", "Balance"],
        )
        with stage_columns[index % 3]:
            st.markdown(f"**{stage}**")
            st.bar_chart(
                stage_data,
                height=180,
                width="stretch",
            )

def _master_series(frame, names, kind="text"):
    column = find_column(frame, names)
    if column is None:
        if kind == "num":
            return pd.Series(0.0, index=frame.index)
        if kind == "date":
            return pd.Series(pd.NaT, index=frame.index, dtype="datetime64[ns]")
        return pd.Series("", index=frame.index, dtype="object")
    values = frame[column]
    if kind == "num":
        return pd.to_numeric(values, errors="coerce")
    if kind == "date":
        return pd.to_datetime(values, errors="coerce")
    return values.fillna("").astype(str).str.strip()


def build_other_process_table(master):
    """One row per extra process (Ring, Hole, Emb ...) found in the master PROCESS column."""
    frame = master.loc[:, ~master.columns.duplicated()].copy()
    base_processes = {"", "NAN", "YD", "FD", "FDFP", "FP", "SUB"}
    process_text = _master_series(frame, ["PROCESS"]).str.upper()
    frame["_PROC_LIST"] = process_text.map(
        lambda text: [
            part.strip()
            for part in text.split("+")
            if part.strip() and part.strip() not in base_processes
        ]
    )
    frame["_BASE"] = process_text
    frame = frame[frame["_PROC_LIST"].map(len) > 0].explode("_PROC_LIST")
    out = pd.DataFrame(index=frame.index)
    out["PP Meeting Date"] = _master_series(frame, ["PP MEETING DATE"], "date")
    out["Buyer"] = _master_series(frame, ["BUYER NO"])
    out["Order No"] = _master_series(frame, ["ORDER NO"])
    out["Design Name"] = _master_series(frame, ["DESIGN NAME"])
    out["Design No"] = _master_series(frame, ["DESIGN NO"])
    out["Colour"] = _master_series(frame, ["COLOUR"])
    out["Product"] = _master_series(frame, ["PRODUCT"])
    out["Size"] = _master_series(frame, ["SIZE"])
    out["Qty"] = _master_series(frame, ["PO QTY"], "num")
    out["Process Combination"] = frame["_BASE"]
    out["Process Name"] = frame["_PROC_LIST"]
    after_commit = _master_series(
        frame, ["AFTER VAD INITIAL COMMIT DATE"], "date"
    )
    before_commit = pd.Series(pd.NaT, index=frame.index, dtype="datetime64[ns]")
    for column in frame.columns:
        text = str(column).upper()
        if "VAD COMMIT DATE" in text and "AFTER" not in text:
            before_commit = pd.to_datetime(frame[column], errors="coerce")
            break
    out["Commitment Date"] = after_commit.where(after_commit.notna(), before_commit)
    out["After VAD Completed Qty"] = _master_series(
        frame, ["AFTER VAD REC QTY"], "num"
    )
    out["Before VAD Completed Qty"] = _master_series(
        frame, ["BEFORE VAD REC QTY"], "num"
    )
    out["Cut Com"] = _master_series(frame, ["CUTTING QTY"], "num")
    out["Cut Bal"] = _master_series(frame, ["CUTTING BAL"], "num")
    out["Sew Com"] = _master_series(frame, ["STITCHED QTY"], "num")
    out["Sew Bal"] = _master_series(frame, ["SEW BLANCE QTY"], "num")
    out["Pack Com"] = _master_series(frame, ["PACKED QTY"], "num")
    out["Pack Bal"] = _master_series(frame, ["PACKED BAL QTY"], "num")
    return out.reset_index(drop=True)


def build_cut_to_pack_table(master, include_completed=False):
    """Cutting to packing position per order/design from the master file."""
    frame = master.loc[:, ~master.columns.duplicated()].copy()
    out = pd.DataFrame(index=frame.index)
    out["PP Meeting Date"] = _master_series(frame, ["PP MEETING DATE"], "date")
    out["Ex Factory"] = _master_series(frame, ["EX FACTORY"], "date")
    out["Buyer"] = _master_series(frame, ["BUYER NO"])
    out["Order No"] = _master_series(frame, ["ORDER NO"])
    out["Design No"] = _master_series(frame, ["DESIGN NO"])
    out["Design Name"] = _master_series(frame, ["DESIGN NAME"])
    out["Colour"] = _master_series(frame, ["COLOUR"])
    out["Product"] = _master_series(frame, ["PRODUCT"])
    out["Size"] = _master_series(frame, ["SIZE"])
    out["Order Qty"] = _master_series(frame, ["PO QTY"], "num")
    out["WH Qty"] = _master_series(frame, ["WH QTY"], "num")
    out["WH Balance"] = _master_series(frame, ["WH BALANCE TO REC"], "num")
    out["Cutting Location"] = _master_series(frame, ["CUTTING LOCATION"])
    out["Cutting Commit Date"] = _master_series(frame, ["CUTTING COMMIT DATE"], "date")
    out["Cutting Completed"] = _master_series(frame, ["CUTTING QTY"], "num")
    out["Cutting Balance"] = _master_series(frame, ["CUTTING BAL"], "num")
    out["Sewing Commit Date"] = _master_series(frame, ["SEW COMMIT DATE"], "date")
    out["Sewing Completed"] = _master_series(frame, ["STITCHED QTY"], "num")
    out["Sewing Balance"] = _master_series(frame, ["SEW BLANCE QTY"], "num")
    out["Filling Completed"] = _master_series(frame, ["FILLING QTY"], "num")
    out["Filling Balance"] = _master_series(frame, ["FILL BALANCE"], "num")
    out["Packing Commit Date"] = _master_series(frame, ["CK PK COMMIT DATE"], "date")
    out["Packing Completed"] = _master_series(frame, ["PACKED QTY"], "num")
    out["Packing Balance"] = _master_series(frame, ["PACKED BAL QTY"], "num")
    out = out[out["Order Qty"].fillna(0) > 0]
    if not include_completed:
        out = out[out["Packing Completed"].fillna(0) < out["Order Qty"]]
    return out.reset_index(drop=True)


def _render_grid_table(
    df,
    key,
    code_objects=(),
    selectable=False,
    default_height=420,
):
    """Excel-style grid with header filters, column show/hide + move up/down,
    CSV download, search, fullscreen and a view-code icon.
    Returns the selected row positions (0-based, in df order)."""
    import inspect

    all_columns = list(df.columns)
    order_key = f"{key}_col_order"
    visible_key = f"{key}_col_visible"
    order = [
        column
        for column in st.session_state.get(order_key, all_columns)
        if column in all_columns
    ]
    order += [column for column in all_columns if column not in order]
    st.session_state[order_key] = order
    if visible_key not in st.session_state:
        st.session_state[visible_key] = list(order)
    st.session_state[visible_key] = [
        column for column in st.session_state[visible_key] if column in order
    ]

    def _move(step):
        column = st.session_state.get(f"{key}_move_col")
        current = list(st.session_state[order_key])
        if column in current:
            position = current.index(column)
            target = min(max(position + step, 0), len(current) - 1)
            current.insert(target, current.pop(position))
            st.session_state[order_key] = current

    toolbar = st.columns([6, 1, 1, 1, 1])
    search_text = toolbar[0].text_input(
        "Search",
        placeholder="🔍 Search any column...",
        label_visibility="collapsed",
        key=f"{key}_search",
    )
    with toolbar[1].popover("👁", help="Show / hide and reorder columns"):
        st.multiselect(
            "Show columns",
            order,
            key=visible_key,
        )
        st.selectbox("Column to move", order, key=f"{key}_move_col")
        move_cols = st.columns(2)
        move_cols[0].button(
            "▲ Up",
            key=f"{key}_up",
            on_click=_move,
            args=(-1,),
            width="stretch",
        )
        move_cols[1].button(
            "▼ Down",
            key=f"{key}_down",
            on_click=_move,
            args=(1,),
            width="stretch",
        )
    shown = [
        column
        for column in st.session_state[order_key]
        if column in st.session_state[visible_key]
    ] or list(order)
    grid_data = df[shown].copy()
    for column_name in grid_data.columns:
        if pd.api.types.is_datetime64_any_dtype(grid_data[column_name]):
            grid_data[column_name] = (
                grid_data[column_name].dt.strftime("%d-%b-%Y").fillna("")
            )
    toolbar[2].download_button(
        "⬇",
        data=grid_data.to_csv(index=False).encode("utf-8"),
        file_name=f"{key}.csv",
        mime="text/csv",
        help="Download as CSV",
        key=f"{key}_download",
    )
    fullscreen = toolbar[3].toggle("⛶", key=f"{key}_fullscreen", help="Fullscreen")
    with toolbar[4].popover("●", help="View the code behind this report"):
        shown_code = []
        for item in code_objects:
            try:
                shown_code.append(inspect.getsource(item))
            except (OSError, TypeError):
                continue
        st.code(
            "\n\n".join(shown_code) or "# Source not available",
            language="python",
        )

    grid_data["_ROW"] = range(len(grid_data))
    builder = GridOptionsBuilder.from_dataframe(grid_data)
    builder.configure_default_column(
        filter=True,
        floatingFilter=True,
        sortable=True,
        resizable=True,
        minWidth=110,
    )
    builder.configure_column("_ROW", hide=True)
    if selectable:
        builder.configure_selection("single", use_checkbox=True)
    builder.configure_grid_options(
        quickFilterText=search_text.strip(),
        suppressDragLeaveHidesColumns=True,
    )
    response = AgGrid(
        grid_data,
        gridOptions=builder.build(),
        height=800 if fullscreen else default_height,
        fit_columns_on_grid_load=False,
        update_on=["selectionChanged"] if selectable else [],
        theme="streamlit",
        key=f"{key}_grid",
    )
    selected = response.selected_rows
    if selected is None:
        return []
    if isinstance(selected, pd.DataFrame):
        return selected["_ROW"].astype(int).tolist()
    return [int(row["_ROW"]) for row in selected]


def _render_master_workspace_category(category):
    master_source = clean_columns(master_df)
    if category == "OTHER PROCESS":
        table = build_other_process_table(master_source)
        if table.empty:
            st.info("No additional processes found in the master file.")
            return
        names = sorted(table["Process Name"].unique())
        chosen = st.selectbox(
            "Process",
            ["ALL"] + names,
            key="tna_other_process_pick",
        )
        if chosen != "ALL":
            table = table[table["Process Name"].eq(chosen)].reset_index(drop=True)
        st.subheader(f"OTHER PROCESS — {chosen}")
        _render_grid_table(
            table,
            f"tna_other_{normalize_text(chosen)}",
            code_objects=(build_other_process_table, _master_series),
        )
    else:
        include_done = st.checkbox(
            "Include fully packed orders",
            key="tna_c2p_include_done",
        )
        table = build_cut_to_pack_table(master_source, include_done)
        st.subheader("CUT TO PACK")
        if table.empty:
            st.info("No cut-to-pack rows found.")
            return
        _render_grid_table(
            table,
            "tna_cut_to_pack",
            code_objects=(build_cut_to_pack_table, _master_series),
        )


def _clicked_grid_cell(event):
    """Return (column, row dict) for an AG Grid cellClicked event."""
    if not isinstance(event, dict):
        return None, {}
    column = (
        event.get("colId")
        or (event.get("column") or {}).get("colId")
        or (event.get("colDef") or {}).get("field")
    )
    return column, (event.get("data") or {})


def build_sku_drill_table(order_rows):
    """One row per master SKU/design with master, WH, cutting, sewing and packing quantities."""
    frame = order_rows.loc[:, ~order_rows.columns.duplicated()].copy()
    out = pd.DataFrame(index=frame.index)
    out["Design No"] = _master_series(frame, ["DESIGN NO"])
    out["Design Name"] = _master_series(frame, ["DESIGN NAME"])
    out["Colour"] = _master_series(frame, ["COLOUR"])
    out["Product"] = _master_series(frame, ["PRODUCT"])
    out["Size"] = _master_series(frame, ["SIZE"])
    out["Process"] = _master_series(frame, ["PROCESS"])
    out["Master Qty"] = _master_series(frame, ["PO QTY"], "num")
    out["WH Qty"] = _master_series(frame, ["WH QTY"], "num")
    out["WH Balance"] = _master_series(frame, ["WH BALANCE TO REC"], "num")
    out["Cut Complete"] = _master_series(frame, ["CUTTING QTY"], "num")
    out["Cut Balance"] = _master_series(frame, ["CUTTING BAL"], "num")
    out["Sewing Complete"] = _master_series(frame, ["STITCHED QTY"], "num")
    out["Sewing Balance"] = _master_series(frame, ["SEW BLANCE QTY"], "num")
    out["Packing Complete"] = _master_series(frame, ["PACKED QTY"], "num")
    out["Packing Balance"] = _master_series(frame, ["PACKED BAL QTY"], "num")
    return out.reset_index(drop=True)


def build_design_process_progress(design_rows):
    """Yarn / YD / FD / Washing / WH qty, completed qty and % complete for one design."""
    sub = get_results_for_master_subset(design_rows)
    design_keys = set(design_rows["_DESIGN_KEY"].dropna().astype(str))

    def for_design(df):
        if df is None or df.empty or "_DESIGN_KEY" not in df.columns:
            return pd.DataFrame()
        return df[df["_DESIGN_KEY"].astype(str).isin(design_keys)]

    yd_wvg = for_design(sub.get("yd_wvg"))
    washing = pd.DataFrame()
    process_col = first_existing_column(yd_wvg, ["Process"]) if not yd_wvg.empty else None
    if process_col is not None:
        washing = yd_wvg[
            yd_wvg[process_col]
            .fillna("")
            .astype(str)
            .str.upper()
            .str.contains("WASH|SANFO|SOFTENER|SOFTNER", regex=True, na=False)
        ]

    specs = [
        ("Yarn", for_design(sub.get("yarn")),
         ["Order qty", "Qty Required", "Bundles/Kgs", "Bundles / Kg's", "Qty"],
         ["Recd qty", "Received Qty", "Delivered Qty", "Kora Yarn Recd Kgs"]),
        ("YD", for_design(sub.get("yd")),
         ["Order qty", "Bundles / Kg's"],
         ["Rec Kgs/Bun", "Yarn Dyed"]),
        ("FD", for_design(sub.get("fdfp")),
         ["QNTY IN MTRS", "STICHING QNTY. IN MTRS"],
         ["DYED & Print FABRIC RECEIVED QNTY", "FAB REC QTY IN PCS", "FD REC QTY IN PCS"]),
        ("Washing", washing,
         ["Process issued", "Order Qty"],
         ["Process recd"]),
    ]
    rows = []
    for name, source, qty_cols, done_cols in specs:
        qty = safe_numeric_sum(source, qty_cols) if len(source) else None
        done = safe_numeric_sum(source, done_cols) if len(source) else None
        rows.append((name, qty, done))
    rows.append((
        "WH",
        pd.to_numeric(_master_series(design_rows, ["PO QTY"], "num"), errors="coerce").sum(),
        pd.to_numeric(_master_series(design_rows, ["WH QTY"], "num"), errors="coerce").sum(),
    ))

    out = []
    for name, qty, done in rows:
        if qty is None or done is None:
            out.append({"Process": name, "Qty": "N/A", "Complete Qty": "N/A", "% Complete": "N/A"})
            continue
        pct = f"{done / qty * 100:.1f}%" if qty else "0.0%"
        out.append({
            "Process": name,
            "Qty": format_qty(qty),
            "Complete Qty": format_qty(done),
            "% Complete": pct,
        })
    return pd.DataFrame(out)


def _render_report_drill(filtered_master, drill):
    if not drill:
        return
    order_column = first_existing_column(filtered_master, ["ORDER NO"])
    if order_column is None:
        return
    order_rows = filtered_master[
        filtered_master[order_column].astype(str).str.strip().eq(drill["order"].strip())
    ]
    if order_rows.empty:
        return
    st.divider()

    if drill["column"] == "Master SKUs":
        st.subheader(f"Order {drill['order']} — Master SKUs")
        sku_table = build_sku_drill_table(order_rows)
        st.caption("Select a design row to see its process-wise progress.")
        selected_rows = _render_grid_table(
            sku_table,
            f"report_sku_{normalize_text(drill['order'])}",
            code_objects=(build_sku_drill_table, _master_series),
            selectable=True,
            default_height=300,
        )
        if selected_rows and selected_rows[0] < len(sku_table):
            design_no = str(sku_table.iloc[selected_rows[0]]["Design No"])
            design_rows = order_rows[
                _master_series(order_rows, ["DESIGN NO"]).eq(design_no)
            ]
            st.subheader(f"Design {design_no} — Process-wise progress")
            st.dataframe(
                build_design_process_progress(design_rows),
                width="stretch",
                hide_index=True,
            )
        return

    st.subheader(f"Order {drill['order']} — Process details ({drill['process']})")
    tokens = {
        part.strip().upper()
        for part in re.split(r"[|+]", drill["process"])
        if part.strip()
    }
    sub_results = get_results_for_master_subset(order_rows)
    sections = []
    if tokens & {"FD", "FDFP", "FP"}:
        sections += [
            ("FDFP", sub_results.get("fdfp")),
            ("GREIGE — current", sub_results.get("greige_current")),
            ("GREIGE — completed", sub_results.get("greige_completed")),
        ]
    if "YD" in tokens:
        sections += [
            ("YD", sub_results.get("yd")),
            ("YD WEAVING", sub_results.get("yd_wvg")),
        ]
    extras = sorted(tokens - {"FD", "FDFP", "FP", "YD", "SUB"})
    shown = False
    for title, table in sections:
        if table is None or len(table) == 0:
            continue
        shown = True
        table = table.loc[:, ~table.columns.duplicated()]
        table = table[[c for c in table.columns if not str(c).startswith("_")]]
        st.markdown(f"**{title}**")
        _render_grid_table(
            table.reset_index(drop=True),
            f"report_proc_{normalize_text(drill['order'])}_{normalize_text(title)}",
            code_objects=(_render_report_drill,),
            default_height=260,
        )
    if not shown:
        st.info("No source rows found for this order's processes.")
    if extras:
        st.caption(
            "Additional processes on this order: "
            + ", ".join(extras)
            + " (see OTHER PROCESS in TNA Workspace)."
        )


def _tna_workspace_display(source):
    display = pd.DataFrame(index=source.index)
    display["PP Meeting Date"] = source["PP Meeting Date"]
    display["Buyer"] = source["Buyer"]
    display["Order"] = source["Order"]
    display["Design No"] = source["Design"]
    display["Design Name"] = source["Design Name"]
    display["Card No"] = source["Card No"]
    display["Count"] = source["Count"]
    display["Kgs"] = pd.to_numeric(source["Quantity"], errors="coerce")
    display["Yarn Status"] = source["Yarn Status"]
    display["Completed Kgs"] = pd.to_numeric(
        source["Completed Qty"],
        errors="coerce",
    )
    display["Balance Kgs"] = (
        display["Kgs"] - display["Completed Kgs"]
    ).clip(lower=0)
    display["Process"] = source["Process"]
    display["Owner / Unit"] = source["Owner"]
    display["Location"] = source["Location"]
    display["PP Meeting Commitment"] = source["PP Meeting Commitment"]
    display["Latest Revised Commitment"] = source[
        "Latest Revised Commitment"
    ]
    display["Received Date"] = pd.to_datetime(
        source["Completed Date"],
        errors="coerce",
    )
    display["Current Status"] = source["Status Group"]
    display["Ageing Days"] = source["Ageing Days"]
    display["Feedback"] = source["Feedback"]
    display["_ENTITY_KEY"] = source["_ENTITY_KEY"]
    display["_STATUS_TYPE"] = source["_STATUS_TYPE"]
    display["_DELAY_DAYS"] = source["_DELAY_DAYS"]
    return display


def render_tna_workspace_page():
    _render_dashboard_title("TNA WORKSPACE")
    initialize_tna_store()

    filtered_master = master_df
    if filtered_master.empty:
        st.info("No orders are available.")
        return

    # The build is row-by-row and slow; reuse it across Streamlit reruns
    # until data is refreshed or saved commitments change.
    cache_key = (
        str(st.session_state.get("last_refreshed_at")),
        len(filtered_master),
        hash(repr(sorted(load_tna_commitments().items(), key=lambda item: str(item[0])))),
    )
    cached = st.session_state.get("tna_workspace_cache")
    if cached is not None and cached[0] == cache_key:
        workspace_data = cached[1]
    else:
        with st.spinner("Building TNA workspace..."):
            results = get_results_for_master_subset(filtered_master)
            workspace_data = _build_tna_workspace_data(results)
        st.session_state["tna_workspace_cache"] = (cache_key, workspace_data)
    if workspace_data.empty:
        st.info("TNA information is not available for this selection.")
        return

    selected_category = st.sidebar.radio(
        "TNA Index",
        TNA_WORKSPACE_INDEX,
        key="tna_workspace_index",
    )
    process_options = sorted(
        workspace_data["Process"].dropna().astype(str).unique(),
        key=str.casefold,
    )
    current_actor = st.session_state.get("tna_workspace_actor_process")
    actor_index = (
        process_options.index(current_actor)
        if current_actor in process_options
        else 0
    )
    actor_process = st.sidebar.selectbox(
        "Acting process (login can be added later)",
        process_options,
        index=actor_index,
        key="tna_workspace_actor_process",
    )
    st.caption(
        "Task history is saved on this machine. Process selection identifies "
        "the acting team for now; it is not an individual login."
    )
    uploaded_process_file = st.sidebar.file_uploader(
        "Upload revised commitment file for this process",
        type=["xlsx", "xls", "csv"],
        key="tna_process_revision_upload",
    )
    if uploaded_process_file is not None:
        imported_rows = import_process_revision_excel(
            actor_process,
            uploaded_process_file,
        )
        if imported_rows:
            st.sidebar.success(
                f"Imported {imported_rows} revised commitment rows into the {actor_process} repository."
            )
            st.rerun()
        else:
            st.sidebar.warning(
                "The uploaded file could not be mapped to the revision fields. "
                "Please use Order, Design, Process, Revised Commitment, Feedback, and Rev.date columns."
            )

    if selected_category in ("OTHER PROCESS", "CUT TO PACK BY LOCATION WISE"):
        _render_master_workspace_category(selected_category)
        return

    category_data = workspace_data.loc[
        _tna_workspace_category_mask(workspace_data, selected_category)
    ].copy()
    if category_data.empty:
        st.info(
            f"No TNA rows are currently available for {selected_category}."
        )
        return

    status_options = [
        "Pending over due",
        "Pending on track",
        "Completed in delay",
        "Completed on time",
        "Yet to commit",
    ]
    selected_statuses = st.multiselect(
        "Show process status",
        status_options,
        default=status_options,
        key=f"tna_workspace_status_group_{normalize_text(selected_category)}",
    )
    category_data = category_data[
        category_data["Status Group"].isin(selected_statuses)
    ].copy()
    category_data = category_data.sort_values(
        ["_STATUS_TYPE", "Ageing Days", "Order", "Design"],
        ascending=[True, False, True, True],
    )
    if category_data.empty:
        st.info("No process rows match the selected status filter.")
        return

    group_counts = category_data["Status Group"].value_counts()
    _render_dashboard_kpis(
        [(name, f"{group_counts.get(name, 0):,}") for name in status_options]
        + [("Orders", f"{category_data['Order'].nunique():,}")],
        f"tna-workspace-{normalize_text(selected_category)}",
    )

    status_tab, inbox_tab = st.tabs(
        ["PROCESS STATUS & ORDER HISTORY", "TASKS ASSIGNED TO MY PROCESS"]
    )
    with status_tab:
        st.subheader(f"{selected_category} — Process Status")
        table_data = _tna_workspace_display(category_data)
        if selected_category in ("YD IN", "YD OSD"):
            table_data = table_data.rename(
                columns={"Received Date": "Dyed Yarn Received Date"}
            )
        visible_columns = [
            column
            for column in table_data.columns
            if column not in ("_ENTITY_KEY", "_STATUS_TYPE", "_DELAY_DAYS")
        ]
        category_key = normalize_text(selected_category)
        selected_rows = _render_grid_table(
            table_data[visible_columns],
            f"tna_workspace_{category_key}",
            code_objects=(
                _tna_workspace_category_mask,
                _tna_workspace_display,
                _build_tna_workspace_data,
            ),
            selectable=True,
        )
        if not selected_rows:
            st.info("Click an order/design row to view its history and actions.")
        else:
            selected_row = category_data.iloc[selected_rows[0]]
            entity_key = selected_row["_ENTITY_KEY"]
            order_no = selected_row["Order"]
            design_no = selected_row["Design"]
            process_name = selected_row["Process"]
            st.subheader(
                f"Order {order_no} · Design {design_no} · {process_name}"
            )
            detail_columns = st.columns(4)
            detail_columns[0].metric("Buyer", selected_row["Buyer"] or "—")
            detail_columns[1].metric(
                "Design",
                selected_row["Design Name"] or "—",
            )
            detail_columns[2].metric("Owner / Unit", selected_row["Owner"] or "—")
            detail_columns[3].metric(
                "Ageing Days",
                f"{selected_row['Ageing Days']:,}",
            )

            action_columns = st.columns(2)
            process_is_revisable = (
                selected_row["_STATUS_TYPE"] == "DELAY"
                or str(selected_row["Process"]).upper() in {
                    "FDFP",
                    "OTHER PROCESS",
                    "CUTTING",
                    "CHECKING",
                    "FILLING",
                    "PACKING",
                }
            )
            if process_is_revisable:
                with action_columns[0].form(
                    f"tna_recommit_form_{normalize_text(entity_key)}"
                ):
                    st.markdown("**Recommit process / save revised commitment**")
                    current_commitment = selected_row["Current Commitment"]
                    initial_date = (
                        current_commitment.date()
                        if pd.notna(current_commitment)
                        else pd.Timestamp.today().date()
                    )
                    revised_date = st.date_input(
                        "Revised commitment date",
                        value=initial_date,
                        key=f"tna_recommit_date_{normalize_text(entity_key)}",
                    )
                    feedback = st.text_area(
                        "Reason / feedback",
                        key=f"tna_recommit_feedback_{normalize_text(entity_key)}",
                    )
                    save_commitment = st.form_submit_button(
                        "Save revised commitment",
                        type="primary",
                        width="stretch",
                    )
                    if save_commitment:
                        save_tna_recommitment(
                            entity_key=entity_key,
                            order_no=order_no,
                            design_no=design_no,
                            process=process_name,
                            actor_process=actor_process,
                            revised_commitment=pd.Timestamp(revised_date),
                            feedback=feedback,
                        )
                        st.success("Revised commitment and history saved.")
                        st.rerun()
            else:
                with action_columns[0]:
                    st.info(
                        "Recommitment is enabled for delayed rows and for "
                        "FDFP / Other Process / Cut to Pack rows."
                    )

            available_assignees = [
                option for option in process_options if option != actor_process
            ]
            with action_columns[1].form(
                f"tna_task_form_{normalize_text(entity_key)}"
            ):
                st.markdown("**Raise support ticket / assign task**")
                task_type = st.selectbox(
                    "Request type",
                    ["Support ticket", "Task assignment"],
                    key=f"tna_task_type_{normalize_text(entity_key)}",
                )
                if available_assignees:
                    assigned_process = st.selectbox(
                        "Assign to process",
                        available_assignees,
                        key=f"tna_assignee_{normalize_text(entity_key)}",
                    )
                else:
                    assigned_process = ""
                    st.warning(
                        "No other process is available for assignment."
                    )
                task_title = st.text_input(
                    "Subject",
                    key=f"tna_task_title_{normalize_text(entity_key)}",
                )
                task_details = st.text_area(
                    "Task / support details",
                    key=f"tna_task_details_{normalize_text(entity_key)}",
                )
                task_priority = st.selectbox(
                    "Priority",
                    ["Normal", "High", "Urgent"],
                    key=f"tna_task_priority_{normalize_text(entity_key)}",
                )
                has_due_date = st.checkbox(
                    "Set a due date and time",
                    key=f"tna_task_has_due_{normalize_text(entity_key)}",
                )
                due_at = None
                if has_due_date:
                    due_columns = st.columns(2)
                    due_date = due_columns[0].date_input(
                        "Due date",
                        key=f"tna_task_due_date_{normalize_text(entity_key)}",
                    )
                    due_time = due_columns[1].time_input(
                        "Due time",
                        key=f"tna_task_due_time_{normalize_text(entity_key)}",
                    )
                    due_at = (
                        pd.Timestamp.combine(due_date, due_time)
                        .to_pydatetime()
                        .astimezone()
                    )
                submit_task = st.form_submit_button(
                    "Create and assign",
                    type="primary",
                    width="stretch",
                    disabled=not available_assignees,
                )
                if submit_task:
                    if not task_title.strip() or not task_details.strip():
                        st.error("Enter both a subject and task details.")
                    else:
                        create_tna_task(
                            entity_key=entity_key,
                            order_no=order_no,
                            design_no=design_no,
                            buyer=selected_row["Buyer"],
                            source_process=process_name,
                            assigned_process=assigned_process,
                            created_by_process=actor_process,
                            task_type=task_type,
                            title=task_title,
                            details=task_details,
                            priority=task_priority,
                            due_at=due_at,
                        )
                        st.success(
                            f"{task_type} assigned to {assigned_process}."
                        )
                        st.rerun()

            st.markdown("**Order / design history**")
            history = get_order_tna_history(order_no, design_no)
            related_tasks = list_tna_tasks()
            related_tasks = [
                task for task in related_tasks
                if task["entity_key"] == entity_key
            ]
            if history:
                history_frame = pd.DataFrame(history).rename(
                    columns={
                        "event_type": "Event",
                        "actor_process": "Updated by process",
                        "target_process": "Assigned to process",
                        "details": "Details",
                        "old_value": "Previous value",
                        "new_value": "New value",
                        "created_at": "Date / time",
                        "process": "Source process",
                    }
                )
                history_columns = [
                    column for column in [
                        "Date / time", "Event", "Source process",
                        "Updated by process", "Assigned to process",
                        "Details", "Previous value", "New value",
                    ]
                    if column in history_frame.columns
                ]
                st.dataframe(
                    history_frame[history_columns],
                    width="stretch",
                    hide_index=True,
                    height=min(280, 42 + 35 * len(history_frame)),
                )
            else:
                st.info("No saved changes or task history for this row yet.")
            if related_tasks:
                st.markdown("**Tasks and support tickets for this order/design**")
                task_history = pd.DataFrame(related_tasks)
                st.dataframe(
                    task_history[
                        [
                            "task_type", "title", "assigned_process",
                            "created_by_process", "priority", "status",
                            "created_at", "due_at", "completed_at",
                            "completion_notes",
                        ]
                    ].rename(
                        columns={
                            "task_type": "Type",
                            "title": "Subject",
                            "assigned_process": "Assigned process",
                            "created_by_process": "Raised by process",
                            "priority": "Priority",
                            "status": "Status",
                            "created_at": "Created at",
                            "due_at": "Due at",
                            "completed_at": "Completed at",
                            "completion_notes": "Completion notes",
                        }
                    ),
                    width="stretch",
                    hide_index=True,
                    height=min(280, 42 + 35 * len(task_history)),
                )

    with inbox_tab:
        st.subheader(f"Tasks assigned to {actor_process}")
        inbox_status = st.selectbox(
            "Task status",
            ["Pending", "Completed", "All"],
            key="tna_workspace_inbox_status",
        )
        tasks = list_tna_tasks(
            assigned_process=actor_process,
            status=None if inbox_status == "All" else inbox_status,
        )
        if not tasks:
            st.info("No tasks are currently assigned to this process.")
        else:
            task_frame = pd.DataFrame(tasks)
            now = pd.Timestamp.now(tz="UTC")
            created_dates = pd.to_datetime(
                task_frame["created_at"],
                errors="coerce",
                utc=True,
            )
            task_frame["Ageing Days"] = (
                (now - created_dates).dt.total_seconds() // 86400
            ).fillna(0).astype(int)
            task_display = task_frame[
                [
                    "order_no", "design_no", "buyer", "source_process",
                    "task_type", "title", "priority", "created_by_process",
                    "created_at", "due_at", "Ageing Days", "status",
                    "task_id",
                ]
            ].rename(
                columns={
                    "order_no": "Order",
                    "design_no": "Design",
                    "buyer": "Buyer",
                    "source_process": "Source process",
                    "task_type": "Type",
                    "title": "Subject",
                    "priority": "Priority",
                    "created_by_process": "Raised by process",
                    "created_at": "Created date / time",
                    "due_at": "Due date / time",
                    "status": "Status",
                    "task_id": "Task ID",
                }
            )
            task_event = st.dataframe(
                task_display,
                width="stretch",
                hide_index=True,
                height=360,
                key=f"tna_inbox_{normalize_text(actor_process)}",
                on_select="rerun",
                selection_mode="single-row",
            )
            selected_task_rows = (
                task_event.selection.rows if task_event is not None else []
            )
            if selected_task_rows:
                task = tasks[selected_task_rows[0]]
                st.markdown(
                    f"**{task['task_type']}: {task['title']}**  \n"
                    f"Order {task['order_no']} · Design {task['design_no']} · "
                    f"Raised by {task['created_by_process']}"
                )
                st.write(task["details"])
                if task["status"] == "Pending":
                    with st.form(f"complete_tna_task_{task['task_id']}"):
                        completion_notes = st.text_area(
                            "Completion update / hand-back note"
                        )
                        completed = st.form_submit_button(
                            "Mark task complete",
                            type="primary",
                        )
                        if completed:
                            complete_tna_task(
                                task["task_id"],
                                actor_process,
                                completion_notes,
                            )
                            st.success(
                                "Task completion and update history saved."
                            )
                            st.rerun()


def render_tna_dashboard_page():

    _render_dashboard_title("TNA DASHBOARD")
    filtered_master, _ = render_dashboard_filters(
        "tna_dashboard"
    )

    if filtered_master.empty:
        st.info("No orders match the selected buyer and delivery month.")
        return

    results = get_results_for_master_subset(
        filtered_master
    )
    design_tna = build_design_tna(results)
    tna_summary = build_tna_summary(design_tna)

    if tna_summary.empty:
        st.info("TNA information is not available for this selection.")
        return

    delayed = tna_summary[
        tna_summary["_STATUS_TYPE"] == "DELAY"
    ].copy()
    delayed_order_keys = {
        normalize_order_number(order)
        for order in delayed["Order"]
    }
    delayed_master = filtered_master[
        filtered_master["_ORDER_KEY"].isin(
            delayed_order_keys
        )
    ]
    delayed_order_qty = safe_numeric_sum(
        delayed_master,
        ["PO QTY"]
    ) or 0

    _render_dashboard_kpis(
        [
            ("Delayed Orders", f"{len(delayed_order_keys):,}"),
            ("Delayed Process Rows", f"{len(delayed):,}"),
            ("Delayed Order Qty", format_qty(delayed_order_qty)),
        ],
        "tna",
    )

    st.subheader("Delayed Orders — Process Drilldown")
    if delayed.empty:
        st.success("No delayed processes in this selection.")
    else:
        order_qty_by_key = (
            delayed_master.groupby("_ORDER_KEY")["PO QTY"]
            .apply(
                lambda values: pd.to_numeric(
                    values,
                    errors="coerce"
                ).sum()
            )
        )
        delayed["Order Qty"] = delayed["Order"].map(
            lambda order: order_qty_by_key.get(
                normalize_order_number(order),
                0
            )
        )
        delayed_display = delayed[
            ["Order", "Process", "Status", "Order Qty"]
        ].copy()
        delayed_display["Order Qty"] = (
            delayed_display["Order Qty"].apply(format_qty)
        )
        st.dataframe(
            delayed_display,
            width="stretch",
            hide_index=True,
            height=360,
        )

    st.subheader("On-Time Delivery by Process")
    completed = design_tna[
        design_tna["Completed Date"].notna()
        & design_tna["_STATUS_TYPE"].isin(["ONTIME", "DELAY"])
    ].copy()
    st.caption(
        "OTD % = completed process steps finished on or before commitment "
        "÷ completed process steps with a valid commitment date. "
        "Pending and undated-commitment steps are excluded. "
        "Trends show the latest 12 selected periods."
    )
    if completed.empty:
        st.info("No completed process steps are available for OTD reporting.")
        return

    completed["_PROCESS_DISPLAY"] = completed["Process"].fillna(
        "Not available"
    )
    process_otd = (
        completed.groupby("_PROCESS_DISPLAY")["_STATUS_TYPE"]
        .agg(
            **{
                "On Time": lambda statuses: int(statuses.eq("ONTIME").sum()),
                "Delayed": lambda statuses: int(statuses.eq("DELAY").sum()),
            }
        )
        .reset_index()
        .sort_values("_PROCESS_DISPLAY")
    )
    st.markdown("#### OTD split by process")
    st.caption(
        "Each pie shows completed steps with a valid commitment date: "
        "muted green = on time, muted pink = delayed."
    )
    process_columns = st.columns(min(3, len(process_otd)))
    for chart_index, (_, process_row) in enumerate(process_otd.iterrows()):
        column_index = chart_index % len(process_columns)
        process_column = process_columns[column_index]
        on_time_count = int(process_row["On Time"])
        delayed_count = int(process_row["Delayed"])
        completed_count = on_time_count + delayed_count
        otd_percentage = (
            on_time_count / completed_count * 100
            if completed_count
            else 0
        )
        pie_data = pd.DataFrame(
            {
                "Completion Status": ["On Time", "Delayed"],
                "Count": [on_time_count, delayed_count],
            }
        )
        with process_column:
            st.markdown(f"**{process_row['_PROCESS_DISPLAY']}**")
            _render_dashboard_kpis(
                [("OTD", f"{otd_percentage:.1f}%")],
                f"process-otd-{chart_index}",
            )
            st.vega_lite_chart(
                pie_data,
                {
                    "mark": {"type": "arc", "outerRadius": 72},
                    "encoding": {
                        "theta": {
                            "field": "Count",
                            "type": "quantitative",
                        },
                        "color": {
                            "field": "Completion Status",
                            "type": "nominal",
                            "scale": {
                                "domain": ["On Time", "Delayed"],
                                "range": ["#6F9867", "#C47E91"],
                            },
                            "legend": {"title": None},
                        },
                        "tooltip": [
                            {
                                "field": "Completion Status",
                                "type": "nominal",
                            },
                            {"field": "Count", "type": "quantitative"},
                        ],
                    },
                    "width": "container",
                    "height": 175,
                },
                key=f"tna_process_otd_pie_{chart_index}",
            )

    trend_period, chart_type = st.columns(2)
    period_grain = trend_period.selectbox(
        "Trend period",
        ["Month", "Week"],
        key="tna_performance_period",
    )
    if period_grain == "Week":
        completed["_TREND_MONTH"] = (
            completed["Completed Date"].dt.to_period("M")
        )
        available_months = sorted(
            completed["_TREND_MONTH"].dropna().unique(),
            reverse=True,
        )
        month_labels = {
            month: month.strftime("%b %Y")
            for month in available_months
        }
        selected_month_label = trend_period.selectbox(
            "Month to drill down",
            [month_labels[month] for month in available_months],
            key="tna_performance_week_month",
        )
        selected_month = next(
            month
            for month, label in month_labels.items()
            if label == selected_month_label
        )
        completed = completed[
            completed["_TREND_MONTH"] == selected_month
        ].copy()
    chart_mode = chart_type.radio(
        "Chart",
        ["OTD Percentage (Line)", "Completed Counts (Bar)"],
        horizontal=True,
        key="tna_performance_chart_type",
    )
    completed["_PERIOD_START"] = (
        completed["Completed Date"]
        .dt.to_period("M" if period_grain == "Month" else "W-SUN")
        .dt.start_time
    )
    if period_grain == "Month":
        completed["Period"] = completed["_PERIOD_START"].dt.strftime("%b %Y")
    else:
        completed["Period"] = (
            completed["_PERIOD_START"].dt.strftime("%d %b")
            + " - "
            + (
                completed["_PERIOD_START"] + pd.Timedelta(days=6)
            ).dt.strftime("%d %b")
        )

    period_starts = sorted(completed["_PERIOD_START"].unique())[-12:]
    completed = completed[
        completed["_PERIOD_START"].isin(period_starts)
    ].copy()
    period_labels = (
        completed[["_PERIOD_START", "Period"]]
        .drop_duplicates()
        .sort_values("_PERIOD_START")["Period"]
        .tolist()
    )
    performance = (
        completed.groupby(
            ["_PERIOD_START", "Period", "Process"],
            dropna=False,
        )
        .agg(
            **{
                "Completed Count": ("_STATUS_TYPE", "size"),
                "On Time": (
                    "_STATUS_TYPE",
                    lambda statuses: int(statuses.eq("ONTIME").sum()),
                ),
                "Delayed": (
                    "_STATUS_TYPE",
                    lambda statuses: int(statuses.eq("DELAY").sum()),
                ),
            }
        )
        .reset_index()
        .sort_values("_PERIOD_START")
    )
    if chart_mode == "OTD Percentage (Line)":
        performance["OTD %"] = (
            performance["On Time"]
            / performance["Completed Count"]
            * 100
        )
        st.vega_lite_chart(
            performance,
            {
            "mark": {"type": "line", "point": True},
            "encoding": {
                "x": {
                    "field": "Period",
                    "type": "ordinal",
                    "sort": period_labels,
                    "axis": {"labelAngle": -35, "title": None},
                },
                "y": {
                    "field": "OTD %",
                    "type": "quantitative",
                    "title": "On-Time Delivery (%)",
                    "scale": {"domain": [0, 100]},
                },
                "color": {
                    "field": "Process",
                    "type": "nominal",
                    "scale": {
                        "range": [
                            "#6D8FB6",
                            "#6F9867",
                            "#C47E91",
                            "#B89A5A",
                            "#9482A7",
                            "#87919B",
                            "#A6C49F",
                        ],
                    },
                    "legend": {"title": "Process"},
                },
                "tooltip": [
                    {"field": "Period", "type": "nominal"},
                    {"field": "Process", "type": "nominal"},
                    {
                        "field": "OTD %",
                        "type": "quantitative",
                        "format": ".1f",
                    },
                    {"field": "On Time", "type": "quantitative"},
                    {
                        "field": "Completed Count",
                        "type": "quantitative",
                    },
                ],
            },
            "width": "container",
                "height": 300,
            },
            key="tna_process_otd_percentage_chart",
        )
    else:
        available_processes = sorted(
            performance["Process"].fillna("Not Available").unique(),
            key=str.casefold,
        )
        selected_process = st.selectbox(
            "Process for count view",
            available_processes,
            key="tna_performance_count_process",
        )
        count_data = performance[
            performance["Process"].fillna("Not Available").eq(selected_process)
        ].copy()
        count_data = count_data.melt(
            id_vars=["_PERIOD_START", "Period"],
            value_vars=["On Time", "Delayed"],
            var_name="Completion Status",
            value_name="Count",
        )
        st.vega_lite_chart(
            count_data,
            {
            "mark": {"type": "bar"},
            "encoding": {
                "x": {
                    "field": "Period",
                    "type": "ordinal",
                    "sort": period_labels,
                    "axis": {"labelAngle": -35, "title": None},
                },
                "y": {
                    "field": "Count",
                    "type": "quantitative",
                    "title": "Completed Process Steps",
                },
                "xOffset": {
                    "field": "Completion Status",
                    "type": "nominal",
                },
                "color": {
                    "field": "Completion Status",
                    "type": "nominal",
                    "scale": {
                        "domain": ["On Time", "Delayed"],
                        "range": ["#6F9867", "#C47E91"],
                    },
                    "legend": {"title": None},
                },
                "tooltip": [
                    {"field": "Period", "type": "nominal"},
                    {
                        "field": "Completion Status",
                        "type": "nominal",
                    },
                    {"field": "Count", "type": "quantitative"},
                ],
            },
            "width": "container",
                "height": 300,
            },
            key="tna_process_completion_count_chart",
        )


def _dashboard_filter_values(source, column):
    if column not in source.columns:
        return ["ALL"]
    values = (
        source[column]
        .dropna()
        .astype(str)
        .str.strip()
    )
    return ["ALL"] + sorted(value for value in values.unique() if value)


def _render_dashboard_title(title):
    refreshed_at = st.session_state.get("last_refreshed_at")
    if refreshed_at is None:
        refreshed_at = pd.Timestamp.now()
        st.session_state.last_refreshed_at = refreshed_at
    slot = globals().get("_HEADER_SLOT")
    if slot is None:
        slot = st.empty()
    slot.markdown(
        '<div class="app-dashboard-title">'
        '<span class="app-dashboard-title-text">'
        f'ATLAS PPC AI - <span class="app-dashboard-subtitle">{title}</span>'
        "</span>"
        '<span class="app-dashboard-title-meta">'
        f"Last refreshed date: {refreshed_at:%d %b %Y}"
        "</span></div>",
        unsafe_allow_html=True,
    )


def _render_dashboard_kpis(metrics, key_prefix):
    if not metrics:
        return
    for row_start in range(0, len(metrics), 4):
        row_metrics = metrics[row_start : row_start + 4]
        columns = st.columns(4)
        for row_offset, (column, (label, value)) in enumerate(
            zip(columns, row_metrics)
        ):
            index = row_start + row_offset
            with column:
                with st.container(
                    key=f"dashboard-kpi-{key_prefix}-{index}",
                    border=True,
                ):
                    st.metric(label, value)
    import sys

    _code_dot(sys._getframe(1), extra_objects=(_render_dashboard_kpis,))


def _render_dashboard_view_selector(key_prefix):
    labels = {
        "kpi": ":material/dashboard: KPI & actions",
        "insights": ":material/monitoring: Insights",
        "details": ":material/table_view: Full details",
    }
    return st.segmented_control(
        "Dashboard view",
        options=list(labels),
        format_func=labels.__getitem__,
        default="kpi",
        key=f"{key_prefix}_dashboard_view",
        label_visibility="hidden",
        width="stretch",
    )


def _dashboard_unique_count(source, column):
    if column is None or column not in source.columns:
        return 0
    values = (
        source[column]
        .astype("string")
        .str.strip()
        .replace("", pd.NA)
        .dropna()
    )
    return int(values.nunique())


def _dashboard_average_days(source, candidates):
    column = first_existing_column(source, candidates)
    if column is None:
        return "Not tracked"
    values = pd.to_numeric(source[column], errors="coerce").dropna()
    if values.empty:
        return "Not tracked"
    return f"{values.mean():.1f} days"


def _dashboard_pending_task_count(process_name):
    initialize_tna_store()
    return len(
        list_tna_tasks(
            assigned_process=process_name,
            status="Pending",
        )
    )


def _render_dashboard_decision_summary(key, sections):
    with st.container(key=key, border=True):
        st.subheader("Summary & decisions")
        for row_start in range(0, len(sections), 2):
            row_sections = sections[row_start : row_start + 2]
            columns = st.columns(len(row_sections))
            for column, (label, text) in zip(columns, row_sections):
                with column:
                    st.markdown(f"**{label}**")
                    st.markdown(text)


def _filter_source_column(source, column, selected):
    if not selected or "ALL" in selected or column not in source.columns:
        return source.copy()
    return source[
        source[column].fillna("").astype(str).str.strip().isin(selected)
    ].copy()


def _dashboard_number(source, column, default=0):
    if column not in source.columns:
        return pd.Series(default, index=source.index, dtype="float64")
    return pd.to_numeric(source[column], errors="coerce").fillna(default)


def _classify_yd_dashboard_status(balance, order_qty, commitment_date, today, threshold_ratio=0.05):
    status = pd.Series("Completed", index=balance.index, dtype="object")
    order_qty = pd.to_numeric(order_qty, errors="coerce").fillna(0)
    balance = pd.to_numeric(balance, errors="coerce").fillna(0)
    threshold = order_qty * threshold_ratio

    yet_to_complete = (balance > threshold) & (order_qty > 0)
    small_remaining = (balance <= threshold) & (order_qty > 0)
    status.loc[small_remaining] = "Completed"

    has_commitment = commitment_date.notna()
    normalized_commitment = commitment_date.dt.normalize()

    status.loc[yet_to_complete & ~has_commitment] = "No commitment date"
    status.loc[
        yet_to_complete & has_commitment & (normalized_commitment <= today)
    ] = "Delayed"
    status.loc[
        yet_to_complete & has_commitment & (normalized_commitment > today)
    ] = "On track"
    return status


def _render_source_status_chart(chart_data, page_key):
    if chart_data.empty:
        st.info("No chart data is available for this selection.")
        return

    st.vega_lite_chart(
        chart_data,
        {
            "mark": {"type": "bar"},
            "encoding": {
                "x": {
                    "field": "Owner",
                    "type": "nominal",
                    "sort": "-y",
                    "axis": {"labelAngle": -35, "title": None},
                },
                "y": {
                    "field": "Status Qty",
                    "type": "quantitative",
                    "title": "Quantity",
                },
                "color": {
                    "field": "Status",
                    "type": "nominal",
                    "scale": {
                        "domain": [
                            "Completed",
                            "On track",
                            "Delayed",
                            "No commitment date",
                            "Weaving complete — awaiting process",
                            "Yet to receive — on track",
                            "Yet to receive — delayed",
                            "Yet to receive — no delivery date",
                            "Other / review",
                        ],
                        "range": [
                            "#5F8F59",
                            "#B89A5A",
                            "#C47E91",
                            "#87919B",
                            "#A6C49F",
                            "#B89A5A",
                            "#C47E91",
                            "#87919B",
                            "#6D8FB6",
                        ],
                    },
                    "legend": {"title": "Status"},
                },
                "tooltip": [
                    {"field": "Owner", "type": "nominal"},
                    {"field": "Status", "type": "nominal"},
                    {
                        "field": "Status Qty",
                        "type": "quantitative",
                        "format": ",.2f",
                    },
                    {"field": "Orders", "type": "quantitative"},
                ],
            },
            "width": "container",
            "height": 360,
        },
        key=page_key,
    )


def render_yarn_dashboard_page():
    _render_dashboard_title("YARN DASHBOARD")
    source = yarn_df.copy()
    if source.empty:
        st.info("The Yarn source sheet has no records.")
        return

    order_column = first_existing_column(
        source,
        ["Order No", "Order no", "ORDER NO"],
    )
    buyer_column = first_existing_column(source, ["Buyer", "Buyer No"])
    description_column = first_existing_column(
        source,
        ["Description", "Details", "Design No", "Design no"],
    )
    filters = st.columns(3)
    selected_buyer = filters[0].selectbox(
        "Buyer",
        _dashboard_filter_values(source, buyer_column)
        if buyer_column is not None
        else ["ALL"],
        key="yarn_dashboard_buyer",
    )
    order_options = (
        _dashboard_filter_values(source, order_column)
        if order_column is not None
        else ["ALL"]
    )
    selected_order = filters[1].selectbox(
        "Order",
        order_options,
        key="yarn_dashboard_order",
    )
    selected_status = filters[2].multiselect(
        "Status",
        [
            "ALL",
            "On time",
            "Delayed",
            "On track",
            "Received (date unavailable)",
            "No commitment date",
        ],
        default=["ALL"],
        key="yarn_dashboard_status",
    )
    source = _filter_source_column(
        source,
        buyer_column,
        [selected_buyer],
    )
    source = _filter_source_column(
        source,
        order_column,
        [selected_order],
    )
    commitment_column = first_existing_column(
        source,
        ["Yarn commitment", "Committed date", "Requirement date"],
    )
    completed_date_column = first_existing_column(
        source,
        ["Recd date", "Received date"],
    )
    source["_COMMIT_DATE"] = pd.to_datetime(
        source[commitment_column],
        errors="coerce",
        dayfirst=True,
    ) if commitment_column is not None else pd.Series(
        pd.NaT,
        index=source.index,
        dtype="datetime64[ns]",
    )
    source["_RECEIVED_DATE"] = pd.to_datetime(
        source[completed_date_column],
        errors="coerce",
        dayfirst=True,
    ) if completed_date_column is not None else pd.Series(
        pd.NaT,
        index=source.index,
        dtype="datetime64[ns]",
    )
    # Any entry in the received column (date or text) means received;
    # a blank cell means yet to receive.
    received_marker = (
        source[completed_date_column]
        .fillna("")
        .astype(str)
        .str.strip()
        .ne("")
        if completed_date_column is not None
        else pd.Series(False, index=source.index)
    )
    remarks = (
        source["Remarks"].fillna("").astype(str).str.strip().str.casefold()
        if "Remarks" in source.columns
        else pd.Series("", index=source.index)
    )
    remarks_on_time = remarks.str.contains(
        r"\bontime\b|\bon time\b",
        regex=True,
        na=False,
    )
    remarks_delayed = remarks.str.contains(
        r"\bdelay(?:ed)?\b",
        regex=True,
        na=False,
    )
    source["_IS_RECEIVED"] = (
        source["_RECEIVED_DATE"].notna() | received_marker
    )
    today = pd.Timestamp.today().normalize()
    source["_STATUS"] = "No commitment date"
    has_commitment = source["_COMMIT_DATE"].notna()
    has_received_date = source["_RECEIVED_DATE"].notna()
    received_without_date = source["_IS_RECEIVED"] & ~has_received_date
    on_time_by_date = (
        has_received_date
        & has_commitment
        & (
            source["_RECEIVED_DATE"].dt.normalize()
            <= source["_COMMIT_DATE"].dt.normalize()
        )
    )
    delayed_by_date = (
        has_received_date
        & has_commitment
        & (
            source["_RECEIVED_DATE"].dt.normalize()
            > source["_COMMIT_DATE"].dt.normalize()
        )
    )
    source.loc[on_time_by_date | (received_without_date & remarks_on_time), "_STATUS"] = (
        "On time"
    )
    source.loc[delayed_by_date | (received_without_date & remarks_delayed), "_STATUS"] = (
        "Delayed"
    )
    source.loc[
        received_without_date & ~remarks_on_time & ~remarks_delayed,
        "_STATUS",
    ] = "Received (date unavailable)"
    open_lines = ~source["_IS_RECEIVED"]
    source.loc[open_lines & has_commitment & (source["_COMMIT_DATE"] < today), "_STATUS"] = (
        "Delayed"
    )
    source.loc[open_lines & has_commitment & (source["_COMMIT_DATE"] >= today), "_STATUS"] = (
        "On track"
    )
    source["_OPEN_LINE"] = open_lines.astype(int)
    if selected_status and "ALL" not in selected_status:
        source = source[source["_STATUS"].isin(selected_status)].copy()
    if source.empty:
        st.info("No Yarn rows match the selected filters.")
        return

    sku_column = "_MATCH_KEY" if "_MATCH_KEY" in source.columns else None
    if sku_column is None:
        sku_column = description_column
    sku_count = (
        source[sku_column].replace("", pd.NA).dropna().nunique()
        if sku_column is not None
        else len(source)
    )
    order_count = (
        source[order_column].replace("", pd.NA).dropna().nunique()
        if order_column is not None
        else len(source)
    )
    selected_view = _render_dashboard_view_selector("yarn")
    delayed_order_count = _dashboard_unique_count(
        source.loc[source["_STATUS"].eq("Delayed")],
        order_column,
    )
    uncommitted_order_count = _dashboard_unique_count(
        source.loc[source["_STATUS"].eq("No commitment date")],
        order_column,
    )
    balance_column = first_existing_column(
        source,
        ["Balance to receive (kg)", "Balance Kgs", "Bal Kgs"],
    )
    balance_value = (
        f"{_dashboard_number(source, balance_column).sum():,.2f} kg"
        if balance_column is not None
        else "Not tracked"
    )
    average_lead_time = _dashboard_average_days(
        source,
        ["Lead time (days)", "Overall days taken"],
    )

    page_sections = {
        "kpi": ["yarn_kpi_panel"],
        "insights": [
            "yarn_otd_panel",
            "yarn_balance_panel",
            "yarn_summary_panel",
        ],
        "details": ["yarn_details_panel"],
    }
    hidden_sections = [
        f".st-key-{section}"
        for view_name, sections in page_sections.items()
        if view_name != selected_view
        for section in sections
    ]
    st.markdown(
        "<style>"
        + ", ".join(hidden_sections)
        + "{display:none!important;}"
        "</style>",
        unsafe_allow_html=True,
    )

    with st.container(key="yarn_kpi_panel"):
        _render_dashboard_kpis(
            [
                ("Orders", f"{order_count:,}"),
                ("Yarn lots / SKUs", f"{sku_count:,}"),
                (
                    "Received lines",
                    f"{int(source['_IS_RECEIVED'].sum()):,}",
                ),
                (
                    "Open yarn lines",
                    f"{int(source['_OPEN_LINE'].sum()):,}",
                ),
                ("Delayed orders", f"{delayed_order_count:,}"),
                (
                    "Yet to commit orders",
                    f"{uncommitted_order_count:,}",
                ),
                ("Balance to receive (kg)", balance_value),
                ("Average lead time", average_lead_time),
                (
                    "Assigned tasks",
                    f"{_dashboard_pending_task_count('YARN'):,}",
                ),
                ("Awaiting approvals", "Not tracked"),
                ("QA rejected items", "Not tracked"),
                ("Department redos", "Not tracked"),
            ],
            "yarn",
        )
        _render_dashboard_decision_summary(
            "yarn_decision_summary",
            [
                (
                    "What is happening",
                    f"{delayed_order_count:,} orders are delayed and "
                    f"{uncommitted_order_count:,} open orders have no "
                    "commitment date.",
                ),
                (
                    "Why it may be happening",
                    "The Yarn sheet records commitment and receipt dates, "
                    "but has no structured delay-cause, approval, QA, or "
                    "redo fields.",
                ),
                (
                    "Ageing",
                    "A lead-time or ageing value cannot be calculated from "
                    "the available Yarn columns.",
                ),
                (
                    "Best performance",
                    f"{int(source['_STATUS'].eq('On time').sum()):,} lines "
                    "are marked on time.",
                ),
                (
                    "Recommended action",
                    "Confirm supplier dates for uncommitted orders and "
                    "request revised ETAs for overdue receipts.",
                ),
            ],
        )
        st.caption(
            "Quantity, lead-time, approval, QA, and redo figures show "
            "“Not tracked” until those fields exist in the source workbook."
        )

    with st.container(key="yarn_otd_panel", border=True):
        st.subheader("Yarn On-Time Delivery Trend")
        if completed_date_column is None or commitment_column is None:
            st.info("Yarn OTD needs received-date and commitment-date columns.")
        else:
            trend = source[
                source["_RECEIVED_DATE"].notna()
                & source["_COMMIT_DATE"].notna()
            ].copy()
            trend["_COMPLETED_DATE"] = trend["_RECEIVED_DATE"]
            trend["_COMMIT_DATE"] = trend["_COMMIT_DATE"]
            trend = trend[
                trend["_COMPLETED_DATE"].notna()
                & trend["_COMMIT_DATE"].notna()
            ].copy()
            if trend.empty:
                st.info("No completed Yarn rows have both dates available.")
            else:
                trend_view = st.radio(
                    "Trend period",
                    ["Month-wise", "Week-wise"],
                    horizontal=True,
                    key="yarn_dashboard_trend_view",
                )
                if trend_view == "Week-wise":
                    trend["_MONTH"] = trend["_COMPLETED_DATE"].dt.to_period("M")
                    months = sorted(trend["_MONTH"].unique(), reverse=True)
                    labels = {month: month.strftime("%b %Y") for month in months}
                    selected_label = st.selectbox(
                        "Month to drill down",
                        [labels[month] for month in months],
                        key="yarn_dashboard_trend_month",
                    )
                    selected_month = next(
                        month
                        for month, label in labels.items()
                        if label == selected_label
                    )
                    trend = trend[trend["_MONTH"] == selected_month].copy()
                grain = "M" if trend_view == "Month-wise" else "W-SUN"
                trend["_PERIOD_START"] = (
                    trend["_COMPLETED_DATE"].dt.to_period(grain).dt.start_time
                )
                if trend_view == "Month-wise":
                    trend["Period"] = trend["_PERIOD_START"].dt.strftime(
                        "%b %Y"
                    )
                else:
                    trend["Period"] = (
                        trend["_PERIOD_START"].dt.strftime("%d %b")
                        + " - "
                        + (
                            trend["_PERIOD_START"]
                            + pd.Timedelta(days=6)
                        ).dt.strftime("%d %b")
                    )
                trend["_ON_TIME"] = (
                    trend["_COMPLETED_DATE"].dt.normalize()
                    <= trend["_COMMIT_DATE"].dt.normalize()
                )
                otd = (
                    trend.groupby(["_PERIOD_START", "Period"], dropna=False)
                    .agg(
                        Completed=("_ON_TIME", "size"),
                        On_Time=("_ON_TIME", "sum"),
                    )
                    .reset_index()
                    .sort_values("_PERIOD_START")
                )
                otd["OTD %"] = (
                    otd["On_Time"].div(otd["Completed"]).mul(100).round(1)
                )
                st.vega_lite_chart(
                    otd,
                    {
                        "mark": {
                            "type": "line",
                            "point": {"filled": True, "size": 75},
                            "interpolate": "monotone",
                            "color": "#6D8FB6",
                            "strokeWidth": 3,
                        },
                        "encoding": {
                            "x": {
                                "field": "Period",
                                "type": "ordinal",
                                "sort": otd["Period"].tolist(),
                                "axis": {"labelAngle": -25, "title": None},
                            },
                            "y": {
                                "field": "OTD %",
                                "type": "quantitative",
                                "title": "On-time delivery (%)",
                                "scale": {"domain": [0, 100]},
                            },
                            "tooltip": [
                                {"field": "Period", "type": "ordinal"},
                                {"field": "OTD %", "type": "quantitative"},
                                {"field": "On_Time", "type": "quantitative"},
                                {"field": "Completed", "type": "quantitative"},
                            ],
                        },
                        "width": "container",
                        "height": 280,
                    },
                    key="yarn_dashboard_otd_chart",
                )

    with st.container(key="yarn_balance_panel", border=True):
        st.subheader("Open Yarn Lines by Commitment Month")
        dated_balance = source[source["_COMMIT_DATE"].notna()].copy()
        if dated_balance.empty:
            st.info("No Yarn balance with commitment dates is available.")
        else:
            dated_balance["_PERIOD_START"] = (
                dated_balance["_COMMIT_DATE"].dt.to_period("M").dt.start_time
            )
            dated_balance["Period"] = dated_balance[
                "_PERIOD_START"
            ].dt.strftime("%b %Y")
            monthly_balance = (
                dated_balance.groupby(
                    ["_PERIOD_START", "Period"],
                    dropna=False,
                )
                .agg(
                    **{
                        "Open Yarn Lines": ("_OPEN_LINE", "sum"),
                        "Orders": (
                            order_column if order_column is not None else "_STATUS",
                            "nunique",
                        ),
                    }
                )
                .reset_index()
                .sort_values("_PERIOD_START")
            )
            st.vega_lite_chart(
                monthly_balance,
                {
                    "mark": {
                        "type": "bar",
                        "color": "#6D8FB6",
                        "cornerRadiusTopLeft": 5,
                        "cornerRadiusTopRight": 5,
                    },
                    "encoding": {
                        "x": {
                            "field": "Period",
                            "type": "ordinal",
                            "sort": monthly_balance["Period"].tolist(),
                            "axis": {"labelAngle": -30, "title": None},
                        },
                        "y": {
                            "field": "Open Yarn Lines",
                            "type": "quantitative",
                            "title": "Open yarn lines",
                        },
                        "tooltip": [
                            {"field": "Period", "type": "ordinal"},
                            {"field": "Open Yarn Lines", "type": "quantitative"},
                            {"field": "Orders", "type": "quantitative"},
                        ],
                    },
                    "width": "container",
                    "height": 280,
                },
                key="yarn_dashboard_monthly_balance",
            )

    with st.container(key="yarn_summary_panel", border=True):
        st.subheader("Dynamic Yarn Summary")
        dimension_map = {
            "Buyer": buyer_column,
            "Order": order_column,
            "Description": description_column,
        }
        available_dimensions = [
            label
            for label, column_name in dimension_map.items()
            if column_name is not None
        ]
        selected_dimensions = st.multiselect(
            "Summary columns",
            available_dimensions,
            default=available_dimensions,
            key="yarn_dashboard_summary_dimensions",
        )
        summary_source = pd.DataFrame(index=source.index)
        for label in selected_dimensions:
            summary_source[label] = (
                source[dimension_map[label]]
                .astype("string")
                .fillna("Not assigned")
                .replace("", "Not assigned")
            )
        summary_source["Yarn Lines"] = 1
        summary_source["Received Lines"] = source["_IS_RECEIVED"].astype(int)
        summary_source["Open Lines"] = source["_OPEN_LINE"]
        summary_source["On-time Lines"] = source["_STATUS"].eq("On time").astype(int)
        summary_source["Delayed Lines"] = source["_STATUS"].eq("Delayed").astype(int)
        if selected_dimensions:
            summary = (
                summary_source.groupby(
                    selected_dimensions,
                    dropna=False,
                    as_index=False,
                )
                .agg(
                    **{
                        "Yarn Lines": ("Yarn Lines", "sum"),
                        "Received Lines": ("Received Lines", "sum"),
                        "Open Lines": ("Open Lines", "sum"),
                        "On-time Lines": ("On-time Lines", "sum"),
                        "Delayed Lines": ("Delayed Lines", "sum"),
                    }
                )
                .sort_values("Open Lines", ascending=False)
            )
        else:
            summary = pd.DataFrame(
                [
                    {
                        "Yarn Lines": summary_source["Yarn Lines"].sum(),
                        "Received Lines": summary_source["Received Lines"].sum(),
                        "Open Lines": summary_source["Open Lines"].sum(),
                        "On-time Lines": summary_source["On-time Lines"].sum(),
                        "Delayed Lines": summary_source["Delayed Lines"].sum(),
                    }
                ]
            )
        st.dataframe(
            summary,
            width="stretch",
            hide_index=True,
            height=300,
        )

    with st.container(key="yarn_details_panel", border=True):
        st.subheader("Yarn Order Details")
        detail_columns = [
            column
            for column in [
                buyer_column,
                order_column,
                commitment_column,
                description_column,
                completed_date_column,
                "Inspection cleared",
                "Remarks",
                "PO details",
            ]
            if column is not None and column in source.columns
        ]
        details = source[detail_columns].copy()
        details["Dashboard Status"] = source["_STATUS"]
        details["Open Line"] = source["_OPEN_LINE"]
        st.dataframe(
            details,
            width="stretch",
            hide_index=True,
            height=420,
        )


def render_yd_dashboard_page():
    _render_dashboard_title("YD OVER VIEW")
    selected_view = _render_dashboard_view_selector("yd")
    page_sections = {
        "kpi": [
            "yd_page1_kpis",
            "yd_action_summary",
        ],
        "insights": [
            "yd_otd_panel",
            "yd_balance_controls",
            "yd_month_balance",
            "yd_location_balance",
            "yd_lot_ranges",
        ],
        "details": [
            "yd_dynamic_summary",
            "yd_unit_summary",
            "yd_order_details",
        ],
    }
    hidden_sections = [
        f".st-key-{section}"
        for view_name, sections in page_sections.items()
        if view_name != selected_view
        for section in sections
    ]
    st.markdown(
        "<style>"
        + ", ".join(hidden_sections)
        + "{display:none!important;}"
        "</style>",
        unsafe_allow_html=True,
    )

    today = pd.Timestamp.today().normalize()
    source = yd_df.copy()
    if source.empty:
        st.info("The YD source sheet has no records.")
        return

    quantity_unit_column = first_existing_column(
        source,
        ["Bundles / Kg's", "UOM"],
    )
    if quantity_unit_column is None:
        st.error(
            "The YD source sheet is missing its quantity unit column "
            "(expected 'Bundles / Kg\\'s' or 'UOM')."
        )
        return
    source = source[
        source[quantity_unit_column]
        .fillna("")
        .astype(str)
        .str.strip()
        .str.casefold()
        .isin(["kg", "kgs"])
    ].copy()
    if source.empty:
        st.info("The YD source sheet has no Kgs records.")
        return

    filters = st.columns(5)
    buyers = _dashboard_filter_values(source, "Buyer")
    units = _dashboard_filter_values(source, "Dyed By")
    order_column = first_existing_column(source, ["Order no", "Order No"])
    supplier_column = first_existing_column(
        source,
        ["Supplier", "Mill Name", "Mill"],
    )
    orders = (
        _dashboard_filter_values(source, order_column)
        if order_column is not None
        else ["ALL"]
    )
    suppliers = (
        _dashboard_filter_values(source, supplier_column)
        if supplier_column is not None
        else ["ALL"]
    )
    selected_buyers = filters[0].multiselect(
        "Buyer",
        buyers,
        default=["ALL"],
        key="yd_dashboard_buyers",
    )
    selected_units = filters[1].multiselect(
        "Dyeing Unit",
        units,
        default=["ALL"],
        key="yd_dashboard_units",
    )
    selected_orders = filters[2].multiselect(
        "Order",
        orders,
        default=["ALL"],
        key="yd_dashboard_orders",
    )
    selected_suppliers = filters[3].multiselect(
        "Supplier",
        suppliers,
        default=["ALL"],
        key="yd_dashboard_suppliers",
        disabled=supplier_column is None,
    )
    selected_status = filters[4].multiselect(
        "Status",
        ["ALL", "Completed", "Delayed", "On track", "No commitment date"],
        default=["ALL"],
        key="yd_dashboard_status",
    )

    source = _filter_source_column(source, "Buyer", selected_buyers)
    source = _filter_source_column(source, "Dyed By", selected_units)
    source = _filter_source_column(source, order_column, selected_orders)
    source = _filter_source_column(
        source,
        supplier_column,
        selected_suppliers,
    )
    source["_ORDER_QTY"] = _dashboard_number(source, "Order qty")
    source["_RECEIVED_QTY"] = _dashboard_number(source, "Rec Kgs/Bun")
    source["_BALANCE_QTY"] = _dashboard_number(
        source,
        "Bal to rec Bun/Kgs",
        default=float("nan"),
    )
    fallback_balance = (
        source["_ORDER_QTY"] - source["_RECEIVED_QTY"]
    ).clip(lower=0)
    source["_BALANCE_QTY"] = (
        source["_BALANCE_QTY"]
        .fillna(fallback_balance)
        .clip(lower=0)
    )
    source["_COMMIT_DATE"] = (
        pd.to_datetime(
            source["PP meeting commitment date"],
            errors="coerce",
            dayfirst=True,
        )
        if "PP meeting commitment date" in source.columns
        else pd.Series(
            pd.NaT,
            index=source.index,
            dtype="datetime64[ns]",
        )
    )
    source["_STATUS"] = _classify_yd_dashboard_status(
        source["_BALANCE_QTY"],
        source["_ORDER_QTY"],
        source["_COMMIT_DATE"],
        today,
        threshold_ratio=0.05,
    )
    source["_PROCESS_BALANCE_QTY"] = source["_BALANCE_QTY"].where(
        source["_STATUS"] != "Completed",
        0,
    )
    if "Yarn" not in source.columns:
        st.error("The YD source sheet is missing the Yarn status column.")
        return
    completed_yarn_statuses = {
        "",
        "rec",
        "completed",
        "stock",
        "mill stock",
    }
    source["_YARN_YET_TO_RECEIVE"] = ~(
        source["Yarn"]
        .fillna("")
        .astype(str)
        .str.strip()
        .str.casefold()
        .isin(completed_yarn_statuses)
    )
    if selected_status and "ALL" not in selected_status:
        source = source[source["_STATUS"].isin(selected_status)].copy()

    dyed_by = (
        source["Dyed By"]
        .fillna("")
        .astype(str)
        .str.strip()
        .str.casefold()
    )
    sku_column = "_MATCH_KEY" if "_MATCH_KEY" in source.columns else None
    if sku_column is None:
        sku_column = first_existing_column(
            source,
            ["Card No", "Design no", "Design No"],
        )
    sku_count = (
        source[sku_column]
        .replace("", pd.NA)
        .dropna()
        .nunique()
        if sku_column is not None
        else 0
    )
    yet_to_plan_mask = dyed_by.eq("")
    apm_balance = source.loc[
        dyed_by.eq("apm"),
        "_PROCESS_BALANCE_QTY",
    ].sum()
    osd_balance = source.loc[
        ~dyed_by.isin(["apm", ""]),
        "_PROCESS_BALANCE_QTY",
    ].sum()
    yet_to_plan_balance = source.loc[
        yet_to_plan_mask,
        "_PROCESS_BALANCE_QTY",
    ].sum()
    delayed_order_count = _dashboard_unique_count(
        source.loc[source["_STATUS"].eq("Delayed")],
        order_column,
    )
    uncommitted_order_count = _dashboard_unique_count(
        source.loc[source["_STATUS"].eq("No commitment date")],
        order_column,
    )
    total_balance = source["_PROCESS_BALANCE_QTY"].sum()
    vessel_column = first_existing_column(
        source,
        ["Vessel", "Vessel No", "Vessel Name"],
    )
    vessel_balance = (
        f"{total_balance:,.2f} kg across "
        f"{_dashboard_unique_count(source, vessel_column):,} vessels"
        if vessel_column is not None
        else "Not tracked"
    )
    average_lead_time = _dashboard_average_days(
        source,
        ["Overall days taken"],
    )
    if selected_view == "kpi":
        assigned_task_count = _dashboard_pending_task_count("YD")
        kpi_values = [
            ("Total orders", f"{_dashboard_unique_count(source, order_column):,}"),
            ("Total SKUs", f"{sku_count:,}"),
            ("Total Kgs", f"{source['_ORDER_QTY'].sum():,.2f}"),
            ("APM Kgs", f"{apm_balance:,.2f}"),
            ("OSD Kgs", f"{osd_balance:,.2f}"),
            ("Yet to plan Kgs", f"{yet_to_plan_balance:,.2f}"),
            ("Delayed orders", f"{delayed_order_count:,}"),
            ("Yet to commit orders", f"{uncommitted_order_count:,}"),
            ("Balance to receive (kg)", f"{total_balance:,.2f}"),
            ("Vessel-wise balance", vessel_balance),
            ("Average lead time", average_lead_time),
            ("Assigned tasks", f"{assigned_task_count:,}"),
            ("Awaiting approvals", "Not tracked"),
            ("QA rejected items", "Not tracked"),
            ("Department redos", "Not tracked"),
            ("Average loading %", "Not tracked"),
            ("Pending redo lots", "Not tracked"),
        ]
        with st.container(key="yd_page1_kpis"):
            _render_dashboard_kpis(kpi_values, "yd")
        _render_dashboard_decision_summary(
            "yd_action_summary",
            [
                (
                    "What is happening",
                    f"{delayed_order_count:,} orders are delayed; "
                    f"{uncommitted_order_count:,} open orders have no "
                    f"commitment date. {total_balance:,.2f} kg remains "
                    "to receive.",
                ),
                (
                    "Why it may be happening",
                    "The source provides commitment dates and dyeing-unit "
                    "assignments, but no delay-cause, vessel, capacity, "
                    "approval, QA, or redo fields.",
                ),
                (
                    "Ageing",
                    f"Average lead time: {average_lead_time}.",
                ),
                (
                    "Best performance",
                    f"{source['_STATUS'].eq('Completed').sum():,} rows are "
                    "complete; APM and other-unit balances are separated "
                    "above.",
                ),
                (
                    "Recommended action",
                    "Prioritize overdue and uncommitted orders by dyeing "
                    "unit; add vessel/capacity and QA/rework fields before "
                    "using those KPIs for decisions.",
                ),
            ],
        )
        st.caption(
            "The YD workbook has no vessel or capacity identifier. "
            "Vessel, approval, QA, and redo metrics are not tracked."
        )

    with st.container(key="yd_otd_panel", border=True):
        st.subheader("OTD Trend")
        st.caption(
            "OTD is completed YD rows received on or before their committed "
            "date, divided by completed rows with both dates available."
        )
        completed_date_column = first_existing_column(
            source,
            [
                "Dyed Yarn received date",
                "Yarn Dyed received date",
                "Received date",
            ],
        )
        otd_commitment_column = first_existing_column(
            source,
            [
                "Revised Committed date",
                "PP meeting commitment date",
                "Committed date",
            ],
        )
        if completed_date_column is None or otd_commitment_column is None:
            st.info(
                "OTD trend needs both a YD received date and a commitment "
                "date column."
            )
        else:
            otd_source = source[
                [completed_date_column, otd_commitment_column]
            ].copy()
            otd_source["_COMPLETED_DATE"] = pd.to_datetime(
                otd_source[completed_date_column],
                errors="coerce",
                dayfirst=True,
            )
            otd_source["_OTD_COMMIT_DATE"] = pd.to_datetime(
                otd_source[otd_commitment_column],
                errors="coerce",
                dayfirst=True,
            )
            otd_source = otd_source[
                otd_source["_COMPLETED_DATE"].notna()
                & otd_source["_OTD_COMMIT_DATE"].notna()
            ].copy()
            if otd_source.empty:
                st.info(
                    "No completed YD rows have both dates available for OTD."
                )
            else:
                period_grain = st.radio(
                    "OTD trend view",
                    ["Month-wise", "Week-wise"],
                    horizontal=True,
                    key="yd_dashboard_otd_period",
                )
                if period_grain == "Week-wise":
                    otd_source["_COMPLETION_MONTH"] = (
                        otd_source["_COMPLETED_DATE"].dt.to_period("M")
                    )
                    available_months = sorted(
                        otd_source["_COMPLETION_MONTH"].unique(),
                        reverse=True,
                    )
                    month_labels = {
                        month: month.strftime("%b %Y")
                        for month in available_months
                    }
                    selected_month_label = st.selectbox(
                        "Month to drill down",
                        [
                            month_labels[month]
                            for month in available_months
                        ],
                        key="yd_dashboard_otd_week_month",
                    )
                    selected_month = next(
                        month
                        for month, label in month_labels.items()
                        if label == selected_month_label
                    )
                    otd_source = otd_source[
                        otd_source["_COMPLETION_MONTH"] == selected_month
                    ].copy()
                grain = "M" if period_grain == "Month-wise" else "W-SUN"
                otd_source["_PERIOD_START"] = (
                    otd_source["_COMPLETED_DATE"]
                    .dt.to_period(grain)
                    .dt.start_time
                )
                if period_grain == "Month-wise":
                    otd_source["Period"] = (
                        otd_source["_PERIOD_START"].dt.strftime("%b %Y")
                    )
                else:
                    otd_source["Period"] = (
                        otd_source["_PERIOD_START"].dt.strftime("%d %b")
                        + " - "
                        + (
                            otd_source["_PERIOD_START"]
                            + pd.Timedelta(days=6)
                        ).dt.strftime("%d %b")
                    )
                latest_periods = sorted(
                    otd_source["_PERIOD_START"].unique()
                )[-12:]
                otd_source = otd_source[
                    otd_source["_PERIOD_START"].isin(latest_periods)
                ].copy()
                otd_source["_ON_TIME"] = (
                    otd_source["_COMPLETED_DATE"].dt.normalize()
                    <= otd_source["_OTD_COMMIT_DATE"].dt.normalize()
                )
                otd_trend = (
                    otd_source.groupby(
                        ["_PERIOD_START", "Period"],
                        dropna=False,
                    )
                    .agg(
                        **{
                            "Completed Rows": ("_ON_TIME", "size"),
                            "On Time": ("_ON_TIME", "sum"),
                        }
                    )
                    .reset_index()
                    .sort_values("_PERIOD_START")
                )
                otd_trend["OTD %"] = (
                    otd_trend["On Time"]
                    .div(otd_trend["Completed Rows"])
                    .mul(100)
                    .round(1)
                )
                period_order = otd_trend["Period"].tolist()
                st.vega_lite_chart(
                    otd_trend,
                    {
                        "mark": {
                            "type": "line",
                            "point": {"filled": True, "size": 75},
                            "interpolate": "monotone",
                            "color": "#6D8FB6",
                            "strokeWidth": 3,
                        },
                        "encoding": {
                            "x": {
                                "field": "Period",
                                "type": "ordinal",
                                "sort": period_order,
                                "axis": {
                                    "labelAngle": -25,
                                    "title": None,
                                },
                            },
                            "y": {
                                "field": "OTD %",
                                "type": "quantitative",
                                "title": "On-time delivery (%)",
                                "scale": {"domain": [0, 100]},
                            },
                            "tooltip": [
                                {"field": "Period", "type": "ordinal"},
                                {
                                    "field": "OTD %",
                                    "type": "quantitative",
                                    "format": ".1f",
                                },
                                {
                                    "field": "On Time",
                                    "type": "quantitative",
                                },
                                {
                                    "field": "Completed Rows",
                                    "type": "quantitative",
                                },
                            ],
                        },
                        "width": "container",
                        "height": 280,
                    },
                    key="yd_dashboard_otd_trend",
                )

    monthly_column, location_column = st.columns(2)
    balance_source = source[
        (source["_PROCESS_BALANCE_QTY"] > 0)
        & (
            source["_STATUS"].isin(["Delayed", "On track"])
            | source["_YARN_YET_TO_RECEIVE"]
        )
    ].copy()
    balance_source["_REPORT_SERIES"] = balance_source["_STATUS"].map(
        {
            "Delayed": "Backlog Balance",
            "On track": "Remaining Balance",
        }
    )
    balance_source.loc[
        balance_source["_YARN_YET_TO_RECEIVE"],
        "_REPORT_SERIES",
    ] = "Yarn Yet to Receive"
    with st.container(key="yd_balance_controls"):
        period_view = st.radio(
            "Balance chart view",
            ["Month-wise", "Week-wise"],
            horizontal=True,
            key="yd_dashboard_period_view",
        )
        selected_month = None
        if period_view == "Week-wise" and not balance_source.empty:
            balance_source["_COMMIT_MONTH"] = (
                balance_source["_COMMIT_DATE"].dt.to_period("M")
            )
            months = sorted(
                balance_source["_COMMIT_MONTH"].dropna().unique(),
                reverse=True,
            )
            if months:
                month_labels = {
                    period: period.strftime("%b %Y")
                    for period in months
                }
                selected_month_label = st.selectbox(
                    "Commitment month",
                    [month_labels[period] for period in months],
                    key="yd_dashboard_week_month",
                )
                selected_month = next(
                    period
                    for period, label in month_labels.items()
                    if label == selected_month_label
                )

    with monthly_column.container(
        key="yd_month_balance",
        border=True,
    ):
        st.subheader("Month-wise Balance (Kgs)")
        period_source = balance_source[
            balance_source["_COMMIT_DATE"].notna()
        ].copy()
        if selected_month is not None:
            period_source = period_source[
                period_source["_COMMIT_MONTH"] == selected_month
            ].copy()
            period_source["_PERIOD_START"] = (
                period_source["_COMMIT_DATE"]
                .dt.to_period("W-SUN")
                .dt.start_time
            )
            period_source["Period"] = (
                period_source["_PERIOD_START"].dt.strftime("%d %b")
                + " - "
                + (
                    period_source["_PERIOD_START"]
                    + pd.Timedelta(days=6)
                ).dt.strftime("%d %b")
            )
        else:
            period_source["_PERIOD_START"] = (
                period_source["_COMMIT_DATE"]
                .dt.to_period("M")
                .dt.start_time
            )
            period_source["Period"] = (
                period_source["_PERIOD_START"].dt.strftime("%b %Y")
            )

        if period_source.empty:
            st.info(
                "No dated backlog or remaining Kgs balance is available "
                "for this selection."
            )
        else:
            month_chart = (
                period_source.groupby(
                    ["_PERIOD_START", "Period", "_REPORT_SERIES"],
                    dropna=False,
                )
                .agg(
                    **{
                        "Balance (Kgs)": ("_PROCESS_BALANCE_QTY", "sum"),
                        "Orders": ("Order no", "nunique"),
                    }
                )
                .reset_index()
                .rename(columns={"_REPORT_SERIES": "Balance Type"})
            )
            period_order = (
                month_chart[["_PERIOD_START", "Period"]]
                .drop_duplicates()
                .sort_values("_PERIOD_START")["Period"]
                .tolist()
            )
            st.vega_lite_chart(
                month_chart,
                {
                    "mark": {
                        "type": "bar",
                        "cornerRadiusTopLeft": 5,
                        "cornerRadiusTopRight": 5,
                    },
                    "encoding": {
                        "x": {
                            "field": "Period",
                            "type": "ordinal",
                            "sort": period_order,
                            "axis": {
                                "labelAngle": -35,
                                "title": None,
                            },
                        },
                        "y": {
                            "field": "Balance (Kgs)",
                            "type": "quantitative",
                            "title": "Balance (Kgs)",
                        },
                        "color": {
                            "field": "Balance Type",
                            "type": "nominal",
                            "scale": {
                                "domain": [
                                    "Backlog Balance",
                                    "Remaining Balance",
                                    "Yarn Yet to Receive",
                                ],
                                "range": [
                                    "#C47E91",
                                    "#B89A5A",
                                    "#6D8FB6",
                                ],
                            },
                            "legend": {"title": "Dyeing balance"},
                        },
                        "tooltip": [
                            {"field": "Period", "type": "nominal"},
                            {
                                "field": "Balance Type",
                                "type": "nominal",
                            },
                            {
                                "field": "Balance (Kgs)",
                                "type": "quantitative",
                                "format": ",.2f",
                            },
                            {"field": "Orders", "type": "quantitative"},
                        ],
                    },
                    "width": "container",
                    "height": 270,
                },
                key=f"yd_dashboard_balance_{period_view.lower()}",
            )

    with location_column.container(
        key="yd_location_balance",
        border=True,
    ):
        st.subheader("Location-wise Booked / WIP Kgs")
        location_source = source[
            source["_PROCESS_BALANCE_QTY"] > 0
        ].copy()
        location_source["_LOCATION_BUCKET"] = "No commitment date"
        location_source.loc[
            location_source["_STATUS"] == "Delayed",
            "_LOCATION_BUCKET",
        ] = "Delayed"
        location_source.loc[
            location_source["_STATUS"].eq("On track")
            & location_source["_COMMIT_DATE"].le(
                today + pd.Timedelta(days=14)
            ),
            "_LOCATION_BUCKET",
        ] = "Due in next 14 days"
        location_source.loc[
            location_source["_STATUS"].eq("On track")
            & location_source["_COMMIT_DATE"].gt(
                today + pd.Timedelta(days=14)
            ),
            "_LOCATION_BUCKET",
        ] = "Future WIP"
        location_source.loc[
            location_source["_YARN_YET_TO_RECEIVE"]
            & location_source["_STATUS"].ne("Delayed"),
            "_LOCATION_BUCKET",
        ] = "Yarn yet to receive"
        if location_source.empty:
            st.info(
                "No booked or work-in-progress Kgs balance is available "
                "for this selection."
            )
        else:
            location_order = (
                location_source.assign(
                    _LOCATION=location_source["Dyed By"].fillna(
                        "Not assigned"
                    ).replace("", "Not assigned")
                )
                .groupby(
                    "_LOCATION",
                    dropna=False,
                )["_PROCESS_BALANCE_QTY"]
                .sum()
                .sort_values(ascending=False)
                .tolist()
            )
            location_chart = (
                location_source.assign(
                    _LOCATION=location_source["Dyed By"].fillna(
                        "Not assigned"
                    ).replace("", "Not assigned")
                )
                .groupby(
                    ["_LOCATION", "_LOCATION_BUCKET"],
                    dropna=False,
                )
                .agg(
                    **{
                        "Balance (Kgs)": ("_PROCESS_BALANCE_QTY", "sum"),
                        "Orders": ("Order no", "nunique"),
                    }
                )
                .reset_index()
                .rename(
                    columns={
                        "_LOCATION": "Location",
                        "_LOCATION_BUCKET": "Balance Type",
                    }
                )
            )
            st.vega_lite_chart(
                location_chart,
                {
                    "mark": {"type": "bar"},
                    "encoding": {
                        "x": {
                            "field": "Balance (Kgs)",
                            "type": "quantitative",
                            "title": "Balance (Kgs)",
                        },
                        "y": {
                            "field": "Location",
                            "type": "nominal",
                            "sort": location_order,
                            "axis": {
                                "labelAngle": 0,
                                "labelOverlap": False,
                                "labelLimit": 260,
                                "labelFontSize": 9,
                                "title": None,
                            },
                        },
                        "color": {
                            "field": "Balance Type",
                            "type": "nominal",
                            "scale": {
                                "domain": [
                                    "Delayed",
                                    "Due in next 14 days",
                                    "Future WIP",
                                    "Yarn yet to receive",
                                    "No commitment date",
                                ],
                                "range": [
                                    "#C47E91",
                                    "#B89A5A",
                                    "#6D8FB6",
                                    "#9482A7",
                                    "#87919B",
                                ],
                            },
                            "legend": {"title": "WIP timing"},
                        },
                        "tooltip": [
                            {"field": "Location", "type": "nominal"},
                            {
                                "field": "Balance Type",
                                "type": "nominal",
                            },
                            {
                                "field": "Balance (Kgs)",
                                "type": "quantitative",
                                "format": ",.2f",
                            },
                            {"field": "Orders", "type": "quantitative"},
                        ],
                    },
                    "width": "container",
                    "height": 300,
                },
                key="yd_dashboard_balance_by_location",
            )

    sku_balance_ranges = [
        "1–5",
        "6–10",
        "11–15",
        "16–20",
        "21–50",
        "51–100",
        "100–140",
        "141–200",
        "201–300",
        "301–500",
        "501–750",
        "751–1,000",
        "1,001 and above",
    ]
    source["_LOT_KEY"] = (
        source["_MATCH_KEY"].fillna("").astype(str)
        if "_MATCH_KEY" in source.columns
        else source.index.astype(str)
    )
    missing_lot_key = source["_LOT_KEY"].eq("")
    source.loc[missing_lot_key, "_LOT_KEY"] = [
        f"unkeyed-{index}"
        for index in source.index[missing_lot_key]
    ]
    sku_balance_source = (
        source.loc[source["_PROCESS_BALANCE_QTY"] > 0]
        .groupby(
            "_LOT_KEY",
            as_index=False,
            dropna=False,
        )
        .agg(_PROCESS_BALANCE_QTY=("_PROCESS_BALANCE_QTY", "sum"))
    )
    sku_balance_source["_BALANCE_RANGE"] = pd.cut(
        sku_balance_source["_PROCESS_BALANCE_QTY"],
        bins=[
            0, 5, 10, 15, 20, 50, 100, 140, 200, 300, 500,
            750, 1000, float("inf"),
        ],
        labels=sku_balance_ranges,
        right=True,
        include_lowest=True,
    )
    source["_BALANCE_RANGE"] = source["_LOT_KEY"].map(
        sku_balance_source.set_index("_LOT_KEY")["_BALANCE_RANGE"]
    )
    sku_range_counts = (
        sku_balance_source.dropna(subset=["_BALANCE_RANGE"])
        .groupby("_BALANCE_RANGE", observed=True)["_LOT_KEY"]
        .nunique()
        .rename("No. of Lots")
        .rename_axis("Balance Range (Kgs)")
        .reset_index()
    )
    range_order = (
        sku_range_counts.sort_values(
            "No. of Lots",
            ascending=False,
            kind="stable",
        )
        ["Balance Range (Kgs)"]
        .astype(str)
        .tolist()
    )
    with st.container(key="yd_dynamic_summary", border=True):
        st.subheader("Dynamic Summary")
        summary_field_map = {
            "Card No": first_existing_column(
                source,
                ["Card No", "Design no", "Design No"],
            ),
            "Count": first_existing_column(source, ["Count"]),
            "Colour": first_existing_column(source, ["Colour"]),
            "Supplier": supplier_column,
            "Buyer": first_existing_column(source, ["Buyer"]),
            "Order": order_column,
        }
        summary_fields = [
            label
            for label, column_name in summary_field_map.items()
            if column_name is not None
        ]
        selected_summary_fields = st.multiselect(
            "Summary columns",
            summary_fields,
            default=summary_fields,
            key="yd_dashboard_summary_columns",
            help="Choose which template fields appear in the summary.",
        )
        summary_source = pd.DataFrame(index=source.index)
        for label in selected_summary_fields:
            summary_source[label] = (
                source[summary_field_map[label]]
                .astype("string")
                .fillna("Not assigned")
                .replace("", "Not assigned")
                .astype(str)
            )
        summary_source["_TOTAL_KGS"] = source["_ORDER_QTY"]
        summary_source["_YTP_KGS"] = source["_PROCESS_BALANCE_QTY"].where(
            yet_to_plan_mask,
            0,
        )
        summary_aggregations = {
            "Kgs": ("_TOTAL_KGS", "sum"),
            "Yet to Plan Kgs": ("_YTP_KGS", "sum"),
        }
        if selected_summary_fields:
            dynamic_summary = (
                summary_source.groupby(
                    selected_summary_fields,
                    dropna=False,
                    as_index=False,
                )
                .agg(**summary_aggregations)
                .sort_values("Kgs", ascending=False)
            )
        else:
            dynamic_summary = pd.DataFrame(
                [
                    {
                        "Kgs": summary_source["_TOTAL_KGS"].sum(),
                        "Yet to Plan Kgs": summary_source["_YTP_KGS"].sum(),
                    }
                ]
            )
        st.dataframe(
            dynamic_summary,
            width="stretch",
            hide_index=True,
            height=280,
        )
    with st.container(key="yd_lot_ranges", border=True):
        st.subheader("No. of Lots by Balance Range (Kgs)")
        if sku_range_counts.empty:
            st.info("No lots with a positive process balance are available.")
        else:
            st.vega_lite_chart(
                sku_range_counts,
                {
                    "mark": {
                        "type": "bar",
                        "color": "#6D8FB6",
                        "cornerRadiusTopLeft": 5,
                        "cornerRadiusTopRight": 5,
                    },
                    "encoding": {
                        "x": {
                            "field": "Balance Range (Kgs)",
                            "type": "ordinal",
                            "sort": range_order,
                            "axis": {"labelAngle": -30, "title": None},
                        },
                        "y": {
                            "field": "No. of Lots",
                            "type": "quantitative",
                            "title": "Number of lots",
                        },
                        "tooltip": [
                            {
                                "field": "Balance Range (Kgs)",
                                "type": "ordinal",
                            },
                            {
                                "field": "No. of Lots",
                                "type": "quantitative",
                            },
                        ],
                    },
                    "width": "container",
                    "height": 280,
                },
                key="yd_dashboard_sku_balance_ranges",
            )
    with st.container(key="yd_unit_summary", border=True):
        st.subheader("Dyeing Unit Summary")
        unit_dimension_map = {
            "Dyeing Unit": "Dyed By",
            "Buyer": first_existing_column(source, ["Buyer"]),
            "Order": order_column,
            "Supplier": supplier_column,
            "Qty Range": "_BALANCE_RANGE",
        }
        unit_dimensions = [
            label
            for label, column_name in unit_dimension_map.items()
            if column_name is not None
        ]
        unit_metric_options = [
            "Orders",
            "Received Qty (Kgs)",
            "Process Balance (Kgs)",
            "Delayed Rows",
            "Yet to Plan Kgs",
            "Lots",
        ]
        default_unit_columns = [
            column
            for column in [
                "Dyeing Unit",
                "Orders",
                "Received Qty (Kgs)",
                "Process Balance (Kgs)",
                "Delayed Rows",
            ]
            if column in unit_dimensions + unit_metric_options
        ]
        selected_unit_columns = st.multiselect(
            "Summary columns",
            unit_dimensions + unit_metric_options,
            default=default_unit_columns,
            key="yd_dashboard_unit_summary_columns",
            help=(
                "Buyer, order, supplier, and quantity range can be added "
                "or removed from the unit summary."
            ),
        )
        selected_unit_dimensions = [
            column
            for column in selected_unit_columns
            if column in unit_dimensions
        ]
        selected_unit_metrics = [
            column
            for column in selected_unit_columns
            if column in unit_metric_options
        ]
        unit_source = pd.DataFrame(index=source.index)
        for label in selected_unit_dimensions:
            unit_source[label] = (
                source[unit_dimension_map[label]]
                .astype("string")
                .fillna("Not assigned")
                .replace("", "Not assigned")
                .astype(str)
            )
        order_summary_column = order_column or "Order no"
        unit_source["_ORDER_KEY"] = (
            source[order_summary_column]
            .fillna("")
            .astype(str)
            .str.strip()
            .replace("", pd.NA)
        )
        unit_source["_RECEIVED_QTY"] = source["_RECEIVED_QTY"]
        unit_source["_PROCESS_BALANCE_QTY"] = source[
            "_PROCESS_BALANCE_QTY"
        ]
        unit_source["_YTP_KGS"] = source["_PROCESS_BALANCE_QTY"].where(
            yet_to_plan_mask,
            0,
        )
        unit_source["_DELAYED"] = source["_STATUS"].eq("Delayed").astype(int)
        unit_source["_LOT_KEY"] = source["_LOT_KEY"]
        metric_aggregations = {
            "Orders": ("_ORDER_KEY", "nunique"),
            "Received Qty (Kgs)": ("_RECEIVED_QTY", "sum"),
            "Process Balance (Kgs)": ("_PROCESS_BALANCE_QTY", "sum"),
            "Delayed Rows": ("_DELAYED", "sum"),
            "Yet to Plan Kgs": ("_YTP_KGS", "sum"),
            "Lots": ("_LOT_KEY", "nunique"),
        }
        selected_metric_aggregations = {
            column: metric_aggregations[column]
            for column in selected_unit_metrics
        }
        if not selected_unit_columns:
            st.info("Select one or more columns to display this summary.")
            unit_summary = pd.DataFrame()
        elif selected_unit_dimensions and selected_metric_aggregations:
            unit_summary = (
                unit_source.groupby(
                    selected_unit_dimensions,
                    dropna=False,
                    as_index=False,
                )
                .agg(**selected_metric_aggregations)
            )
        elif selected_unit_dimensions:
            unit_summary = (
                unit_source[selected_unit_dimensions]
                .drop_duplicates()
                .reset_index(drop=True)
            )
        else:
            unit_summary = pd.DataFrame(
                [
                    {
                        column: getattr(
                            unit_source[metric_aggregations[column][0]],
                            metric_aggregations[column][1],
                        )()
                        for column in selected_unit_metrics
                    }
                ]
            )
        if "Process Balance (Kgs)" in unit_summary.columns:
            unit_summary = unit_summary.sort_values(
                "Process Balance (Kgs)",
                ascending=False,
            )
        st.dataframe(
            unit_summary,
            width="stretch",
            hide_index=True,
            height=280,
        )
    with st.container(key="yd_order_details", border=True):
        st.subheader("YD Order / Colour Details")
        display_columns = [
            column
            for column in [
                "Buyer", "Order no", "Colour", "Card No", "Count",
                "Order qty", "Rec Kgs/Bun", "Bal to rec Bun/Kgs", "Dyed By",
                "PP meeting commitment date", "Revised Committed date", "Yarn",
                "Dyed Yarn received date", "Ageing", "Remarks",
            ]
            if column in source.columns
        ]
        detail = source[display_columns].copy()
        detail.insert(
            len(detail.columns),
            "Dashboard Status",
            source["_STATUS"].to_numpy(),
        )
        detail.insert(
            len(detail.columns),
            "Process Balance (Kgs)",
            source["_PROCESS_BALANCE_QTY"].to_numpy(),
        )
        st.dataframe(
            detail,
            width="stretch",
            hide_index=True,
            height=320,
        )


def render_yd_wvg_dashboard_page():
    _render_dashboard_title("YD WEAVING DASHBOARD")
    source = yd_wvg_df.copy()

    view_column, warping_column = st.columns(
        [5, 1],
        vertical_alignment="center",
    )
    with view_column:
        selected_view = _render_dashboard_view_selector("yd_wvg")
    if warping_column.button(
        "Warping WIP",
        icon=":material/sync_problem:",
        width="stretch",
        key="yd_wvg_warping_report_button",
    ):
        st.session_state["yd_wvg_warping_report_open"] = True
        st.rerun()

    if st.session_state.get("yd_wvg_warping_report_open", False):
        if st.button(
            "Back to YD weaving dashboard",
            icon=":material/arrow_back:",
            key="yd_wvg_warping_report_back",
        ):
            st.session_state["yd_wvg_warping_report_open"] = False
            st.rerun()
        render_yd_wvg_warping_report_page()
        return

    st.caption(
        "Weaving and fabric-washing status from the YD-Wvg source sheet. "
        "Quantity summaries stay separated by UOM."
    )

    if source.empty:
        st.info("The YD-Weaving source sheet has no records.")
        return

    filters = st.columns(4)
    selected_buyers = filters[0].multiselect(
        "Buyer",
        _dashboard_filter_values(source, "Buyer "),
        default=["ALL"],
        key="yd_wvg_dashboard_buyers",
    )
    selected_controllers = filters[1].multiselect(
        "Controller",
        _dashboard_filter_values(source, "Controller"),
        default=["ALL"],
        key="yd_wvg_dashboard_controllers",
    )
    selected_uoms = filters[2].multiselect(
        "UOM",
        _dashboard_filter_values(source, "UOM"),
        default=["ALL"],
        key="yd_wvg_dashboard_uoms",
    )
    selected_status = filters[3].multiselect(
        "Status",
        [
            "ALL",
            "Completed",
            "Weaving complete — awaiting process",
            "Yet to receive — on track",
            "Yet to receive — delayed",
            "Yet to receive — no delivery date",
            "Other / review",
        ],
        default=["ALL"],
        key="yd_wvg_dashboard_status",
    )
    source = _filter_source_column(source, "Buyer ", selected_buyers)
    source = _filter_source_column(source, "Controller", selected_controllers)
    source = _filter_source_column(source, "UOM", selected_uoms)

    source["_ORDER_QTY"] = _dashboard_number(source, "Order Qty").clip(lower=0)
    source["_WVG_RECEIVED"] = _dashboard_number(
        source,
        "Wvg received qty",
    ).clip(lower=0)
    source["_WVG_COMPLETED"] = source[
        ["_ORDER_QTY", "_WVG_RECEIVED"]
    ].min(axis=1)
    source["_WVG_BALANCE"] = (
        source["_ORDER_QTY"] - source["_WVG_COMPLETED"]
    ).clip(lower=0)
    source["_PROCESS_ISSUED"] = _dashboard_number(source, "Process issued").clip(
        lower=0
    )
    source["_PROCESS_COMPLETED"] = _dashboard_number(source, "Process recd").clip(
        lower=0
    )
    source["_PROCESS_WIP"] = _dashboard_number(source, "Process WIP").clip(lower=0)
    process_name = (
        source["Process"].fillna("").astype(str)
        if "Process" in source.columns
        else pd.Series("", index=source.index)
    )
    is_fabric_washing = process_name.str.contains(
        "FABRIC\\s*WASHING",
        case=False,
        regex=True,
        na=False,
    )
    process_status = (
        source["Process Status"].fillna("").astype(str).str.strip().str.lower()
        if "Process Status" in source.columns
        else pd.Series("", index=source.index)
    )
    washing_completed = (
        is_fabric_washing
        & (
            process_status.str.contains("completed", na=False)
            | (
                (source["_PROCESS_ISSUED"] > 0)
                & (source["_PROCESS_COMPLETED"] >= source["_PROCESS_ISSUED"])
            )
        )
    )
    source["_DELIVERY_DATE"] = pd.to_datetime(
        source["EX FACTORY"],
        errors="coerce",
        dayfirst=True,
    )
    source["_WEAVING_COMMIT_DATE"] = pd.to_datetime(
        source["PP meeting commit date"],
        errors="coerce",
        dayfirst=True,
    )
    today = pd.Timestamp.today().normalize()
    weaving_completed = (
        (source["_ORDER_QTY"] > 0)
        & (source["_WVG_COMPLETED"] >= source["_ORDER_QTY"])
    ) | (
        source.get("Weaving status", pd.Series("", index=source.index))
        .fillna("")
        .astype(str)
        .str.contains("completed", case=False, na=False)
    )
    source["_STATUS"] = "Other / review"
    source.loc[washing_completed, "_STATUS"] = "Completed"
    awaiting_process = weaving_completed & ~washing_completed
    source.loc[awaiting_process, "_STATUS"] = (
        "Weaving complete — awaiting process"
    )
    yet_to_receive = ~weaving_completed & (source["_WVG_BALANCE"] > 0)
    source.loc[
        yet_to_receive & source["_DELIVERY_DATE"].notna()
        & (source["_DELIVERY_DATE"] < today),
        "_STATUS",
    ] = "Yet to receive — delayed"
    source.loc[
        yet_to_receive & source["_DELIVERY_DATE"].notna()
        & (source["_DELIVERY_DATE"] >= today),
        "_STATUS",
    ] = "Yet to receive — on track"
    source.loc[
        yet_to_receive & source["_DELIVERY_DATE"].isna(),
        "_STATUS",
    ] = "Yet to receive — no delivery date"
    source["_STATUS_QTY"] = source["_WVG_BALANCE"]
    source.loc[awaiting_process, "_STATUS_QTY"] = source.loc[
        awaiting_process,
        "_WVG_COMPLETED",
    ]
    source.loc[washing_completed, "_STATUS_QTY"] = source.loc[
        washing_completed,
        "_PROCESS_COMPLETED",
    ].clip(upper=source.loc[washing_completed, "_PROCESS_ISSUED"])
    if selected_status and "ALL" not in selected_status:
        source = source[source["_STATUS"].isin(selected_status)].copy()
    if source.empty:
        st.info("No YD-Weaving rows match the selected filters.")
        return

    warping_status = (
        source["Warping status"].fillna("").astype(str).str.strip().str.casefold()
        if "Warping status" in source.columns
        else pd.Series("", index=source.index)
    )
    warping_completed = warping_status.eq("completed")
    source["_WARPING_BALANCE_QTY"] = source["_ORDER_QTY"].where(
        ~warping_completed,
        0,
    )
    source["_WARPING_COMPLETED_QTY"] = source["_ORDER_QTY"].where(
        warping_completed,
        0,
    )

    category_text = (
        source[
            [
                column
                for column in ["Product", "Design name", "Count / Construction"]
                if column in source.columns
            ]
        ]
        .fillna("")
        .astype(str)
        .agg(" ".join, axis=1)
        .str.casefold()
    )
    is_mat = category_text.str.contains(
        r"\bmat\b|placemat|place\s+mat|pmat|ribmat",
        regex=True,
        na=False,
    )
    is_jacquard = category_text.str.contains(
        r"jacq(?:uard)?",
        regex=True,
        na=False,
    )
    is_terry = category_text.str.contains("terry", regex=False, na=False)
    is_dobby = category_text.str.contains(r"\bdobby\b", regex=True, na=False)
    source["_PRODUCT_CATEGORY"] = "Others"
    source.loc[is_terry, "_PRODUCT_CATEGORY"] = "Terry"
    source.loc[is_dobby, "_PRODUCT_CATEGORY"] = "Dobby"
    source.loc[is_jacquard, "_PRODUCT_CATEGORY"] = "Jacquard"
    source.loc[is_mat, "_PRODUCT_CATEGORY"] = "Mat"

    sku_key_column = first_existing_column(
        source,
        ["_MATCH_KEY", "Card No", "Design no", "Design No", "Design name"],
    )
    source["_SKU_KEY"] = (
        source[sku_key_column].fillna("").astype(str).str.strip()
        if sku_key_column is not None
        else pd.Series("", index=source.index, dtype="string")
    )
    valid_sku = source["_SKU_KEY"].ne("")
    sku_keys = source.loc[valid_sku, "_SKU_KEY"]
    normalized_uom = (
        source["UOM"].fillna("").astype(str).str.strip().str.casefold()
    )
    total_balance_mtrs = source.loc[
        normalized_uom.eq("mtrs"),
        "_WVG_BALANCE",
    ].sum()
    total_balance_pcs = source.loc[
        normalized_uom.eq("pcs"),
        "_WVG_BALANCE",
    ].sum()
    warping_pending = warping_status.isin(["pending", "under warping"])
    yarn_completion_column = first_existing_column(
        source,
        ["Dyed yarn receipt date"],
    )
    yarn_complete = (
        pd.to_datetime(
            source[yarn_completion_column],
            errors="coerce",
            dayfirst=True,
        ).notna()
        if yarn_completion_column is not None
        else pd.Series(False, index=source.index)
    )
    yarn_complete_warp_pending = warping_pending & yarn_complete
    warping_delayed = (
        warping_pending
        & source["_WEAVING_COMMIT_DATE"].notna()
        & source["_WEAVING_COMMIT_DATE"].dt.normalize().lt(today)
    )

    def count_skus(mask):
        return int(
            source.loc[
                mask & source["_SKU_KEY"].ne(""),
                "_SKU_KEY",
            ].nunique()
        )

    def category_balance(category, uom):
        category_mask = source["_PRODUCT_CATEGORY"].eq(category)
        return source.loc[
            category_mask & normalized_uom.eq(uom),
            "_WVG_BALANCE",
        ].sum()

    if selected_view == "kpi":
        assigned_task_count = _dashboard_pending_task_count("YD WEAVING")
        _render_dashboard_kpis(
            [
                (
                    "Orders",
                    f"{source['Order No'].nunique():,}"
                    if "Order No" in source.columns
                    else "—",
                ),
                (
                    "Total SKUs",
                    f"{sku_keys.nunique():,}",
                ),
                (
                    "Jacquard SKUs",
                    f"{count_skus(source['_PRODUCT_CATEGORY'].eq('Jacquard')):,}",
                ),
                (
                    "Jacquard balance (mtrs)",
                    f"{category_balance('Jacquard', 'mtrs'):,.0f}",
                ),
                (
                    "Terry SKUs",
                    f"{count_skus(source['_PRODUCT_CATEGORY'].eq('Terry')):,}",
                ),
                (
                    "Terry balance (pcs)",
                    f"{category_balance('Terry', 'pcs'):,.0f}",
                ),
                (
                    "Dobby SKUs",
                    f"{count_skus(source['_PRODUCT_CATEGORY'].eq('Dobby')):,}",
                ),
                (
                    "Dobby balance (mtrs)",
                    f"{category_balance('Dobby', 'mtrs'):,.0f}",
                ),
                (
                    "Delayed SKUs",
                    f"{count_skus(source['_STATUS'].eq('Yet to receive — delayed')):,}",
                ),
                (
                    "Yarn complete / warp pending",
                    f"{count_skus(yarn_complete_warp_pending):,}",
                ),
                ("Pending warping past commit", f"{count_skus(warping_delayed):,}"),
                ("Total balance (mtrs)", f"{total_balance_mtrs:,.0f}"),
                (
                    "Balance to receive (weaving pcs)",
                    f"{total_balance_pcs:,.0f}",
                ),
                ("Average lead time", "Not tracked"),
                ("Assigned tasks", f"{assigned_task_count:,}"),
                ("Awaiting approvals", "Not tracked"),
                ("QA rejected items", "Not tracked"),
                ("Shortage / redo SKUs", "Not tracked"),
            ],
            "yd-weaving",
        )
        _render_dashboard_decision_summary(
            "yd_wvg_action_summary",
            [
                (
                    "What is happening",
                    f"{count_skus(source['_STATUS'].eq('Yet to receive — delayed')):,} "
                    "SKUs are delayed; "
                    f"{count_skus(yarn_complete_warp_pending):,} yarn-complete "
                    "SKUs are waiting for warping, with "
                    f"{total_balance_pcs:,.0f} pcs outstanding to receive "
                    "from weaving.",
                ),
                (
                    "Why it may be happening",
                    "The source includes construction, yarn-receipt, and "
                    "warping-status data, but no structured shortage, QA, "
                    "or redo reasons.",
                ),
                (
                    "Ageing",
                    f"{count_skus(warping_delayed):,} pending/under-warping "
                    "SKUs have a PP meeting commitment date before today; "
                    "a warping-specific due date and average lead time are "
                    "not tracked.",
                ),
                (
                    "Best performance",
                    f"{count_skus(source['_STATUS'].eq('Completed')):,} "
                    "SKUs are completed in the current selection.",
                ),
                (
                    "Recommended action",
                    "Prioritize overdue warping SKUs with yarn already "
                    "received; verify yarn-count availability and refresh "
                    "commitments for delayed designs.",
                ),
            ],
        )
        st.caption(
            "Approval, QA rejection, shortage, redo, and average lead-time "
            "figures are not structured in the YD-Weaving source. The "
            "pending-warping overdue count uses the PP meeting commitment "
            "date because no warping-specific due date is available."
        )
        st.stop()

    if selected_view == "details":
        detail = source[
            [column for column in source.columns if not column.startswith("_")]
        ].copy()
        detail["Dashboard Status"] = source["_STATUS"]
        detail["Dashboard Status Qty"] = source["_STATUS_QTY"]
        st.subheader("YD Weaving Order / Design Details")
        st.dataframe(
            detail,
            width="stretch",
            hide_index=True,
            height=520,
        )
        st.stop()

    chart_data = (
        source.groupby(
            ["Controller", "UOM", "_STATUS"],
            dropna=False,
        )
        .agg(
            **{
                "Status Qty": ("_STATUS_QTY", "sum"),
                "Orders": ("Order No", "nunique"),
            }
        )
        .reset_index()
        .rename(columns={"Controller": "Owner", "_STATUS": "Status"})
    )
    category_balance_rows = []
    for category in ["Jacquard", "Mat", "Terry", "Dobby", "Others"]:
        category_mask = source["_PRODUCT_CATEGORY"].eq(category)
        category_sku_count = source.loc[
            category_mask & source["_SKU_KEY"].ne(""),
            "_SKU_KEY",
        ].nunique()
        category_balance_rows.append(
            {
                "Category": category,
                "SKUs": category_sku_count,
                "Balance Mtrs": source.loc[
                    category_mask & normalized_uom.eq("mtrs"),
                    "_WVG_BALANCE",
                ].sum(),
                "Balance Pcs": source.loc[
                    category_mask & normalized_uom.eq("pcs"),
                    "_WVG_BALANCE",
                ].sum(),
            }
        )
    if selected_view == "insights":
        st.subheader("SKU and Weaving Balance Summary")
        st.dataframe(
            pd.DataFrame(category_balance_rows),
            width="stretch",
            hide_index=True,
            height=230,
        )

    chart_data["Owner"] = chart_data["Owner"].fillna("Not assigned")
    chart_data["_UOM_KEY"] = (
        chart_data["UOM"].fillna("").astype(str).str.strip().str.casefold()
    )
    chart_data["_OWNER_KEY"] = (
        chart_data["Owner"].fillna("").astype(str).str.strip().str.casefold()
    )
    chart_data = chart_data[
        ~(
            chart_data["_UOM_KEY"].eq("pcs")
            & chart_data["_OWNER_KEY"].eq("a4-wvg")
        )
    ].copy()
    if selected_view == "insights":
        st.subheader("Weaving / Fabric Washing Status by Controller")
        if not chart_data.empty:
            uom_keys = sorted(chart_data["_UOM_KEY"].dropna().unique())
            controller_uom = st.selectbox(
                "UOM for controller chart",
                uom_keys,
                key="yd_wvg_controller_chart_uom",
            )
            unit_chart = chart_data[
                chart_data["_UOM_KEY"].eq(controller_uom)
            ].copy()
            _render_source_status_chart(
                unit_chart,
                f"yd_wvg_dashboard_chart_{controller_uom}",
            )

    summary = (
        source.groupby(["Controller", "UOM", "_STATUS"], dropna=False)
        .agg(
            Orders=("Order No", "nunique"),
            **{
                "Status Qty": ("_STATUS_QTY", "sum"),
                "Woven Completed Qty": ("_WVG_COMPLETED", "sum"),
                "Balance to Weave": ("_WVG_BALANCE", "sum"),
                "Process WIP": ("_PROCESS_WIP", "sum"),
            }
        )
        .reset_index()
        .rename(columns={"Controller": "Controller / Owner", "_STATUS": "Status"})
    )
    def render_period_report(
        report_source,
        date_column,
        title,
        report_key,
        series,
        show_table=False,
    ):
        st.subheader(title)
        dated_source = report_source[report_source[date_column].notna()].copy()
        if dated_source.empty:
            st.info("No dated rows are available for this selection.")
            return

        period_view = st.radio(
            "Time view",
            ["Month-wise", "Week-wise"],
            horizontal=True,
            key=f"{report_key}_view",
        )
        if period_view == "Week-wise":
            dated_source["_MONTH"] = dated_source[date_column].dt.to_period("M")
            months = sorted(dated_source["_MONTH"].unique())
            month_labels = {
                month: month.strftime("%b %Y")
                for month in months
            }
            selected_month_label = st.selectbox(
                "Select month to drill down",
                [month_labels[month] for month in months],
                index=len(months) - 1,
                key=f"{report_key}_month",
            )
            selected_month = next(
                month
                for month, label in month_labels.items()
                if label == selected_month_label
            )
            dated_source = dated_source[
                dated_source["_MONTH"] == selected_month
            ].copy()
            dated_source["_PERIOD_START"] = (
                dated_source[date_column]
                .dt.to_period("W-SUN")
                .dt.start_time
            )
            dated_source["Period"] = (
                dated_source["_PERIOD_START"].dt.strftime("%d %b")
                + " - "
                + (
                    dated_source["_PERIOD_START"]
                    + pd.Timedelta(days=6)
                ).dt.strftime("%d %b")
            )
        else:
            dated_source["_PERIOD_START"] = (
                dated_source[date_column].dt.to_period("M").dt.start_time
            )
            dated_source["Period"] = (
                dated_source["_PERIOD_START"].dt.strftime("%b %Y")
            )

        aggregation = {
            label: (column, "sum")
            for column, label, _ in series
        }
        period_data = (
            dated_source.groupby(
                ["_PERIOD_START", "Period"],
                dropna=False,
            )
            .agg(
                **aggregation,
                Orders=("Order No", "nunique"),
            )
            .reset_index()
            .sort_values("_PERIOD_START")
        )
        value_labels = [label for _, label, _ in series]
        chart_data = period_data.melt(
            id_vars=["_PERIOD_START", "Period", "Orders"],
            value_vars=value_labels,
            var_name="Quantity Type",
            value_name="Quantity",
        )
        chart_data = chart_data[chart_data["Quantity"] > 0]
        colors = {
            label: color
            for _, label, color in series
        }
        if chart_data.empty:
            st.info("No positive quantity is available for these periods.")
        else:
            st.vega_lite_chart(
                chart_data,
                {
                    "mark": {"type": "bar"},
                    "encoding": {
                        "x": {
                            "field": "Period",
                            "type": "ordinal",
                            "sort": period_data["Period"].tolist(),
                            "axis": {"labelAngle": -35, "title": None},
                        },
                        "y": {
                            "field": "Quantity",
                            "type": "quantitative",
                            "title": "Quantity",
                        },
                        "color": {
                            "field": "Quantity Type",
                            "type": "nominal",
                            "scale": {
                                "domain": value_labels,
                                "range": [colors[label] for label in value_labels],
                            },
                            "legend": {"title": None},
                        },
                        "tooltip": [
                            {"field": "Period", "type": "nominal"},
                            {"field": "Quantity Type", "type": "nominal"},
                            {
                                "field": "Quantity",
                                "type": "quantitative",
                                "format": ",.2f",
                            },
                            {"field": "Orders", "type": "quantitative"},
                        ],
                    },
                    "width": "container",
                    "height": 230,
                },
                key=f"{report_key}_chart",
            )
        if show_table:
            table_columns = ["Period", *value_labels, "Orders"]
            st.dataframe(
                period_data[table_columns],
                width="stretch",
                hide_index=True,
                height=190,
            )

    st.caption(
        "Balance is Order Qty less Wvg received qty, with negative balances "
        "shown as zero. Quantities are kept separate by UOM."
    )
    source["_REPORT_UOM"] = (
        source["UOM"]
        .fillna("")
        .astype(str)
        .str.strip()
        .replace("", "UOM not specified")
    )
    source["_REPORT_UOM_KEY"] = source["_REPORT_UOM"].str.casefold()
    report_uoms = (
        source.groupby("_REPORT_UOM_KEY", dropna=False)["_REPORT_UOM"]
        .first()
        .sort_values(key=lambda values: values.str.casefold())
    )
    st.subheader("Detailed Weaving Reports")
    report_columns = st.columns(2)
    report_type = report_columns[0].selectbox(
        "Report",
        [
            "Weaving commitment balance",
            "Ex-factory balance",
            "Warping balance / completed",
            "Controller summary",
        ],
        key="yd_wvg_detail_report_type",
    )
    if report_type in [
        "Weaving commitment balance",
        "Ex-factory balance",
        "Warping balance / completed",
    ]:
        report_uom_key = report_columns[1].selectbox(
            "Unit",
            list(report_uoms.index),
            format_func=lambda key: report_uoms.loc[key],
            key="yd_wvg_detail_report_uom",
        )
        report_source = source[
            source["_REPORT_UOM_KEY"].eq(report_uom_key)
        ].copy()
        if report_type == "Weaving commitment balance":
            render_period_report(
                report_source,
                "_WEAVING_COMMIT_DATE",
                "Weaving Balance by Commitment Date",
                f"yd_wvg_commitment_{report_uom_key}",
                [("_WVG_BALANCE", "Balance to Weave", "#C47E91")],
            )
        elif report_type == "Ex-factory balance":
            render_period_report(
                report_source,
                "_DELIVERY_DATE",
                "Weaving Balance by Ex-Factory Date",
                f"yd_wvg_exfactory_{report_uom_key}",
                [("_WVG_BALANCE", "Balance to Weave", "#C47E91")],
            )
        else:
            st.caption(
                "Warping balance uses Order Qty for non-completed warping "
                "statuses; completed quantities use Order Qty."
            )
            render_period_report(
                report_source,
                "_WEAVING_COMMIT_DATE",
                "Warping Balance and Completed",
                f"yd_wvg_warping_{report_uom_key}",
                [
                    ("_WARPING_BALANCE_QTY", "Warping Balance", "#C47E91"),
                    ("_WARPING_COMPLETED_QTY", "Completed", "#6F9867"),
                ],
                show_table=True,
            )
    elif report_type == "Controller summary":
        st.dataframe(
            summary,
            width="stretch",
            hide_index=True,
            height=360,
        )


def render_yd_wvg_warping_report_page():
    st.subheader("YD Completed / Warping Pending with Ageing")
    try:
        jcr_source = load_jcr_planning_file()
    except (FileNotFoundError, ValueError) as error:
        st.error(str(error))
        return

    try:
        report = build_yd_wvg_warping_report(
            yd_df,
            jcr_source,
            yd_wvg_df,
        )
    except ValueError as error:
        st.error(str(error))
        return
    if report.empty:
        st.info(
            "No completed YD card rows match a pending/under-warping weaving "
            "design in the JCR planning file."
        )
        return

    controller_options = sorted(
        report["Controller"].dropna().astype(str).unique(),
        key=str.casefold,
    )
    selected_controllers = st.multiselect(
        "Controller",
        ["ALL", *controller_options],
        default=["ALL"],
        key="yd_wvg_warping_controllers",
    )
    if selected_controllers and "ALL" not in selected_controllers:
        report = report[
            report["Controller"].astype(str).isin(selected_controllers)
        ].copy()
    if report.empty:
        st.info("No YD completed / warping pending rows match this controller.")
        return

    report["S.No"] = range(1, len(report) + 1)
    unique_weaving_skus = report.drop_duplicates("_WVG_ROW_ID")
    report_summary = (
        unique_weaving_skus.groupby(
            ["Controller", "Weaving UOM"],
            dropna=False,
        )
        .agg(
            **{
                "Weaving SKUs": ("_WVG_ROW_ID", "nunique"),
                "Orders": ("Order No", "nunique"),
                "Weaving Quantity": ("_WVG_QTY", "sum"),
            }
        )
        .reset_index()
    )
    st.markdown("**YD warehouse WIP by controller**")
    st.dataframe(
        report_summary,
        width="stretch",
        hide_index=True,
    )
    st.caption(
        "YD Kgs, received Kgs, and balance Kgs come from the YD sheet. "
        "YD completion date is its Dyed Yarn received date, and ageing is "
        "calculated as today minus that date. Weaving quantity is shown in "
        "the source UOM (Pcs/Mtrs); multiple YD card rows for one SKU appear "
        "as separate details."
    )

    default_columns = [
        "S.No",
        "Controller",
        "Order No",
        "Design Name",
        "Design No",
        "Colour",
        "Count",
        "Card No",
        "YD Qty (Kgs)",
        "YD Received (Kgs)",
        "YD Balance (Kgs)",
        "YD Completed Date",
        "Ageing Days",
        "Weaving Qty",
        "Weaving UOM",
        "Weaving Commitment Date",
    ]
    selected_columns = st.multiselect(
        "Columns to display",
        [
            column
            for column in report.columns
            if not column.startswith("_")
        ],
        default=[
            column for column in default_columns if column in report.columns
        ],
        key="yd_wvg_warping_report_columns",
    )
    if not selected_columns:
        st.info("Select at least one column to display the detailed report.")
        return

    st.dataframe(
        report[selected_columns],
        width="stretch",
        hide_index=True,
        height=520,
    )


def build_yd_wvg_warping_report(
    yd_source,
    jcr_source,
    weaving_source,
    today=None,
):
    required_columns = {
        "YD": [
            "Order no",
            "Colour",
            "Card No",
            "Count",
            "Order qty",
            "UOM",
            "Dyed Yarn received date",
            "Rec Kgs/Bun",
            "Bal to rec Bun/Kgs",
        ],
        "JCR": [
            "Order No",
            "Design name",
            "Card No",
        ],
        "YD-Weaving": [
            "Order No",
            "Design no",
            "Design name",
            "Count / Construction",
            "Order Qty",
            "UOM",
            "Controller",
            "PP meeting commit date",
            "Warping status",
        ],
    }
    sources = {
        "YD": yd_source,
        "JCR": jcr_source,
        "YD-Weaving": weaving_source,
    }
    missing_by_source = {
        source_name: [
            column
            for column in columns
            if column not in sources[source_name].columns
        ]
        for source_name, columns in required_columns.items()
    }
    missing_by_source = {
        source_name: columns
        for source_name, columns in missing_by_source.items()
        if columns
    }
    if missing_by_source:
        details = "; ".join(
            f"{source_name}: {', '.join(columns)}"
            for source_name, columns in missing_by_source.items()
        )
        raise ValueError(
            "Cannot build the YD warping report because source columns are "
            f"missing ({details})."
        )

    jcr = jcr_source[
        ["Order No", "Design name", "Card No"]
    ].copy()
    jcr["_JCR_ROW_ID"] = range(len(jcr))
    jcr["_ORDER_KEY"] = jcr["Order No"].map(normalize_order_number)
    jcr["_DESIGN_KEY"] = jcr["Design name"].map(normalize_text)
    jcr["_CARD_KEY"] = jcr["Card No"].map(normalize_text)

    weaving = weaving_source[
        [
            "Order No",
            "Design no",
            "Design name",
            "Count / Construction",
            "Order Qty",
            "UOM",
            "Controller",
            "PP meeting commit date",
            "Warping status",
        ]
    ].copy()
    weaving["_WVG_ROW_ID"] = range(len(weaving))
    weaving["_ORDER_KEY"] = weaving["Order No"].map(normalize_order_number)
    warping_status = (
        weaving["Warping status"]
        .fillna("")
        .astype(str)
        .str.strip()
        .str.casefold()
    )
    weaving = weaving[
        warping_status.isin(["pending", "under warping"])
    ].copy()
    weaving["_DESIGN_NO_KEY"] = weaving["Design no"].map(normalize_text)
    weaving["_DESIGN_NAME_KEY"] = weaving["Design name"].map(normalize_text)
    weaving["_WVG_QTY"] = pd.to_numeric(
        weaving["Order Qty"],
        errors="coerce",
    ).fillna(0)

    design_links = pd.concat(
        [
            weaving[
                ["_WVG_ROW_ID", "_ORDER_KEY", "_DESIGN_NO_KEY"]
            ].rename(columns={"_DESIGN_NO_KEY": "_DESIGN_KEY"}),
            weaving[
                ["_WVG_ROW_ID", "_ORDER_KEY", "_DESIGN_NAME_KEY"]
            ].rename(columns={"_DESIGN_NAME_KEY": "_DESIGN_KEY"}),
        ],
        ignore_index=True,
    )
    design_links = design_links[
        design_links["_DESIGN_KEY"].ne("")
        & design_links["_ORDER_KEY"].ne("")
    ].drop_duplicates()
    jcr_weaving_links = jcr[
        ["_JCR_ROW_ID", "_ORDER_KEY", "_DESIGN_KEY", "_CARD_KEY"]
    ].merge(
        design_links,
        on=["_ORDER_KEY", "_DESIGN_KEY"],
        how="inner",
    )
    jcr_weaving_links = jcr_weaving_links[
        jcr_weaving_links["_CARD_KEY"].ne("")
    ]

    yd = yd_source[
        [
            "Order no",
            "Colour",
            "Card No",
            "Count",
            "Order qty",
            "UOM",
            "Dyed Yarn received date",
            "Rec Kgs/Bun",
            "Bal to rec Bun/Kgs",
        ]
    ].copy()
    yd["_YD_ROW_ID"] = range(len(yd))
    yd["_ORDER_KEY"] = yd["Order no"].map(normalize_order_number)
    yd["_CARD_KEY"] = yd["Card No"].map(normalize_text)
    yd["_YD_QTY"] = pd.to_numeric(yd["Order qty"], errors="coerce")
    yd["_YD_RECEIVED_QTY"] = pd.to_numeric(
        yd["Rec Kgs/Bun"],
        errors="coerce",
    )
    yd["_YD_BALANCE"] = pd.to_numeric(
        yd["Bal to rec Bun/Kgs"],
        errors="coerce",
    )
    calculated_balance = yd["_YD_QTY"] - yd["_YD_RECEIVED_QTY"]
    yd["_YD_BALANCE"] = yd["_YD_BALANCE"].where(
        yd["_YD_BALANCE"].notna(),
        calculated_balance,
    )
    yd["_YD_COMPLETED_DATE"] = pd.to_datetime(
        yd["Dyed Yarn received date"],
        errors="coerce",
        dayfirst=True,
    ).dt.normalize()
    report_date = (
        pd.Timestamp.today().normalize()
        if today is None
        else pd.Timestamp(today).normalize()
    )
    yd["_AGEING_DAYS"] = (
        report_date - yd["_YD_COMPLETED_DATE"]
    ).dt.days.astype("Int64")
    yd_uom = yd["UOM"].fillna("").astype(str).str.strip().str.casefold()
    completed_yd = yd[
        yd["_YD_COMPLETED_DATE"].notna()
        & yd["_YD_BALANCE"].le(0)
        & yd_uom.isin(["kg", "kgs"])
        & yd["_ORDER_KEY"].ne("")
        & yd["_CARD_KEY"].ne("")
    ].copy()
    if completed_yd.empty or jcr_weaving_links.empty:
        return pd.DataFrame()

    completed_card_links = jcr_weaving_links.merge(
        completed_yd[
            ["_YD_ROW_ID", "_ORDER_KEY", "_CARD_KEY"]
        ],
        on=["_ORDER_KEY", "_CARD_KEY"],
        how="inner",
    ).drop_duplicates(["_WVG_ROW_ID", "_YD_ROW_ID"])
    if completed_card_links.empty:
        return pd.DataFrame()

    weaving_display = weaving.rename(
        columns={
            "Design no": "Design No",
            "Design name": "Design Name",
            "Count / Construction": "Weaving Count / Construction",
            "Order Qty": "Weaving Qty",
            "UOM": "Weaving UOM",
            "PP meeting commit date": "Weaving Commitment Date",
            "Warping status": "Warping Status",
        }
    ).drop(
        columns=[
            "_ORDER_KEY",
            "_DESIGN_NO_KEY",
            "_DESIGN_NAME_KEY",
        ],
        errors="ignore",
    )
    yd_display = completed_yd.rename(
        columns={
            "Colour": "Colour",
            "Card No": "Card No",
            "Count": "Count",
            "Order qty": "YD Qty (Kgs)",
            "UOM": "YD UOM",
            "Dyed Yarn received date": "YD Completed Date",
            "Rec Kgs/Bun": "YD Received (Kgs)",
            "_YD_BALANCE": "YD Balance (Kgs)",
            "_AGEING_DAYS": "Ageing Days",
        }
    ).drop(
        columns=[
            "_ORDER_KEY",
            "_CARD_KEY",
            "_YD_QTY",
            "_YD_RECEIVED_QTY",
            "_YD_COMPLETED_DATE",
            "Order no",
            "Bal to rec Bun/Kgs",
        ],
        errors="ignore",
    )
    report = (
        completed_card_links
        .merge(weaving_display, on="_WVG_ROW_ID", how="left")
        .merge(yd_display, on="_YD_ROW_ID", how="left")
    )
    report["Controller"] = (
        report["Controller"]
        .fillna("Not assigned")
        .astype(str)
        .str.strip()
        .replace("", "Not assigned")
    )
    report["_WVG_QTY"] = pd.to_numeric(
        report["Weaving Qty"],
        errors="coerce",
    ).fillna(0)
    report.insert(0, "S.No", range(1, len(report) + 1))
    return report


def render_source_dashboard(results=None):
    
    st.header("📊 Source Dashboard")

    source_name = st.selectbox(
        "Select Source",
        list(SOURCE_CONFIG.keys()),
        key="process_dashboard_source",
    )

    source_result_keys = {
        "MASTER": "master",
        "YARN": "yarn",
        "YD": "yd",
        "YD WEAVING": "yd_wvg",
        "GREIGE CURRENT": "greige_current",
        "GREIGE COMPLETED": "greige_completed",
        "FDFP": "fdfp",
        "CUT TO PACK": "master",
    }

    if results is None:
        df = SOURCE_CONFIG[source_name]["df"]()
    else:
        result_key = source_result_keys[source_name]
        df = results[result_key]

    if df is None or df.empty:
        st.warning("No data available")
        return

    kpis = build_source_kpis(df)

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Rows",
        kpis.get("Rows",0)
    )

    col2.metric(
        "Buyers",
        kpis.get("Buyers",0)
    )

    col3.metric(
        "Orders",
        kpis.get("Orders",0)
    )

    col4.metric(
        "Designs",
        kpis.get("Designs",0)
    )

    render_source_charts(df)
    render_source_table(df)

    "Menu",
    [
        "Dashboard",
        "Source Dashboard",
        "Order Journey",
        "T&A",
        "Chatbot"
    ]

# =========================================================
# OPTIONAL AGENT
# =========================================================

agent = Agent(
    model=OpenRouter(
        id="nvidia/nemotron-3.5-lightning:free",
        api_key=OPENROUTER_API_KEY,
    )
)
# =========================================================
# CHATBOT HELPER
# =========================================================

PPC_EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
PPC_RAG_TOP_K = 18


def _chat_parse_date(value, dayfirst=False):
    if value is None or pd.isna(value):
        return pd.NaT

    value_year = getattr(value, "year", None)
    if value_year is not None and not 2000 <= value_year < 2100:
        return pd.NaT

    try:
        parsed = pd.to_datetime(value, errors="coerce", dayfirst=dayfirst)
    except (OverflowError, TypeError, ValueError):
        return pd.NaT

    if pd.isna(parsed) or not 2000 <= parsed.year < 2100:
        return pd.NaT
    return parsed


def _chat_parse_dates(values, dayfirst=False):
    parsed = values.map(
        lambda value: _chat_parse_date(value, dayfirst=dayfirst)
    )
    return pd.to_datetime(parsed, errors="coerce")


def build_order_list_summary(filtered_master):
    if filtered_master.empty:
        return pd.DataFrame()

    order_column = first_existing_column(filtered_master, ["ORDER NO"])
    buyer_column = first_existing_column(filtered_master, ["BUYER NO", "BUYER"])
    qty_column = first_existing_column(filtered_master, ["PO QTY"])
    ex_factory_column = first_existing_column(filtered_master, ["EX FACTORY"])
    process_column = first_existing_column(filtered_master, ["PROCESS"])

    working = filtered_master.copy()
    working["_DISPLAY_ORDER"] = (
        working[order_column].astype(str)
        if order_column is not None
        else working["_ORDER_KEY"]
    )
    working["_DISPLAY_BUYER"] = (
        working[buyer_column].astype(str)
        if buyer_column is not None
        else "Not Available"
    )
    working["_QTY"] = (
        pd.to_numeric(working[qty_column], errors="coerce").fillna(0)
        if qty_column is not None
        else 0
    )
    working["_EX_FACTORY"] = (
        _chat_parse_dates(working[ex_factory_column])
        if ex_factory_column is not None
        else pd.NaT
    )
    working["_PROCESS"] = (
        working[process_column].fillna("").astype(str)
        if process_column is not None
        else ""
    )

    rows = []
    for order_key, group in working.groupby("_ORDER_KEY", dropna=False):
        rows.append({
            "Buyer": group["_DISPLAY_BUYER"].iloc[0],
            "Order Number": group["_DISPLAY_ORDER"].iloc[0],
            "Master SKUs": group["_MATCH_KEY"].replace("", pd.NA).dropna().nunique(),
            "Order Qty": group["_QTY"].sum(),
            "Ex-Factory": group["_EX_FACTORY"].max(),
            "Process": " | ".join(
                sorted({value for value in group["_PROCESS"] if value.strip()})
            ),
        })

    return pd.DataFrame(rows).sort_values(
        ["Ex-Factory", "Order Number"],
        na_position="last",
    )


@st.cache_data(show_spinner=False)
def _build_full_master_order_summary(master_frame):
    return build_order_list_summary(master_frame)


def _requested_buyer_value(question):
    buyer_match = re.search(
        r"\b(?:buyer|customer)(?:\s+(?:no|number|id))?\s*[:#]?\s*"
        r"([a-z0-9][a-z0-9._/-]*)",
        question,
        flags=re.IGNORECASE,
    )
    if buyer_match is None:
        buyer_match = re.search(
            r"\border(?:s)?\s+(?:for|in)\s+"
            r"([a-z0-9][a-z0-9._/-]*)",
            question,
            flags=re.IGNORECASE,
        )
    return buyer_match.group(1) if buyer_match else None


def _requested_order_number(question):
    stop_words = {"order", "orders", "status", "progress", "details", "detail"}
    for token in re.findall(r"[A-Za-z0-9][A-Za-z0-9._/-]*", question):
        cleaned = token.rstrip(".-_/")
        if cleaned.casefold() in stop_words:
            continue
        if re.search(r"\d", cleaned) and len(cleaned) >= 3:
            return cleaned
    return None


ORDER_SOURCE_LABELS = [
    ("MASTER", "Master (PP meeting file)"),
    ("YARN", "Yarn"),
    ("YD", "Yarn Dyeing"),
    ("YD WEAVING", "YD Weaving"),
    ("GREIGE CURRENT", "Greige - current orders"),
    ("GREIGE COMPLETED", "Greige - completed"),
    ("FDFP", "FDFP"),
]


def _order_display_frame(frame):
    visible = [c for c in frame.columns if not str(c).startswith("_")]
    shown = make_unique_display_columns(frame[visible])
    shown = shown.apply(lambda col: col.map(_rag_cell_text))
    shown = shown.loc[:, shown.ne("").any(axis=0)]
    return shown.reset_index(drop=True)


def _build_order_status_report(order_token, dataframes):
    requested_order = normalize_order_number(order_token)
    matches = {}
    for source_key, label in ORDER_SOURCE_LABELS:
        frame = dataframes.get(source_key)
        if frame is None or frame.empty or "_ORDER_KEY" not in frame.columns:
            matches[source_key] = pd.DataFrame()
            continue
        matches[source_key] = frame.loc[
            frame["_ORDER_KEY"].eq(requested_order)
        ].copy()

    if all(frame.empty for frame in matches.values()):
        return (
            f"I couldn't find order **{order_token}** in any PPC file "
            "(Master, Yarn, YD, YD Weaving, Greige, FDFP). "
            "Please check the order number and try again."
        )

    master_rows = matches["MASTER"]
    lines = [f"### Order {order_token} - status overview"]
    if master_rows.empty:
        lines.append(
            "This order is **not in the Master file**, but records exist in "
            "other sources (see below)."
        )
    else:
        def text_values(candidates):
            column = first_existing_column(master_rows, candidates)
            if column is None:
                return []
            values = master_rows[column].map(_rag_cell_text)
            return list(dict.fromkeys(v for v in values if v))

        facts = []
        buyers = text_values(["BUYER NO", "BUYER"])
        merch = text_values(["MERCH NAME"])
        if buyers:
            facts.append(f"**Buyer:** {', '.join(buyers)}")
        if merch:
            facts.append(f"**Merchandiser:** {', '.join(merch)}")
        line_keys = master_rows[
            ["_DESIGN_KEY", "_COLOUR_KEY", "_SIZE_KEY"]
        ].drop_duplicates()
        facts.append(f"**Design lines:** {len(line_keys)}")
        po_column = first_existing_column(master_rows, ["PO QTY"])
        if po_column is not None:
            unique_lines = master_rows.drop_duplicates(
                ["_DESIGN_KEY", "_COLOUR_KEY", "_SIZE_KEY"]
            )
            po_total = pd.to_numeric(
                unique_lines[po_column], errors="coerce"
            ).sum()
            facts.append(f"**PO qty:** {po_total:,.0f}")
        for label, candidates in [
            ("Ex-factory", ["EX FACTORY", "EX FACTO"]),
            ("Shipment", ["SHIPMENT"]),
            ("Current status", ["CURRENT STATUS", "CURRENT STATU"]),
            ("Processes", ["PROCESS"]),
        ]:
            values = text_values(candidates)
            if values:
                facts.append(f"**{label}:** {', '.join(values[:6])}")
        lines.append(" | ".join(facts))

    lines.append("")
    lines.append("**Records found by source**")
    for source_key, label in ORDER_SOURCE_LABELS:
        count = len(matches[source_key])
        lines.append(
            f"- {label}: {count} row(s)" if count else f"- {label}: no records"
        )

    tables = [
        (label, _order_display_frame(matches[source_key]))
        for source_key, label in ORDER_SOURCE_LABELS
        if not matches[source_key].empty
    ]

    insights = []
    if not master_rows.empty:
        today = pd.Timestamp.today().normalize()
        ex_column = first_existing_column(master_rows, ["EX FACTORY", "EX FACTO"])
        status_column = first_existing_column(
            master_rows, ["CURRENT STATUS", "CURRENT STATU"]
        )
        statuses = (
            master_rows[status_column].map(_rag_cell_text).str.upper()
            if status_column is not None
            else pd.Series(dtype=str)
        )
        if ex_column is not None:
            ex_dates = _chat_parse_dates(
                master_rows[ex_column], dayfirst=True
            ).dropna()
            if not ex_dates.empty:
                days = (ex_dates.min() - today).days
                when = (
                    f"{abs(days)} day(s) overdue" if days < 0
                    else f"in {days} day(s)"
                )
                insights.append(
                    f"Ex-factory date {ex_dates.min():%d-%b-%Y} is {when}."
                )
        if not statuses.empty:
            insights.append(
                "Master status: " + ", ".join(dict.fromkeys(s for s in statuses if s)) + "."
            )
        unique_lines = master_rows.drop_duplicates(
            ["_DESIGN_KEY", "_COLOUR_KEY", "_SIZE_KEY"]
        )
        for label, candidates in [
            ("Weaving received", ["WVG RECD QTY"]),
            ("Weaving balance", ["WVG BAL TO REC QTY"]),
            ("Process received", ["Process RECD QTY"]),
            ("Process balance", ["PROCESS BAL"]),
            ("FDFP received", ["FDFP REC QTY"]),
            ("FDFP balance", ["FDFP BALANCE TO RECEIVE"]),
            ("Fabric received (WH)", ["WH QTY"]),
            ("Cutting", ["CUTTING QTY"]),
            ("Stitched", ["STITCHED QTY"]),
            ("Packed", ["PACKED QTY"]),
            ("Balance to ship", ["BALANCE TO SHIP QTY"]),
        ]:
            column = first_existing_column(unique_lines, candidates)
            if column is None:
                continue
            values = pd.to_numeric(unique_lines[column], errors="coerce")
            if values.notna().any():
                insights.append(f"{label}: {values.sum():,.0f}")
        process_text = " ".join(
            master_rows[first_existing_column(master_rows, ["PROCESS"])]
            .map(_rag_cell_text)
        ).upper() if first_existing_column(master_rows, ["PROCESS"]) else ""
        for process_key, source_key, label in [
            ("YD", "YD", "YD"),
            ("FDFP", "FDFP", "FDFP"),
        ]:
            if re.search(rf"\b{process_key}\b", process_text) and matches[source_key].empty:
                insights.append(
                    f"⚠️ Master lists {label} as a process, but no {label} "
                    "records exist for this order in the source file."
                )

    analysis = ""
    try:
        evidence = "\n\n".join(
            f"[{title}]\n{table.head(40).to_csv(index=False)[:6000]}"
            for title, table in tables
        )
        prompt = (
            "You are Atlas PPC AI. Using ONLY the exact records below for "
            f"order {order_token}, write a short analysis for a PPC manager: "
            "overall progress by stage, quantities received vs balance, "
            "dates that look late or at risk, and what needs attention. "
            "Do not invent values; say when data is missing. Use 4-8 short "
            "bullet points, no preamble.\n\n" + evidence
        )
        response = agent.run(prompt)
        content = getattr(response, "content", response)
        analysis = str(content).strip() if content else ""
    except Exception:
        analysis = ""

    analysis_parts = []
    if insights:
        analysis_parts.append("\n".join(f"- {line}" for line in insights))
    if analysis:
        analysis_parts.append(analysis)

    extra_tables, extra_charts, extra_notes = (
        _build_wip_ageing_tna(master_rows) if not master_rows.empty else ([], [], [])
    )
    if extra_notes:
        analysis_parts.insert(1 if insights else 0, "\n".join(f"- {n}" for n in extra_notes))

    return {
        "text": "\n".join(lines),
        "tables": tables + extra_tables,
        "charts": extra_charts,
        "analysis": "\n\n".join(analysis_parts),
    }


def _build_wip_ageing_tna(rows):
    """Process-wise WIP, ex-factory ageing and TNA status for master rows."""
    tables, charts, notes = [], [], []
    try:
        results = get_results_for_master_subset(rows)
    except Exception:
        return tables, charts, notes

    try:
        summary = build_process_summary(results, include_fdfp_greige=True)
        wip = summary[["Process", "UOM", "Process Qty", "Completed", "Balance"]].copy()
        wip = wip.rename(
            columns={"Process Qty": "Order Qty", "Balance": "WIP / Balance"}
        )
        chart = wip.copy()
        for column in ["Order Qty", "Completed", "WIP / Balance"]:
            chart[column] = pd.to_numeric(chart[column], errors="coerce")
        chart = chart.dropna(subset=["WIP / Balance"])
        chart = chart[chart["WIP / Balance"] > 0]
        for column in ["Order Qty", "Completed", "WIP / Balance"]:
            wip[column] = wip[column].map(format_qty)
        tables.append(("Process-wise WIP", wip.reset_index(drop=True)))
        if not chart.empty:
            charts.append(
                ("Process-wise WIP (balance qty)", chart.set_index("Process")[["WIP / Balance"]])
            )
            top = chart.sort_values("WIP / Balance", ascending=False).iloc[0]
            notes.append(
                f"Highest WIP is in **{top['Process']}**: "
                f"{top['WIP / Balance']:,.0f} {top['UOM']} pending."
            )
    except Exception:
        pass

    try:
        order_column = first_existing_column(rows, ["ORDER NO"])
        ex_column = first_existing_column(rows, ["EX FACTORY", "EX FACTO"])
        po_column = first_existing_column(rows, ["PO QTY"])
        packed_column = first_existing_column(rows, ["PACKED QTY"])
        today = pd.Timestamp.today().normalize()
        ageing = pd.DataFrame(
            {
                "Order No": rows[order_column].map(_rag_cell_text),
                "Ex-Factory": _chat_parse_dates(
                    rows[ex_column], dayfirst=True
                ),
                "Pending": (
                    pd.to_numeric(rows[po_column], errors="coerce").fillna(0)
                    - pd.to_numeric(rows[packed_column], errors="coerce").fillna(0)
                ).clip(lower=0),
            }
        )
        ageing = ageing[ageing["Ex-Factory"] >= pd.Timestamp("2000-01-01")]
        ageing["Days overdue"] = (today - ageing["Ex-Factory"]).dt.days
        buckets = pd.cut(
            ageing["Days overdue"],
            [-10**6, 0, 7, 15, 30, 10**6],
            labels=["Not yet due", "1-7 days late", "8-15 days late", "16-30 days late", "30+ days late"],
        )
        ageing_table = (
            ageing.groupby(buckets, observed=False)
            .agg(Orders=("Order No", "nunique"), SKU_lines=("Order No", "size"), Pending_Qty=("Pending", "sum"))
            .reset_index()
            .rename(columns={"Days overdue": "Ageing (ex-factory)", "SKU_lines": "SKU lines", "Pending_Qty": "Pending Qty"})
        )
        ageing_table.columns = ["Ageing (ex-factory)", "Orders", "SKU lines", "Pending Qty"]
        charts.append(
            ("Ageing - pending qty by days past ex-factory", ageing_table.set_index("Ageing (ex-factory)")[["Pending Qty"]])
        )
        late = ageing[ageing["Days overdue"] > 0]
        if not late.empty:
            notes.append(
                f"{late['Order No'].nunique()} order(s) are past ex-factory with "
                f"{late['Pending'].sum():,.0f} pcs not yet packed; oldest is "
                f"{int(late['Days overdue'].max())} days late."
            )
        ageing_table["Pending Qty"] = ageing_table["Pending Qty"].map(lambda v: f"{v:,.0f}")
        tables.append(("Ageing by ex-factory date", ageing_table))
    except Exception:
        pass

    try:
        design_tna = build_design_tna(results)
        if not design_tna.empty:
            tna = build_tna_summary(design_tna)
            counts = (
                tna.groupby(["Process", "_STATUS_TYPE"]).size().unstack(fill_value=0)
            )
            counts = counts.rename(columns={"DELAY": "Delayed", "PENDING": "Pending", "ONTIME": "On time"})
            charts.append(("TNA status by process", counts))
            delayed = tna[tna["_STATUS_TYPE"] == "DELAY"]
            if not delayed.empty:
                notes.append(
                    f"TNA: {len(delayed)} order/process line(s) are delayed - "
                    + ", ".join(sorted(delayed["Process"].astype(str).unique()))
                    + "."
                )
            tna_view = tna[["Order", "Process", "Commitment Date", "Completed Date", "Status"]].copy()
            for column in ["Commitment Date", "Completed Date"]:
                tna_view[column] = pd.to_datetime(tna_view[column], errors="coerce").dt.strftime("%d-%b-%Y").fillna("")
            tables.append(("TNA - commitment vs actual", tna_view.reset_index(drop=True)))
    except Exception:
        pass

    return tables, charts, notes


def _requested_delivery_month(question):
    month_match = re.search(
        r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|"
        r"jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|"
        r"nov(?:ember)?|dec(?:ember)?)\s*[-/ ]\s*(20\d{2})\b",
        question,
        flags=re.IGNORECASE,
    )
    if month_match is None:
        return None
    return pd.Period(
        pd.to_datetime(
            f"{month_match.group(1)[:3]} {month_match.group(2)}",
            format="%b %Y",
        ),
        freq="M",
    )


MONTH_LOOKUP = {
    name: number
    for number, names in enumerate(
        [
            ("jan", "january"), ("feb", "february"), ("mar", "march"),
            ("apr", "april"), ("may",), ("jun", "june"), ("jul", "july"),
            ("aug", "august"), ("sep", "sept", "september"),
            ("oct", "october"), ("nov", "november"), ("dec", "december"),
        ],
        start=1,
    )
    for name in names
}
MONTH_PATTERN = (
    r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|"
    r"dec(?:ember)?)"
)


def _requested_cutoff_date(question):
    """Return (cutoff_timestamp, is_whole_month) for day/month phrases."""
    today = pd.Timestamp.today().normalize()
    day_first = re.search(
        rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s*(?:of\s+)?{MONTH_PATTERN}\b"
        r"(?:[\s,.-]*(20\d{2}))?",
        question,
        flags=re.IGNORECASE,
    )
    month_first = re.search(
        rf"\b{MONTH_PATTERN}\s*[-/ ]?\s*(\d{{1,2}})(?:st|nd|rd|th)?\b"
        r"(?:[\s,.-]*(20\d{2}))?",
        question,
        flags=re.IGNORECASE,
    )
    day = month = year = None
    if day_first is not None:
        day, month, year = day_first.groups()
    elif month_first is not None:
        month, day, year = month_first.groups()
        if len(day) == 4:
            return None, False
    if day is not None:
        try:
            return (
                pd.Timestamp(
                    year=int(year) if year else today.year,
                    month=MONTH_LOOKUP[month.casefold()],
                    day=int(day),
                ),
                False,
            )
        except (ValueError, KeyError):
            return None, False

    month_only = re.search(
        rf"\b{MONTH_PATTERN}\s*[-/ ]?\s*(20\d{{2}})?\b",
        question,
        flags=re.IGNORECASE,
    )
    if month_only is not None and re.search(
        r"\b(ship|deliver|ex[\s-]?factory|before|by|till|until|in|for)\b",
        question,
        flags=re.IGNORECASE,
    ):
        month_name, year_text = month_only.groups()
        period = pd.Period(
            year=int(year_text) if year_text else today.year,
            month=MONTH_LOOKUP[month_name.casefold()],
            freq="M",
        )
        return period.end_time.normalize(), True
    return None, False


def _build_buyer_cutoff_report(question, dataframes):
    requested_buyer = _requested_buyer_value(question)
    cutoff, whole_month = _requested_cutoff_date(question)
    if not requested_buyer or cutoff is None:
        return None
    if not re.search(
        r"\b(ship|shipped|shipping|deliver|delivery|ex[\s-]?factory|before|by)\b",
        question,
        flags=re.IGNORECASE,
    ):
        return None

    master = dataframes.get("MASTER")
    if master is None or master.empty:
        return "No master order records are available."
    buyer_column = first_existing_column(master, ["BUYER NO", "BUYER", "CUSTOMER"])
    date_column = first_existing_column(master, ["EX FACTORY"])
    if buyer_column is None or date_column is None:
        return "The master file has no buyer or EX FACTORY column."

    buyer_values = master[buyer_column].map(_rag_cell_text).map(normalize_text)
    buyer_mask = buyer_values == normalize_text(requested_buyer)
    if not buyer_mask.any():
        return f"No master records match buyer **{requested_buyer}** exactly."

    dates = _chat_parse_dates(master[date_column], dayfirst=True)
    status_column = first_existing_column(master, ["CURRENT STATUS", "CURRENT STATU"])
    open_mask = (
        ~master[status_column].map(_rag_cell_text).str.upper().isin(["SHIPPED", "CANCELLED"])
        if status_column is not None
        else pd.Series(True, index=master.index)
    )
    buyer_mask = buyer_mask & open_mask
    only_month = bool(
        whole_month
        and re.search(r"\bin\b", question, flags=re.IGNORECASE)
        and not re.search(r"\b(before|by|till|until)\b", question, flags=re.IGNORECASE)
    )
    if only_month:
        date_mask = (dates.dt.to_period("M") == cutoff.to_period("M"))
        scope = f"EX FACTORY in {cutoff:%b %Y} (open orders, shipped/cancelled excluded)"
    else:
        date_mask = dates <= cutoff
        scope = f"EX FACTORY on or before {cutoff:%d-%b-%Y} (open orders, shipped/cancelled excluded)"
    rows = master.loc[buyer_mask & date_mask].copy()
    if rows.empty:
        return f"No orders found for buyer **{requested_buyer}** with {scope}."

    def column_sum(group, name):
        column = first_existing_column(group, [name])
        if column is None:
            return 0
        return pd.to_numeric(group[column], errors="coerce").fillna(0).sum()

    measures = [
        ("Order Qty", "PO QTY"),
        ("Fabric Completed", "WH QTY"),
        ("Sewing Completed", "STITCHED QTY"),
        ("Sewing Bal", "SEW BLANCE QTY"),
        ("Pack Completed", "PACKED QTY"),
        ("Pack Bal", "PACKED BAL QTY"),
        ("Balance to Ship", "BALANCE TO SHIP QTY"),
    ]
    order_column = first_existing_column(rows, ["ORDER NO"])
    table_rows = []
    for _, group in rows.groupby("_ORDER_KEY", sort=False):
        group_dates = _chat_parse_dates(
            group[date_column], dayfirst=True
        )
        record = {
            "Order No": _rag_cell_text(group[order_column].iloc[0]),
            "SKUs": group["_MATCH_KEY"].replace("", pd.NA).dropna().nunique(),
            "Ex-Factory": group_dates.max(),
        }
        for label, source_name in measures:
            record[label] = column_sum(group, source_name)
        po_values = pd.to_numeric(
            group[first_existing_column(group, ["PO QTY"])], errors="coerce"
        ).fillna(0)
        wh_column = first_existing_column(group, ["WH QTY"])
        wh_values = (
            pd.to_numeric(group[wh_column], errors="coerce").fillna(0)
            if wh_column is not None
            else 0
        )
        record["Fabric Bal"] = (po_values - wh_values).clip(lower=0).sum()
        table_rows.append(record)
    table = pd.DataFrame(table_rows).sort_values("Ex-Factory").reset_index(drop=True)
    measures.insert(2, ("Fabric Bal", ""))
    table = table[["Order No", "SKUs", "Ex-Factory"] + [m[0] for m in measures]]

    total = {"Order No": "TOTAL", "SKUs": table["SKUs"].sum(), "Ex-Factory": pd.NaT}
    for label, _ in measures:
        total[label] = table[label].sum()
    table = pd.concat([table, pd.DataFrame([total])], ignore_index=True)
    table["Ex-Factory"] = table["Ex-Factory"].map(
        lambda value: "" if pd.isna(value) else value.strftime("%d-%b-%Y")
    )
    for label, _ in measures:
        table[label] = table[label].map(lambda value: f"{value:,.0f}")

    insight_tables, insight_charts, insight_notes = _build_wip_ageing_tna(rows)

    return {
        "text": (
            f"### Buyer {requested_buyer} - {len(rows)} SKU line(s) in "
            f"{len(table) - 1} order(s), {scope}\n"
            f"**Total order qty: {total['Order Qty']:,.0f} pcs** | "
            f"Fabric received (WH): {total['Fabric Completed']:,.0f} | "
            f"Packed: {total['Pack Completed']:,.0f} | "
            f"Balance to ship: {total['Balance to Ship']:,.0f}"
        ),
        "tables": [("Order-wise fabric / sewing / pack status", table)] + insight_tables,
        "charts": insight_charts,
        "analysis": "\n".join(f"- {line}" for line in insight_notes),
    }


_CRITICAL_CACHE = {}

CRITICAL_PROCESS_HINTS = [
    (r"\byarn\b", ["YARN"]),
    (r"\byd\b|yarn[- ]dye", ["YD", "YD WEAVING"]),
    (r"\bweav", ["YD WEAVING"]),
    (r"\bgreige\b", ["GREIGE"]),
    (r"\bfabric\b", ["FABRIC COMPLETED"]),
    (r"\bfdfp\b", ["FDFP"]),
    (r"\b(cut|cutting)\b", ["CUTTING"]),
    (r"\b(sew|sewing|stitch\w*)\b", ["SEWING", "STITCHING"]),
    (r"\b(pack|packing)\b", ["PACKING"]),
    (r"\bcheck\w*\b", ["CHECKING"]),
]


_CRITICAL_SOURCES = [
    # label, result keys, order, design, name, buyer, commit dates, qty, done qty, balance, received date, owner
    ("YARN", ["yarn"], ["Order No"], [], [], ["Buyer"], ["Yarn commitment"],
     [], [], [], ["Recd date"], []),
    ("YD", ["yd"], ["Order no"], [], ["Colour"], ["Buyer"],
     ["Revised Committed date", "PP meeting commitment date"],
     ["Order qty"], ["Rec Kgs/Bun"], ["Bal to rec Bun/Kgs"], [], ["Dyed By", "Mill Name"]),
    ("YD WEAVING", ["yd_wvg"], ["Order No"], ["Design no"], ["Design name"], ["Buyer"],
     ["PP meeting commit date"], ["Order Qty"], ["Wvg received qty"], ["balance"], [],
     ["Weaving unit"]),
    ("GREIGE", ["greige_current", "greige_completed"], ["Work order number"], [], ["Quality"],
     ["Buyer number"], ["Kora Commitmen date"], ["Order Qty"], ["Fab received"], ["balance"],
     [], []),
    ("FDFP", ["fdfp"], ["PO NO"], ["DESIGN NO"], ["DESIGN"], ["BUYER"],
     ["REVISED PPM COMMITMENT", "Comit Date"], ["STICHING QNTY. IN MTRS"],
     ["DYED & Print FABRIC RECEIVED QNTY", "FAB REC QTY IN PCS"], ["Balance To Receive"], [],
     ["SUPPLIER"]),
]

# Fabric completed to packing come from the over-all meeting file.
_CRITICAL_MASTER_STAGES = [
    ("FABRIC COMPLETED", ["WH COMMIT DATE", "FABRIC ACTUAL DATE"], ["WH QTY"], []),
    ("CUTTING", ["CUTTING COMMIT DATE", "CUTTING ACTUAL COM DATE"], ["CUTTING QTY"], ["CUTTING LOCATION"]),
    ("SEWING", ["SEW COMMIT DATE", "SEW ACTUAL COMMIT DATE"], ["STITCHED QTY"], ["SEW LOCATION"]),
    ("CHECKING", ["CK PK COMMIT DATE", "CK ACTUAL COMMIT DATE"], ["CHECKED QTY"], ["PACK LOCATION"]),
    ("FILLING", ["FILLING ACTUAL COMMIT DATE"], ["FILLING QTY"], ["FILLING LOCATION"]),
    ("PACKING", ["CK PK COMMIT DATE", "PACK ACTUAL COMMIT DATE"], ["PACKED QTY"], ["PACK LOCATION"]),
]


def _critical_lines_from_sources(results, today):
    """Open commitments due on or before today, read from each process's own sheet."""
    floor = pd.Timestamp("2000-01-01")
    ceiling = pd.Timestamp("2100-01-01")

    def text_of(frame, names):
        column = first_existing_column(frame, names) if names else None
        if column is None:
            return pd.Series("", index=frame.index)
        return frame[column].map(_rag_cell_text)

    def dates_of(frame, names):
        merged = pd.Series(pd.NaT, index=frame.index, dtype="datetime64[ns]")
        for name in names:
            column = first_existing_column(frame, [name])
            if column is not None:
                parsed = _chat_parse_dates(frame[column], dayfirst=True)
                parsed = parsed.where((parsed >= floor) & (parsed < ceiling))
                merged = merged.fillna(parsed)
        return merged

    def numbers_of(frame, names):
        column = first_existing_column(frame, names) if names else None
        if column is None:
            return pd.Series(float("nan"), index=frame.index)
        return pd.to_numeric(frame[column], errors="coerce")

    parts = []
    for label, keys, order_n, design_n, name_n, buyer_n, commit_n, qty_n, done_n, bal_n, recd_n, owner_n in _CRITICAL_SOURCES:
        frames = [results[k] for k in keys if results.get(k) is not None and not results[k].empty]
        if not frames:
            continue
        frame = pd.concat(frames, ignore_index=True)
        commit = dates_of(frame, commit_n)
        qty, done, balance = numbers_of(frame, qty_n), numbers_of(frame, done_n), numbers_of(frame, bal_n)
        pending = balance.where(balance.notna(), qty - done)
        if recd_n:
            open_line = dates_of(frame, recd_n).isna()
        else:
            open_line = pending > 0
        if qty_n and bal_n:
            open_line = open_line & (pending.fillna(1) > 0)
        pick = commit.le(today) & commit.ge(floor) & open_line
        if not pick.any():
            continue
        parts.append(_critical_frame(frame, pick, label, commit, qty, done, order_n, design_n,
                                     name_n, buyer_n, owner_n, text_of))

    master = results.get("master")
    if master is not None and not master.empty:
        qty = numbers_of(master, ["PO QTY"])
        fallback = dates_of(master, ["EX FACTORY"])
        for label, commit_n, done_n, owner_n in _CRITICAL_MASTER_STAGES:
            done = numbers_of(master, done_n)
            commit = dates_of(master, commit_n)
            # Stage commitment dates that are blank in the master fall back to ex-factory.
            commit = commit.fillna(fallback) if label != "FILLING" else commit
            pick = commit.le(today) & commit.ge(floor) & ((qty - done.fillna(0)) > 0)
            if not pick.any():
                continue
            parts.append(_critical_frame(master, pick, label, commit, qty, done, ["ORDER NO"],
                                         ["DESIGN NO"], ["DESIGN NAME"], ["BUYER NO", "BUYER"],
                                         owner_n, text_of))
    if not parts:
        return pd.DataFrame()
    return pd.concat(parts, ignore_index=True)


def _critical_frame(frame, pick, label, commit, qty, done, order_n, design_n, name_n, buyer_n,
                    owner_n, text_of):
    part = frame.loc[pick]
    return pd.DataFrame(
        {
            "Order": text_of(part, order_n),
            "Design": text_of(part, design_n),
            "Process": label,
            "Commitment Date": commit[pick],
            "Completed Date": pd.NaT,
            "Buyer": text_of(part, buyer_n),
            "Design Name": text_of(part, name_n),
            "Quantity": qty[pick],
            "Completed Qty": done[pick],
            "Owner": text_of(part, owner_n),
        }
    ).reset_index(drop=True)


def _build_critical_orders_report(question, dataframes):
    """Orders whose commitment date is today or earlier and are not complete, by process."""
    if not re.search(
        r"\b(critical|dela\w*|overdue|late|behind|impact(?:ed|s)?|pending\s+commitments?)\b",
        question,
        flags=re.IGNORECASE,
    ):
        return None

    master = dataframes.get("MASTER")
    if master is None or master.empty:
        return "No master order records are available."

    status_column = first_existing_column(master, ["CURRENT STATUS", "CURRENT STATU"])
    buyer_column = first_existing_column(master, ["BUYER NO", "BUYER"])
    order_column = first_existing_column(master, ["ORDER NO"])
    open_master = master
    if status_column is not None:
        open_master = master.loc[
            ~master[status_column].map(_rag_cell_text).str.upper().isin(["SHIPPED", "CANCELLED"])
        ]

    requested_buyer = _requested_buyer_value(question)
    scope_note = "all open orders"
    if requested_buyer and buyer_column is not None:
        buyer_mask = (
            open_master[buyer_column].map(_rag_cell_text).map(normalize_text)
            == normalize_text(requested_buyer)
        )
        if not buyer_mask.any():
            return f"No open orders found for buyer **{requested_buyer}**."
        open_master = open_master.loc[buyer_mask]
        scope_note = f"buyer {requested_buyer}"
    if open_master.empty:
        return "There are no open orders to analyse."

    wanted_processes = []
    for pattern, names in CRITICAL_PROCESS_HINTS:
        if re.search(pattern, question, flags=re.IGNORECASE):
            wanted_processes.extend(names)
    recycle_yarn_query = bool(
        re.search(r"\byarn\b", question, flags=re.IGNORECASE)
        and re.search(r"\brecycl\w*\b", question, flags=re.IGNORECASE)
    )

    today = pd.Timestamp.today().normalize()
    cache_key = (
        normalize_text(requested_buyer or ""),
        today,
        id(master),
        len(open_master),
        recycle_yarn_query,
    )
    cached = _CRITICAL_CACHE.get(cache_key)
    if cached is None:
        results = get_results_for_master_subset(open_master)
        if recycle_yarn_query:
            yarn_source = results.get("yarn")
            if yarn_source is None or yarn_source.empty:
                return "No YARN records are available to verify recycled-yarn commitments."

            recycle_columns = [
                column
                for column in yarn_source.columns
                if (
                    "yarn" in normalize_text(column)
                    and any(
                        marker in normalize_text(column)
                        for marker in (
                            "type",
                            "category",
                            "class",
                            "kind",
                            "description",
                            "material",
                            "composition",
                        )
                    )
                )
                or normalize_text(column)
                in {"type", "category", "description", "details", "material"}
            ]
            if not recycle_columns:
                return (
                    "I can't verify **recycled yarn** specifically: the YARN "
                    "source has no yarn type, material, or description field. "
                    "Please add that classification to the source data."
                )

            recycle_mask = pd.Series(False, index=yarn_source.index)
            for column in recycle_columns:
                recycle_mask |= yarn_source[column].map(_rag_cell_text).str.contains(
                    r"\brecycl\w*\b",
                    case=False,
                    regex=True,
                    na=False,
                )
            if not recycle_mask.any():
                return (
                    "No YARN rows are explicitly labeled as recycled, so I can't "
                    "verify recycled-yarn critical orders from the current data."
                )
            results["yarn"] = yarn_source.loc[recycle_mask].copy()

        critical = _critical_lines_from_sources(results, today)
        if not critical.empty:
            critical["Process"] = critical["Process"].replace({"STITCHING": "SEWING"})
        _CRITICAL_CACHE.clear()
        _CRITICAL_CACHE[cache_key] = critical
    else:
        critical = cached
    critical = critical.copy()
    if wanted_processes and not critical.empty:
        critical = critical[critical["Process"].isin(wanted_processes)]
    if critical.empty:
        return (
            f"✅ No critical lines found for {scope_note}: every commitment dated "
            f"on or before {today:%d-%b-%Y} is already complete."
        )

    order_key = critical["Order"].map(normalize_order_number)
    master_view = open_master.copy()
    master_view["_OK"] = master_view["_ORDER_KEY"]
    status_by_order = (
        master_view.groupby("_OK")[status_column].agg(
            lambda s: " | ".join(dict.fromkeys(v for v in s.map(_rag_cell_text) if v))
        )
        if status_column is not None
        else pd.Series(dtype=str)
    )
    buyer_by_order = (
        master_view.groupby("_OK")[buyer_column].agg(
            lambda s: " | ".join(dict.fromkeys(v for v in s.map(_rag_cell_text) if v))
        )
        if buyer_column is not None
        else pd.Series(dtype=str)
    )
    critical["Days Delayed"] = (today - critical["Commitment Date"]).dt.days
    critical["Buyer"] = [
        _rag_cell_text(buyer) or buyer_by_order.get(key, "")
        for buyer, key in zip(critical.get("Buyer", pd.Series([None] * len(critical), index=critical.index)), order_key)
    ]
    critical["Current Status"] = order_key.map(status_by_order).fillna("")

    process_order = [
        p for p in [
            "YARN", "YD", "YD WEAVING", "GREIGE", "FDFP", "FABRIC COMPLETED", "WASHING / SANFO",
            "CUTTING", "SEWING", "STITCHING", "CHECKING", "FILLING", "PACKING",
        ]
        if p in set(critical["Process"])
    ] + sorted(set(critical["Process"]) - {
        "YARN", "YD", "YD WEAVING", "GREIGE", "FDFP", "FABRIC COMPLETED", "WASHING / SANFO",
        "CUTTING", "SEWING", "STITCHING", "CHECKING", "FILLING", "PACKING",
    })

    summary_rows = []
    tables = []
    row_limit = 200
    for process_name in process_order:
        part = critical[critical["Process"] == process_name].sort_values(
            "Days Delayed", ascending=False
        )
        part_quantity = pd.to_numeric(part.get("Quantity"), errors="coerce")
        part_completed = pd.to_numeric(part.get("Completed Qty"), errors="coerce")
        summary_rows.append(
            {
                "Process": process_name,
                "Critical Orders": part["Order"].nunique(),
                "Critical SKUs": part[["Order", "Design"]].drop_duplicates().shape[0],
                "Critical Lines": len(part),
                "Pending Qty": f"{(part_quantity.fillna(0) - part_completed.fillna(0)).clip(lower=0).sum():,.0f}",
                "Max Days Delayed": int(part["Days Delayed"].max()),
            }
        )
        view = pd.DataFrame(
            {
                "Buyer": part["Buyer"],
                "Order": part["Order"],
                "Design": part["Design"],
                "Design Name": part.get("Design Name"),
                "Order Qty": part_quantity.map(lambda v: "" if pd.isna(v) else f"{v:,.0f}"),
                "Completed Qty": part_completed.map(lambda v: "" if pd.isna(v) else f"{v:,.0f}"),
                "Commitment": part["Commitment Date"].dt.strftime("%d-%b-%Y"),
                "Days Delayed": part["Days Delayed"],
                "Owner / Location": part["Owner"] if "Owner" in part else "",
                "Order Status": part["Current Status"],
            }
        ).fillna("").reset_index(drop=True)
        title = f"{process_name} - {len(part)} critical line(s)"
        if len(view) > row_limit:
            title += f" (showing top {row_limit})"
        tables.append((title, view.head(row_limit)))

    summary = pd.DataFrame(summary_rows)
    chart = summary.set_index("Process")[["Critical Lines"]]
    worst = summary.sort_values("Critical Lines", ascending=False).iloc[0]
    notes = [
        f"**{critical['Order'].nunique()} order(s)** have at least one commitment due on or "
        f"before today that is not complete.",
        f"Most critical process: **{worst['Process']}** with {int(worst['Critical Lines'])} line(s) "
        f"across {int(worst['Critical Orders'])} order(s).",
        f"Longest delay: {int(critical['Days Delayed'].max())} days.",
    ]
    buyer_table = (
        critical.assign(Buyer=critical["Buyer"].replace("", "Unknown"))
        .groupby(["Buyer", "Process"])
        .agg(
            Orders=("Order", "nunique"),
            Lines=("Order", "size"),
            **{"Max Days Delayed": ("Days Delayed", "max")},
        )
        .reset_index()
        .sort_values(["Orders", "Lines"], ascending=False)
    )
    buyer_totals = (
        critical.assign(Buyer=critical["Buyer"].replace("", "Unknown"))
        .groupby("Buyer")["Order"].nunique()
        .sort_values(ascending=False)
    )
    if len(buyer_totals) > 0:
        notes.append(
            f"Most impacted buyer: **{buyer_totals.index[0]}** with "
            f"{int(buyer_totals.iloc[0])} delayed order(s)."
        )
    return {
        "text": (
            f"### Critical orders as on {today:%d-%b-%Y} - {scope_note}\n"
            "Critical = commitment date is today or earlier and the process is not yet complete "
            "(open orders only; shipped/cancelled excluded)."
        ),
        "tables": [("Summary by process", summary), ("Buyer-wise delayed orders by process", buyer_table)] + tables,
        "charts": [("Critical lines by process", chart)],
        "analysis": "\n".join(f"- {n}" for n in notes),
    }


def _build_pack_balance_by_month_report(question, dataframes):
    asks_packing = bool(
        re.search(r"\b(pack(?:ing)?|packed)\b", question, flags=re.IGNORECASE)
    )
    asks_balance = bool(
        re.search(r"\b(balance|pending|to\s+pack)\b", question, flags=re.IGNORECASE)
    )
    asks_monthly = bool(
        re.search(r"\b(month(?:ly)?|month[\s-]*wise)\b", question, flags=re.IGNORECASE)
    )
    if not (asks_packing and asks_balance and asks_monthly):
        return None

    master = dataframes.get("MASTER")
    if master is None or master.empty:
        return "No master order records are available for packing-balance analysis."

    date_column = first_existing_column(master, ["EX FACTORY"])
    balance_column = first_existing_column(master, ["PACKED BAL QTY"])
    order_qty_column = first_existing_column(master, ["PO QTY"])
    packed_qty_column = first_existing_column(master, ["PACKED QTY"])
    if date_column is None:
        return "Cannot group packing balance by month: the master file has no EX FACTORY date."
    if balance_column is None and (
        order_qty_column is None or packed_qty_column is None
    ):
        return (
            "Cannot calculate packing balance: the master file has neither "
            "PACKED BAL QTY nor both PO QTY and PACKED QTY."
        )

    source = master.copy()
    dates = _chat_parse_dates(source[date_column], dayfirst=True)
    if balance_column is not None:
        balance = pd.to_numeric(source[balance_column], errors="coerce")
    else:
        balance = pd.Series(float("nan"), index=source.index)
    if order_qty_column is not None and packed_qty_column is not None:
        order_qty = pd.to_numeric(source[order_qty_column], errors="coerce")
        packed_qty = pd.to_numeric(source[packed_qty_column], errors="coerce")
        calculated_balance = (order_qty - packed_qty).where(
            order_qty.notna() & packed_qty.notna()
        )
        balance = balance.fillna(calculated_balance)
    if not balance.notna().any():
        return (
            "Cannot calculate packing balance: the available quantity fields "
            "are blank or invalid."
        )

    source["_CHAT_PACK_BALANCE"] = balance.clip(lower=0)
    source["_CHAT_PACK_MONTH"] = dates.dt.to_period("M")

    status_column = first_existing_column(master, ["CURRENT STATUS", "CURRENT STATU"])
    if status_column is not None:
        open_mask = ~source[status_column].map(_rag_cell_text).str.upper().isin(
            ["SHIPPED", "CANCELLED"]
        )
    else:
        open_mask = pd.Series(True, index=source.index)
    missing_balance_count = int(
        (
            open_mask
            & source["_CHAT_PACK_MONTH"].notna()
            & source["_CHAT_PACK_BALANCE"].isna()
        ).sum()
    )
    source = source.loc[
        open_mask
        & source["_CHAT_PACK_MONTH"].notna()
        & source["_CHAT_PACK_BALANCE"].gt(0)
    ].copy()
    if source.empty:
        return (
            "No open, dated orders have a positive packing balance in the master data."
        )

    order_column = first_existing_column(master, ["ORDER NO"])
    if order_column is None:
        source["_CHAT_ORDER_COUNT_KEY"] = source.index.astype(str)
        order_count = ("_CHAT_ORDER_COUNT_KEY", "nunique")
    else:
        source["_CHAT_ORDER_COUNT_KEY"] = source[order_column].map(_rag_cell_text)
        order_count = ("_CHAT_ORDER_COUNT_KEY", "nunique")

    monthly = (
        source.groupby("_CHAT_PACK_MONTH")
        .agg(
            **{
                "Open Orders": order_count,
                "Packing Balance Qty": ("_CHAT_PACK_BALANCE", "sum"),
            }
        )
        .reset_index()
        .sort_values("_CHAT_PACK_MONTH")
    )
    monthly["Month"] = monthly["_CHAT_PACK_MONTH"].map(
        lambda period: period.strftime("%b %Y")
    )
    monthly = monthly[["Month", "Open Orders", "Packing Balance Qty"]]
    chart = monthly.set_index("Month")[["Packing Balance Qty"]]
    missing_balance_note = (
        f" {missing_balance_count} open, dated row(s) with unknown balance "
        "were excluded."
        if missing_balance_count
        else ""
    )
    return {
        "text": (
            "### Packing balance by month\n"
            "Grouped by EX FACTORY month from open master orders; shipped and "
            "cancelled orders are excluded. Uses PACKED BAL QTY, falling back "
            "to PO QTY minus PACKED QTY where the balance is blank. "
            "Rows without a valid date or positive balance are excluded."
            + missing_balance_note
        ),
        "tables": [("Monthly packing balance", monthly)],
        "charts": [("Packing balance by EX FACTORY month", chart)],
    }


def _answer_structured_ppc_question(user_question, dataframes):
    question = user_question.strip()
    pack_balance_report = _build_pack_balance_by_month_report(
        question, dataframes
    )
    if pack_balance_report is not None:
        return pack_balance_report
    cutoff_report = _build_buyer_cutoff_report(question, dataframes)
    if cutoff_report is not None:
        return cutoff_report
    critical_report = _build_critical_orders_report(question, dataframes)
    if critical_report is not None:
        return critical_report
    asks_for_order_status = bool(
        re.search(
            r"\b(status|progress|details?|track(?:ing)?|where)\b",
            question,
            flags=re.IGNORECASE,
        )
    )
    if asks_for_order_status:
        order_token = _requested_order_number(question)
        if order_token is not None:
            return _build_order_status_report(order_token, dataframes)

    asks_for_orders = bool(
        re.search(
            r"\b(list|show|give|which|what)\b.{0,50}\border(s)?\b",
            question,
            re.IGNORECASE,
        )
    )
    asks_for_delivery = bool(
        re.search(
            r"\b(ship(?:ped|ping)?|deliver(?:ed|y)?|ex[\s-]?factory)\b",
            question,
            re.IGNORECASE,
        )
    )
    requested_month = _requested_delivery_month(question)
    requested_buyer = _requested_buyer_value(question)

    if asks_for_orders and asks_for_delivery and requested_month is not None and requested_buyer:
        master = dataframes.get("MASTER")
        if master is None or master.empty:
            return "No master order records are available."

        buyer_column = first_existing_column(
            master,
            ["BUYER NO", "BUYER", "CUSTOMER"],
        )
        date_column = first_existing_column(master, ["EX FACTORY"])
        if buyer_column is None or date_column is None:
            missing = []
            if buyer_column is None:
                missing.append("buyer")
            if date_column is None:
                missing.append("EX FACTORY date")
            return (
                "Cannot verify the requested order list: the master data has no "
                + " or ".join(missing)
                + " column."
            )

        normalized_requested_buyer = normalize_text(requested_buyer)
        buyer_values = master[buyer_column].map(_rag_cell_text)
        buyer_matches = master.loc[
            buyer_values.map(normalize_text) == normalized_requested_buyer,
            buyer_column,
        ].dropna().map(_rag_cell_text).unique()
        if len(buyer_matches) == 0:
            return f"No master records match buyer {requested_buyer} exactly."
        if len(buyer_matches) > 1:
            return (
                f"Buyer {requested_buyer} matches multiple buyer values in the "
                "master data. Please specify the exact buyer identifier."
            )

        buyer_mask = buyer_values.map(normalize_text) == normalized_requested_buyer
        delivery_dates = master[date_column].map(
            lambda value: pd.to_datetime(
                value,
                errors="coerce",
                dayfirst=True,
            )
        )
        month_mask = delivery_dates.dt.to_period("M") == requested_month
        matching_orders = master.loc[buyer_mask & month_mask].copy()
        if matching_orders.empty:
            return (
                f"No orders found for buyer {buyer_matches[0]} with an EX FACTORY "
                f"date in {requested_month.strftime('%b %Y')}."
            )

        summary = build_order_list_summary(matching_orders)
        record_limit = 50
        answer = (
            f"Buyer {buyer_matches[0]} - {len(summary)} order(s) with an "
            f"EX FACTORY date in {requested_month.strftime('%b %Y')}:\n\n"
            + summary.head(record_limit).to_string(index=False)
        )
        if len(summary) > record_limit:
            answer += f"\n\nShowing the first {record_limit} of {len(summary)} orders."
        return answer

    asks_about_yd_delays = bool(
        re.search(r"\byd\b|yarn[- ]dye(?:ing)?", question, re.I)
        and re.search(
            r"\b(dela\w*|overdue|late|critical|risk(?:y|s)?|behind|impact(?:ed|s)?)\b",
            question,
            re.I,
        )
    )
    if asks_about_yd_delays:
        source = dataframes.get("YD")
        if source is None or source.empty:
            return "No YD records are available."

        unit_column = first_existing_column(source, ["Bundles / Kg's", "UOM"])
        if unit_column is None:
            return "Cannot verify YD delays: the YD source has no quantity-unit column."
        source = source[
            source[unit_column]
            .fillna("")
            .astype(str)
            .str.strip()
            .str.casefold()
            .isin(["kg", "kgs"])
        ].copy()
        if source.empty:
            return "The YD source has no Kgs records to check for delays."

        order_qty_column = first_existing_column(source, ["Order qty"])
        received_qty_column = first_existing_column(source, ["Rec Kgs/Bun"])
        if order_qty_column is None or received_qty_column is None:
            return "Cannot verify YD delays: required order or received quantity is missing."
        order_qty = pd.to_numeric(source[order_qty_column], errors="coerce").fillna(0)
        received_qty = pd.to_numeric(source[received_qty_column], errors="coerce").fillna(0)
        balance_column = first_existing_column(source, ["Bal to rec Bun/Kgs", "Balance"])
        fallback_balance = (order_qty - received_qty).clip(lower=0)
        if balance_column is None:
            balance = fallback_balance
        else:
            balance = (
                pd.to_numeric(source[balance_column], errors="coerce")
                .fillna(fallback_balance)
                .clip(lower=0)
            )

        commitment_column = first_existing_column(
            source,
            ["PP meeting commitment date"],
        )
        commitment_dates = (
            pd.to_datetime(
                source[commitment_column],
                errors="coerce",
                dayfirst=True,
            )
            if commitment_column is not None
            else pd.Series(pd.NaT, index=source.index, dtype="datetime64[ns]")
        )
        today = pd.Timestamp.today().normalize()
        source["_STATUS"] = _classify_yd_dashboard_status(
            balance,
            order_qty,
            commitment_dates,
            today,
            threshold_ratio=0.05,
        )
        delayed = source[source["_STATUS"] == "Delayed"].copy()
        if delayed.empty:
            return (
                f"No delayed YD Kgs orders as of {today:%d %b %Y}. "
                "The dashboard classifies a row as delayed when its remaining "
                "balance is over 5% and its commitment date is today or earlier."
            )

        order_column = first_existing_column(delayed, ["Order no", "Order No"])
        if order_column is None:
            return "Delayed YD rows were found, but the source has no order-number column."
        buyer_column = first_existing_column(delayed, ["Buyer", "Buyer No"])
        detail = pd.DataFrame(index=delayed.index)
        detail["Buyer"] = (
            delayed[buyer_column].map(_rag_cell_text)
            if buyer_column is not None
            else "Unknown"
        )
        detail["Order No"] = delayed[order_column].map(_rag_cell_text)
        detail["SKU"] = (
            delayed["_MATCH_KEY"]
            if "_MATCH_KEY" in delayed.columns
            else detail["Order No"]
        )
        detail["Order Qty (Kgs)"] = order_qty.loc[delayed.index]
        detail["Balance (Kgs)"] = balance.loc[delayed.index]
        if commitment_column is not None:
            detail["Commitment Date"] = commitment_dates.loc[delayed.index].dt.strftime(
                "%d %b %Y"
            )
            detail["Days Late"] = (today - commitment_dates.loc[delayed.index]).dt.days

        buyer_summary = (
            detail.groupby("Buyer")
            .agg(
                **{
                    "Delayed Orders": ("Order No", "nunique"),
                    "Delayed SKUs": ("SKU", "nunique"),
                    "Balance (Kgs)": ("Balance (Kgs)", "sum"),
                }
            )
            .sort_values(
                ["Delayed Orders", "Balance (Kgs)"], ascending=False
            )
            .reset_index()
        )
        buyer_summary["Balance (Kgs)"] = buyer_summary["Balance (Kgs)"].round(1)

        order_count = detail["Order No"].nunique()
        sku_count = detail["SKU"].nunique()
        top = buyer_summary.iloc[0]
        text = (
            f"**YD delay impact as of {today:%d %b %Y}:** {order_count} delayed "
            f"order(s) / {sku_count} SKU(s) across {len(buyer_summary)} buyer(s). "
            f"Most impacted buyer: **{top['Buyer']}** "
            f"({top['Delayed Orders']} orders, {top['Delayed SKUs']} SKUs, "
            f"{top['Balance (Kgs)']:,.1f} Kgs pending).\n\n"
            "Rule: Kgs rows with more than 5% balance and commitment due today "
            "or earlier. Expand a table below for details."
        )

        tables = [("Buyer-wise YD delay summary", buyer_summary)]
        for buyer in buyer_summary["Buyer"].head(10):
            buyer_rows = detail[detail["Buyer"] == buyer]
            order_table = (
                buyer_rows.groupby("Order No")
                .agg(
                    SKUs=("SKU", "nunique"),
                    **{"Balance (Kgs)": ("Balance (Kgs)", "sum")},
                )
                .round({"Balance (Kgs)": 1})
                .reset_index()
                .sort_values("Balance (Kgs)", ascending=False)
            )
            tables.append((f"Buyer {buyer} - delayed orders / SKUs", order_table))
        return {"text": text, "tables": tables}

    return None


def _rag_cell_text(value):
    if pd.isna(value):
        return ""
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    text = str(value).strip()
    if re.fullmatch(r"-?\d+\.0+", text):
        return text[:text.index(".")]
    return text


@st.cache_resource(show_spinner="Preparing searchable PPC data...")
def _build_ppc_vector_index(_dataframes):
    dataframes = _dataframes
    documents = []
    metadata = []
    identifier_lookup = {}

    for source_name, frame in dataframes.items():
        if frame is None or frame.empty:
            continue

        visible_columns = [
            column
            for column in frame.columns
            if not str(column).startswith("_")
        ]
        identifier_columns = [
            column
            for column in visible_columns
            if any(
                marker in normalize_text(column)
                for marker in ("buyer", "order", "design", "card")
            )
        ]
        for row_number, row in enumerate(
            frame[visible_columns].itertuples(index=False, name=None),
            start=1,
        ):
            fields = []
            identifiers = {}
            for column, value in zip(visible_columns, row):
                value_text = _rag_cell_text(value)
                if not value_text:
                    continue
                fields.append(f"{column}: {value_text[:300]}")
                if column in identifier_columns:
                    identifiers[column] = value_text
            if not fields:
                continue

            document_index = len(documents)
            document = (
                f"Source: {source_name}; row: {row_number}. "
                + "; ".join(fields)
            )
            documents.append(document[:4000])
            metadata.append(
                {
                    "source": source_name,
                    "row_number": row_number,
                    "identifiers": identifiers,
                }
            )

            for column, value_text in identifiers.items():
                normalized_value = re.sub(
                    r"[^a-z0-9]",
                    "",
                    value_text.casefold(),
                )
                if normalized_value:
                    identifier_lookup.setdefault(
                        normalized_value,
                        [],
                    ).append(
                        (normalize_text(column), document_index)
                    )

    if not documents:
        raise ValueError("No searchable records were found in the PPC data.")

    postings = {}
    for document_index, document in enumerate(documents):
        body = document.split(". ", 1)[-1]
        for token in set(_ppc_tokens(body)):
            postings.setdefault(token, []).append(document_index)
    return {
        "documents": documents,
        "metadata": metadata,
        "identifier_lookup": identifier_lookup,
        "postings": postings,
    }


PPC_STOPWORDS = frozenset(
    "a an and are as at be by can critical do for from give has have how i in "
    "is it list me let know of on or order orders please show status tell the "
    "this to us was what which who with all any about there their them get "
    "delay delayed delays late overdue risk risks pending".split()
)
PPC_SOURCE_HINTS = {
    "yd": ("YD", "YD WEAVING"),
    "yarn": ("YARN",),
    "greige": ("GREIGE CURRENT", "GREIGE COMPLETED"),
    "fdfp": ("FDFP",),
    "weaving": ("YD WEAVING",),
    "master": ("MASTER", "MASTER ORDER SUMMARY"),
}


def _ppc_tokens(text):
    return re.findall(r"[a-z0-9]+", str(text).casefold())


def _lexical_ppc_search(rag_index, user_question, limit):
    tokens = [
        token
        for token in dict.fromkeys(_ppc_tokens(user_question))
        if token not in PPC_STOPWORDS and token not in PPC_SOURCE_HINTS
        and (len(token) >= 3 or token.isdigit() and len(token) >= 2)
    ]
    sources = {
        name
        for word, names in PPC_SOURCE_HINTS.items()
        if re.search(rf"\b{word}\b", user_question, flags=re.IGNORECASE)
        for name in names
    }
    total = len(rag_index["documents"])
    scores = {}
    for token in tokens:
        posting = rag_index["postings"].get(token)
        if not posting or len(posting) > total * 0.5:
            continue
        weight = math.log(total / len(posting)) + 1.0
        for document_index in posting:
            scores[document_index] = scores.get(document_index, 0.0) + weight
    if sources:
        in_source = {
            index: score
            for index, score in scores.items()
            if rag_index["metadata"][index]["source"] in sources
        }
        scores = in_source or scores
    ranked = sorted(scores.items(), key=lambda item: -item[1])[:limit]
    return [(index, f"keyword relevance {score:.1f}") for index, score in ranked]


def _retrieve_ppc_context(user_question, dataframes):
    rag_index = _build_ppc_vector_index(dataframes)
    candidates = []
    seen = set()

    question_tokens = {
        re.sub(r"[^a-z0-9]", "", token.casefold())
        for token in re.findall(r"[A-Za-z0-9]+", user_question)
    }
    question_tokens = {
        token
        for token in question_tokens
        if len(token) >= 2 and (not token.isdigit() or len(token) >= 3)
    }
    list_orders_question = bool(
        re.search(
            r"\b(list|show|give|which|what)\b.{0,50}\border(s)?\b",
            user_question,
            flags=re.IGNORECASE,
        )
    )
    explicit_buyer_question = bool(
        re.search(r"\b(buyer|customer)\b", user_question, flags=re.IGNORECASE)
    )
    buyer_identifier_match = any(
        "buyer" in column_name or "customer" in column_name
        for token in question_tokens
        for column_name, document_index in (
            rag_index["identifier_lookup"].get(token, [])
        )
        if rag_index["metadata"][document_index]["source"]
        in {"MASTER", "MASTER ORDER SUMMARY"}
    )
    buyer_question = explicit_buyer_question or (
        list_orders_question and buyer_identifier_match
    )
    order_question = bool(
        re.search(r"\border(s)?\b", user_question, flags=re.IGNORECASE)
    )

    exact_matches = []
    for token in question_tokens:
        for column_name, document_index in (
            rag_index["identifier_lookup"].get(token, [])
        ):
            source_name = rag_index["metadata"][document_index]["source"]
            is_buyer_field = "buyer" in column_name or "customer" in column_name
            is_order_field = "order" in column_name
            if buyer_question and list_orders_question:
                if source_name not in {"MASTER", "MASTER ORDER SUMMARY"}:
                    continue
                if not is_buyer_field:
                    continue
            elif order_question and is_order_field:
                pass
            elif order_question:
                continue
            exact_matches.append(document_index)

    if buyer_question and list_orders_question:
        exact_matches.sort(
            key=lambda index: (
                rag_index["metadata"][index]["source"] != "MASTER ORDER SUMMARY"
            )
        )

    unique_exact_matches = list(dict.fromkeys(exact_matches))
    for document_index in unique_exact_matches:
        if document_index not in seen:
            candidates.append((document_index, "exact identifier match"))
            seen.add(document_index)
            if len(candidates) >= 100:
                break

    used_keyword_search = not unique_exact_matches
    if used_keyword_search:
        for document_index, reason in _lexical_ppc_search(
            rag_index, user_question, PPC_RAG_TOP_K
        ):
            candidates.append((document_index, reason))
            seen.add(document_index)

    if not candidates:
        return ""

    context_parts = []
    for document_index, match_reason in candidates:
        metadata = rag_index["metadata"][document_index]
        context_parts.append(
            f"[{metadata['source']} row {metadata['row_number']}; "
            f"{match_reason}] "
            f"{rag_index['documents'][document_index]}"
        )
    if len(unique_exact_matches) > 100:
        context_parts.append(
            "NOTE: Exact identifier matches exceeded the 100-record context "
            "limit; the retrieved match set is incomplete."
        )
    if used_keyword_search:
        context_parts.append(
            "NOTE: Keyword retrieval is limited to the top relevant rows and "
            "is not a complete dataset. Do not present totals or full lists "
            "as complete."
        )
    return "\n".join(context_parts)


def ask_ppc_ai(
    user_question,
    order_summary_df,
    summary_df=None,
    tna_df=None,
    dataframes=None,
    use_readme=False,
):

    try:
        def _ask_llm(prompt_text):
            reply = agent.run(prompt_text)
            return getattr(reply, "content", reply)

        # The Read Me folder is searched only when the user explicitly asks for it.
        if use_readme:
            readme_answer = readme_knowledge.answer_from_readme(user_question, _ask_llm)
            if readme_answer is not None:
                return readme_answer
            return "No relevant information was found in the Read Me folder."

        structured_answer = None
        if dataframes and readme_report.is_report_request(user_question):
            master_source = dataframes.get("MASTER")
            if master_source is not None and not master_source.empty:
                return readme_report.answer_report_request(
                    user_question, master_source
                )

        structured_answer = _answer_structured_ppc_question(
            user_question,
            dataframes or {},
        )
        if structured_answer is not None:
            return structured_answer

        context_parts = []
        if dataframes:
            retrieved_context = _retrieve_ppc_context(
                user_question,
                dataframes,
            )
            if retrieved_context:
                context_parts.append("RETRIEVED PPC RECORDS:\n" + retrieved_context)
        for section_name, frame in [
            ("CURRENT FILTERED ORDER SUMMARY", order_summary_df),
            ("CURRENT PROCESS SUMMARY", summary_df),
            ("CURRENT TNA SUMMARY", tna_df),
        ]:
            if frame is not None and not frame.empty:
                context_parts.append(
                    f"{section_name}:\n"
                    + frame.head(30).to_string(index=False)
                )
        context_text = "\n\n".join(context_parts)
        if not context_text:
            return "No PPC records are available to answer this question."

        prompt = f"""
You are Atlas PPC AI. Return only the final answer; do not reveal analysis,
chain-of-thought, or speculate about what the question might mean.

Answer only from the PPC evidence below. Never infer or invent buyer, order,
quantity, date, process, or status values. Match buyer and order identifiers
exactly; values such as buyer 555 and buyer 55UK are different. If the
evidence does not contain the requested information, say so. For list/count
questions, include only records that match the requested identifier and state
when the retrieved evidence is incomplete. If the evidence is marked as a
relevance-limited sample, do not calculate totals or claim a full list; explain
that a complete answer requires a supported structured report or a narrower
identifier/filter.

PPC evidence:
{context_text}

Question:
{user_question}

Rules:
1. Be concise and directly answer the question.
2. Highlight delays and risks only when shown in the evidence.
3. Cite the source and order number when available.
4. Do not include private reasoning, alternative interpretations, or a re-read of the question.
"""

        response = agent.run(
            prompt
        )

        content = getattr(response, "content", response)
        if not content or not str(content).strip():
            return (
                "I couldn't produce an answer for that. Try including an "
                "order number or buyer, e.g. **orders of buyer 777 shipping "
                "on or before 30 Oct 2026**."
            )
        return str(content)

    except Exception as error:

        return (
            f"Chat Error : {error}"
        )


def filter_by_order_keys(df, order_keys):
    if df is None or df.empty or "_ORDER_KEY" not in df.columns:
        return pd.DataFrame()
    return df[df["_ORDER_KEY"].isin(order_keys)].copy()


def get_results_for_master_subset(filtered_master):
    order_keys = set(
        filtered_master["_ORDER_KEY"]
        .dropna()
        .astype(str)
        .tolist()
    )
    return {
        "master": filtered_master.copy(),
        "yarn": filter_by_order_keys(yarn_df, order_keys),
        "yd": filter_by_order_keys(yd_df, order_keys),
        "yd_wvg": filter_by_order_keys(yd_wvg_df, order_keys),
        "greige_current": filter_by_order_keys(greige_current_df, order_keys),
        "greige_completed": filter_by_order_keys(greige_completed_df, order_keys),
        "fdfp": filter_by_order_keys(fdfp_df, order_keys),
    }


def _render_chat_answer(content):
    if isinstance(content, dict):
        st.markdown(content.get("text", ""))
        if content.get("analysis"):
            st.markdown("**Insights**")
            st.markdown(content["analysis"])
        for title, chart in content.get("charts", []):
            st.caption(title)
            st.bar_chart(chart, height=220)
        for title, table in content.get("tables", []):
            with st.expander(f"{title} ({len(table)} row(s))"):
                st.dataframe(
                    make_unique_display_columns(table),
                    hide_index=True,
                    width="stretch",
                )
        for download_label, download_bytes, download_name in content.get("downloads", []):
            st.download_button(
                download_label,
                data=download_bytes,
                file_name=download_name,
                mime=(
                    "application/vnd.openxmlformats-officedocument."
                    "spreadsheetml.sheet"
                ),
                key=f"ppc_dl_{abs(hash((download_name, len(download_bytes))))}_{id(content)}",
            )
    else:
        st.markdown(content)


CHAT_SUGGESTIONS = [
    "Order status of 10884",
    "Which YD orders are delayed?",
    "List orders for buyer 27A shipping in Feb 2026",
    "Which buyers have the most delayed orders?",
    "Show packing balance by EX FACTORY month as a chart and table",
    "Fill buyer 39 inspection schedule with PPC status",
]


def render_chatbot_corner():
    if "ppc_chat_history" not in st.session_state:
        st.session_state.ppc_chat_history = []

    with st.popover(
        "Atlas PPC Assistant",
        icon="💬",
        type="primary",
        width=640,
    ):
        st.markdown("#### 👋 Hi, I'm your PPC assistant")
        st.caption(
            "Ask about an order, buyer, delay or process. I check the Master, "
            "Yarn, YD, Weaving, Greige and FDFP files. Monthly packing-balance "
            "totals are grouped by EX FACTORY month."
        )

        chat_box = st.container(height=420, border=True)

        suggested = None
        if not st.session_state.ppc_chat_history:
            st.caption("Try one of these:")
            for index, suggestion in enumerate(CHAT_SUGGESTIONS):
                if st.button(
                    suggestion,
                    key=f"ppc_chat_suggestion_{index}",
                    width="stretch",
                ):
                    suggested = suggestion

        user_question = st.chat_input(
            "Ask about delays, buyers, orders, risks...",
            key="ppc_chat_input",
        )
        question = (user_question or suggested or "").strip()
        use_readme = False
        readme_question = st.session_state.pop("ppc_readme_question", None)
        if readme_question and not question:
            question = readme_question
            use_readme = True

        with chat_box:
            if not st.session_state.ppc_chat_history and not question:
                st.info(
                    "Your conversation will appear here. Type an order number "
                    "such as **order status of 10884** to get started."
                )
            for message in st.session_state.ppc_chat_history:
                with st.chat_message(message["role"]):
                    _render_chat_answer(message["content"])

            if question:
                st.session_state.ppc_chat_history.append(
                    {"role": "user", "content": question}
                )
                ppc_chat_dataframes = {
                    "MASTER": master_df,
                    "YARN": yarn_df,
                    "YD": yd_df,
                    "YD WEAVING": yd_wvg_df,
                    "GREIGE CURRENT": greige_current_df,
                    "GREIGE COMPLETED": greige_completed_df,
                    "FDFP": fdfp_df,
                }
                summary_columns = [
                    column
                    for column in (
                        "ORDER NO",
                        "BUYER NO",
                        "BUYER",
                        "PO QTY",
                        "EX FACTORY",
                        "PROCESS",
                        "_ORDER_KEY",
                        "_MATCH_KEY",
                    )
                    if column in master_df.columns
                ]
                ppc_chat_dataframes["MASTER ORDER SUMMARY"] = (
                    _build_full_master_order_summary(
                        master_df[summary_columns]
                    )
                )
                with st.chat_message("user"):
                    st.markdown(question)
                with st.chat_message("assistant"):
                    with st.spinner("Searching PPC records and preparing an answer..."):
                        answer = ask_ppc_ai(
                            user_question=question,
                            order_summary_df=ppc_chat_dataframes[
                                "MASTER ORDER SUMMARY"
                            ],
                            dataframes=ppc_chat_dataframes,
                            use_readme=use_readme,
                        )
                    _render_chat_answer(answer)
                st.session_state.ppc_chat_history.append(
                    {"role": "assistant", "content": answer}
                )

        user_questions = [
            m["content"]
            for m in st.session_state.ppc_chat_history
            if m["role"] == "user"
        ]
        if user_questions and st.button(
            "📖 Search Read Me folder for this question",
            key="ppc_chat_readme_search",
        ):
            st.session_state.ppc_readme_question = user_questions[-1]
            st.rerun()

        if st.session_state.ppc_chat_history:
            if st.button("🗑 Clear chat", key="ppc_chat_clear"):
                st.session_state.ppc_chat_history = []
                st.rerun()

        with st.expander("📁 Read Me folder - add documents"):
            st.caption(
                f"Files saved in `{readme_knowledge.README_DIR}` are searchable by the assistant "
                "(PDF, Word, Excel, CSV, text, PowerPoint, images, videos)."
            )
            uploads = st.file_uploader(
                "Add files",
                accept_multiple_files=True,
                key="readme_uploader",
                label_visibility="collapsed",
            )
            if uploads and st.button("Save to Read Me folder", key="readme_save"):
                for upload in uploads:
                    readme_knowledge.save_uploaded(upload.name, upload.getvalue())
                st.success(f"Saved {len(uploads)} file(s). Ask me about them now.")


# =========================================================
# STREAMLIT UI
# =========================================================

# =========================================================
# APPLICATION STYLING
# =========================================================

st.markdown(
    """
    <style>

    [data-testid="stMain"] div[data-testid="stPopover"] > button {
        width: auto;
    }

    [class*="st-key-codedot_"] {
        width: fit-content !important;
        margin: 0 0 0.25rem auto;
    }

    [class*="st-key-codedot_"] div[data-testid="stPopover"] > button {
        width: 22px !important;
        height: 22px !important;
        min-height: 22px !important;
        padding: 0 !important;
        border-radius: 50% !important;
        font-size: 11px;
        line-height: 1;
        color: #1a56db;
        border: 1px solid #b9c7e6;
        background: #ffffff;
        justify-content: center;
    }

    [class*="st-key-codedot_"] div[data-testid="stPopover"] > button svg {
        display: none;
    }

    [data-testid="stSidebar"] div[data-testid="stPopover"] {
        position: static;
        width: 100%;
        margin-bottom: 0.4rem;
    }

    [data-testid="stSidebar"] div[data-testid="stPopover"] > button {
        width: 100%;
        justify-content: flex-start;
        font-weight: 700;
    }

    div[data-testid="stPopoverBody"] {
        max-height: min(72vh, 620px);
        overflow-y: auto;
    }

    .stApp {
        background-color: #F4F6FA;
    }

    [data-testid="stMain"] {
        background-color: #F4F6FA;
    }

    [data-testid="stMain"] {
        overflow-y: auto !important;
        overflow-x: hidden;
        scrollbar-gutter: stable;
        scrollbar-color: #9AA4B2 #E9EDF2;
        scrollbar-width: auto;
    }

    [data-testid="stMainBlockContainer"] {
        padding-top: 2.5rem !important;
    }

    [data-testid="stSidebar"] [data-testid="stImage"] img {
        border-radius: 10px !important;
        width: 48px !important;
        height: 48px !important;
        object-fit: contain;
        padding: 4px;
        box-sizing: border-box;
        background-color: #FFFFFF;
    }

    .st-key-sidebar_brand {
        padding: 0.4rem 0.2rem 0.85rem;
        margin-bottom: 0.8rem;
        border-bottom: 1px solid rgba(216, 226, 239, 0.16);
    }

    .st-key-sidebar_brand [data-testid="stHorizontalBlock"] {
        align-items: center;
    }

    .sidebar-brand-title {
        color: #FFFFFF;
        font-size: 0.96rem;
        font-weight: 800;
        letter-spacing: 0.04em;
        line-height: 1.25;
    }

    .sidebar-brand-subtitle {
        margin-top: 0.2rem;
        color: #AEBBD0;
        font-size: 0.7rem;
        line-height: 1.3;
    }

    [data-testid="stMain"]::-webkit-scrollbar {
        width: 10px;
    }

    [data-testid="stMain"]::-webkit-scrollbar-track {
        background: #E9EDF2;
    }

    [data-testid="stMain"]::-webkit-scrollbar-thumb {
        background: #9AA4B2;
        border: 2px solid #E9EDF2;
        border-radius: 999px;
    }

    [data-testid="stMain"]::-webkit-scrollbar-thumb:hover {
        background: #697586;
    }

    .main h1,
    .main [data-testid="stMarkdownContainer"] h1 {
        font-size: 1.55rem !important;
        line-height: 1.2 !important;
        margin: 0.2rem 0 0.45rem !important;
    }

    .main h2,
    .main [data-testid="stMarkdownContainer"] h2 {
        font-size: 1.22rem !important;
        line-height: 1.25 !important;
        margin: 0.25rem 0 0.4rem !important;
    }

    .main h3,
    .main [data-testid="stMarkdownContainer"] h3 {
        font-size: 1.02rem !important;
        line-height: 1.3 !important;
        margin: 0.2rem 0 0.35rem !important;
    }

    .main [data-testid="stMarkdownContainer"] p {
        font-size: 0.9rem;
        line-height: 1.4;
        margin-bottom: 0.4rem;
    }

    .main [data-testid="stCaptionContainer"] {
        font-size: 0.76rem;
        line-height: 1.35;
    }

    [data-testid="stMetric"] {
        box-sizing: border-box;
        min-height: 4.1rem;
        padding: 0.55rem 0.7rem;
        border: 1px solid #E1E7F0;
        border-left: 4px solid var(--tile-accent, #5C7FA3);
        border-radius: 12px;
        background-color: #FFFFFF;
        box-shadow: 0 3px 12px rgba(25, 42, 70, 0.05);
    }

    .main [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(6n+1) {
        --tile-accent: #D3941B;
    }

    .main [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(6n+2) {
        --tile-accent: #258C88;
    }

    .main [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(6n+3) {
        --tile-accent: #5C7FA3;
    }

    .main [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(6n+4) {
        --tile-accent: #8B6AAE;
    }

    .main [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(6n+5) {
        --tile-accent: #D2695B;
    }

    .main [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(6n) {
        --tile-accent: #6D9867;
    }

    [data-testid="stVerticalBlockBorderWrapper"] {
        border: 1px solid #E1E7F0;
        border-left: 4px solid var(--tile-accent, #5C7FA3);
        border-radius: 14px;
        background-color: #FFFFFF;
        box-shadow: 0 3px 14px rgba(25, 42, 70, 0.06);
    }

    [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stMetric"] {
        padding: 0.75rem 0.85rem;
    }

    [class*="st-key-dashboard-kpi-"] [data-testid="stVerticalBlockBorderWrapper"] {
        min-height: 3.1rem;
        padding: 0.25rem 0.55rem !important;
        border: 1px solid #E1E7F0;
        border-left: 4px solid var(--tile-accent, #D3941B);
        border-radius: 12px;
        background-color: #FFFFFF;
        box-shadow: 0 4px 16px rgba(25, 42, 70, 0.07);
        transition: transform 160ms ease, box-shadow 160ms ease;
    }

    [class*="st-key-dashboard-kpi-"] [data-testid="stVerticalBlockBorderWrapper"]:hover {
        transform: translateY(-2px);
        box-shadow: 0 7px 20px rgba(25, 42, 70, 0.11);
    }

    [class*="st-key-dashboard-kpi-"] [data-testid="stMetric"] {
        min-width: 0;
        min-height: 0;
        padding: 0.45rem 0.35rem;
        border: 0;
        border-radius: 0;
        background: transparent;
        box-shadow: none;
    }

    [class*="st-key-dashboard-kpi-"] [data-testid="stMetricLabel"] {
        font-size: clamp(0.65rem, 0.8vw, 0.85rem);
    }

    [class*="st-key-dashboard-kpi-"] [data-testid="stMetricValue"] {
        font-size: clamp(0.9rem, 1.1vw, 1.25rem);
        overflow-wrap: anywhere;
    }

    .main [data-testid="stVegaLiteChart"],
    .main [data-testid="stPlotlyChart"],
    .main [data-testid="stArrowVegaLiteChart"] {
        box-sizing: border-box;
        min-width: min(10cm, 100%);
        padding: 0.65rem;
        border: 1px solid #DCE5EF;
        border-left: 4px solid var(--tile-accent, #258C88);
        border-radius: 14px;
        background-color: #FFFFFF;
        box-shadow: 0 3px 14px rgba(25, 42, 70, 0.05);
    }

    .main [data-testid="stDataFrame"],
    .main [data-testid="stTable"] {
        border: 1px solid #DCE5EF;
        border-left: 4px solid var(--tile-accent, #5C7FA3);
        border-radius: 12px;
        background-color: #FFFFFF;
        overflow: hidden;
    }

    .main [data-testid="stMarkdownContainer"] h3 {
        padding: 0.45rem 0.65rem;
        border-left: 3px solid #5C7FA3;
        border-radius: 7px;
        background-color: #E8EDF2;
        color: #253447;
    }

    .yd-dashboard-title {
        display: flex;
        flex-direction: column;
        gap: 0.2rem;
        width: 100%;
        box-sizing: border-box;
        margin: 0.2rem 0 0.8rem;
        padding: 0.65rem 1rem 0.6rem;
        border: 1px solid #F1D9A9;
        border-left: 5px solid #D3941B;
        border-radius: 14px;
        background: linear-gradient(110deg, #FFF9ED 0%, #FFF0D0 68%, #F7D68F 100%);
        color: #253247;
        line-height: 1.25;
        letter-spacing: 0.02em;
    }

    .yd-dashboard-title-text {
        font-size: 1.35rem;
        font-weight: 800;
    }

    .yd-dashboard-title-meta {
        align-self: flex-end;
        color: #405C75;
        font-size: 0.76rem;
        font-weight: 600;
        letter-spacing: 0;
    }

    .app-dashboard-title {
        display: flex;
        flex-direction: column;
        gap: 0.2rem;
        min-height: 4.2rem;
        justify-content: center;
        box-sizing: border-box;
        padding: 0.8rem 1rem 0.7rem;
        border: 1px solid #F1D9A9;
        border-left: 5px solid #D3941B;
        border-radius: 14px;
        background: linear-gradient(110deg, #FFF9ED 0%, #FFF0D0 68%, #F7D68F 100%);
        color: #253247;
        box-shadow: 0 3px 14px rgba(124, 84, 18, 0.07);
    }

    .app-dashboard-title-text {
        font-size: 1.5rem;
        font-weight: 800;
        line-height: 1.2;
    }

    .app-dashboard-subtitle {
        font-weight: 700;
        color: #365572;
    }

    .app-dashboard-title-meta {
        align-self: flex-end;
        color: #405C75;
        font-size: 0.72rem;
        font-weight: 600;
    }

    .st-key-yd_otd_panel,
    .st-key-yd_month_balance,
    .st-key-yd_location_balance,
    .st-key-yd_lot_ranges,
    .st-key-yd_dynamic_summary,
    .st-key-yd_unit_summary,
    .st-key-yd_order_details,
    .st-key-yd_otd_panel [data-testid="stVerticalBlockBorderWrapper"],
    .st-key-yd_month_balance [data-testid="stVerticalBlockBorderWrapper"],
    .st-key-yd_location_balance [data-testid="stVerticalBlockBorderWrapper"],
    .st-key-yd_lot_ranges [data-testid="stVerticalBlockBorderWrapper"],
    .st-key-yd_dynamic_summary [data-testid="stVerticalBlockBorderWrapper"],
    .st-key-yd_unit_summary [data-testid="stVerticalBlockBorderWrapper"],
    .st-key-yd_order_details [data-testid="stVerticalBlockBorderWrapper"] {
        border: 1px solid #DCE5EF;
        border-left: 4px solid var(--tile-accent, #258C88);
        border-radius: 14px;
        background-color: #FFFFFF;
        box-shadow: 0 3px 14px rgba(25, 42, 70, 0.05);
    }

    .st-key-yarn_otd_panel {
        --tile-accent: #D3941B;
    }

    .st-key-yarn_balance_panel {
        --tile-accent: #258C88;
    }

    .st-key-yarn_summary_panel {
        --tile-accent: #8B6AAE;
    }

    .st-key-yarn_decision_summary,
    .st-key-yd_action_summary,
    .st-key-yd_wvg_action_summary {
        --tile-accent: #8B6AAE;
    }

    .st-key-yarn_decision_summary [data-testid="stMarkdownContainer"] p,
    .st-key-yd_action_summary [data-testid="stMarkdownContainer"] p,
    .st-key-yd_wvg_action_summary [data-testid="stMarkdownContainer"] p {
        font-size: 1.02rem;
        line-height: 1.55;
    }

    .st-key-yarn_details_panel {
        --tile-accent: #D2695B;
    }

    .st-key-yd_otd_panel {
        --tile-accent: #D3941B;
    }

    .st-key-yd_month_balance {
        --tile-accent: #258C88;
    }

    .st-key-yd_location_balance {
        --tile-accent: #5C7FA3;
    }

    .st-key-yd_lot_ranges {
        --tile-accent: #8B6AAE;
    }

    .st-key-yd_dynamic_summary {
        --tile-accent: #D2695B;
    }

    .st-key-yd_unit_summary {
        --tile-accent: #6D9867;
    }

    .st-key-yd_order_details {
        --tile-accent: #5C7FA3;
    }

    .st-key-yd_otd_panel [data-testid="stMarkdownContainer"] h3,
    .st-key-yd_month_balance [data-testid="stMarkdownContainer"] h3,
    .st-key-yd_location_balance [data-testid="stMarkdownContainer"] h3,
    .st-key-yd_lot_ranges [data-testid="stMarkdownContainer"] h3,
    .st-key-yd_dynamic_summary [data-testid="stMarkdownContainer"] h3,
    .st-key-yd_unit_summary [data-testid="stMarkdownContainer"] h3,
    .st-key-yd_order_details [data-testid="stMarkdownContainer"] h3 {
        margin: 0.2rem 0 0.55rem !important;
        padding: 0.45rem 0.65rem;
        border-radius: 7px;
        background-color: #E8EDF2;
        color: #253447;
    }

    @media (min-width: 64rem) {
        .st-key-yd_month_balance,
        .st-key-yd_location_balance {
            min-width: 10cm;
        }
    }

    div.stButton > button {
        min-height: 2.15rem;
        padding: 0.35rem 0.7rem;
        font-size: 0.84rem;
    }

    /* Sidebar styling */
    [data-testid="stSidebar"] {
        background-color: #142236;
        border-right: 1px solid #263850;
    }

    [data-testid="stSidebar"] > div:first-child {
        padding-top: 1rem;
    }

    /* Sidebar headings */
    [data-testid="stSidebar"] h1,
    [data-testid="stSidebar"] h2,
    [data-testid="stSidebar"] h3 {
        color: #F3F6FB;
    }

    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
    [data-testid="stSidebar"] [data-testid="stCaptionContainer"] {
        color: #AEBBD0;
    }

    [data-testid="stSidebar"] label {
        color: #D6DEEA;
    }

    [data-testid="stSidebar"] hr {
        border-color: rgba(216, 226, 239, 0.16);
    }

    [data-testid="stSidebar"] div.stButton > button,
    [data-testid="stSidebar"] div[data-testid="stPopover"] > button {
        min-height: 2.45rem;
        padding: 0.5rem 0.75rem;
        border: 1px solid #2B3D55;
        border-radius: 9px;
        background-color: #1B2B40;
        color: #E3EAF4;
        font-weight: 650;
        text-align: left;
        transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
    }

    [data-testid="stSidebar"] div.stButton > button:hover,
    [data-testid="stSidebar"] div[data-testid="stPopover"] > button:hover {
        border-color: #D3941B;
        background-color: #263A53;
        color: #FFFFFF;
    }

    [data-testid="stSidebar"] div[data-testid="stPopover"] > button {
        border-left: 3px solid #D3941B;
        background-color: #253750;
    }

    [data-testid="stSidebar"] [data-testid="stPopoverBody"] {
        border: 1px solid #2B3D55;
        border-radius: 12px;
        background-color: #18283D;
    }

    [data-testid="stSidebar"] [data-testid="stPopoverBody"] [data-testid="stMarkdownContainer"] p {
        color: #AEBBD0;
        font-size: 0.68rem;
        font-weight: 800;
        letter-spacing: 0.12em;
    }

    /* Primary buttons */
    div.stButton > button[kind="primary"] {
        background-color: #D3941B;
        color: #FFFFFF;
        border: 1px solid #B77A0D;
        font-weight: 700;
        border-radius: 9px;
    }

    div.stButton > button[kind="primary"]:hover {
        background-color: #B77A0D;
        color: #FFFFFF;
        border-color: #9C670A;
    }

    </style>
    """,
    unsafe_allow_html=True,
)


# =========================================================
# SESSION STATE
# =========================================================

for key, default in {
    "report_results": None,
    "filtered_master": None,
    "report_error": "",
    "report_label": "",
    "active_page": "REPORT",
    "last_refreshed_at": None,
}.items():
    if key not in st.session_state:
        st.session_state[key] = default

if st.session_state.last_refreshed_at is None:
    st.session_state.last_refreshed_at = pd.Timestamp.now()


# =========================================================
# APPLICATION HEADER
# =========================================================

header_col2 = st.container()

with header_col2:
    _HEADER_SLOT = st.empty()

_render_dashboard_title("REPORT VIEW")
def apply_delivery_filter(df, delivery_period):
    if delivery_period == "ALL":
        return df

    ex_factory_column = first_existing_column(df, ["EX FACTORY"])
    if ex_factory_column is None:
        return df.iloc[0:0].copy()

    dates = pd.to_datetime(df[ex_factory_column], errors="coerce")
    today = pd.Timestamp.today().normalize()
    current_week_start = today - pd.Timedelta(days=today.weekday())
    current_week_end = current_week_start + pd.Timedelta(days=6)

    if delivery_period == "Previous Week":
        start = current_week_start - pd.Timedelta(days=7)
        end = current_week_start - pd.Timedelta(days=1)
        mask = dates.between(start, end)
    elif delivery_period == "Current Week":
        mask = dates.between(current_week_start, current_week_end)
    elif delivery_period == "Next Week":
        start = current_week_start + pd.Timedelta(days=7)
        end = start + pd.Timedelta(days=6)
        mask = dates.between(start, end)
    elif delivery_period == "Till Booking":
        mask = dates.notna() & (dates <= today)
    else:
        mask = pd.Series(True, index=df.index)

    return df[mask].copy()


def apply_report_filters(
    source_df,
    selected_buyers,
    selected_orders,
    selected_processes,
    delivery_period,
):
    filtered = source_df

    buyer_column = first_existing_column(filtered, ["BUYER NO", "BUYER"])
    order_column = first_existing_column(filtered, ["ORDER NO"])

    if selected_buyers and "ALL" not in selected_buyers:
        if buyer_column is None:
            return filtered.iloc[0:0].copy()
        filtered = filtered[
            filtered[buyer_column].astype(str).isin(selected_buyers)
        ]

    if selected_orders and "ALL" not in selected_orders:
        if order_column is None:
            return filtered.iloc[0:0].copy()
        selected_order_keys = {
            normalize_order_number(value)
            for value in selected_orders
        }
        filtered = filtered[
            filtered["_ORDER_KEY"].isin(selected_order_keys)
        ]

    if selected_processes and "ALL" not in selected_processes:
        process_mask = pd.Series(False, index=filtered.index)
        for process_name in selected_processes:
            flag_column = process_flag_name(process_name)
            if flag_column in filtered.columns:
                process_mask = process_mask | filtered[flag_column].fillna(False)
        filtered = filtered[process_mask]

    if delivery_period == "ALL":
        return filtered.copy()
    return apply_delivery_filter(filtered, delivery_period)


# =========================================================
# LEFT SIDEBAR
# =========================================================

with st.sidebar:

    logo_file = str(PROJECT_ROOT / "assets" / "atlas_logo.jpg")

    with st.container(key="sidebar_brand"):
        logo_column, brand_column = st.columns([0.8, 2.2], gap="small")
        with logo_column:
            st.image(logo_file, width=48)
        with brand_column:
            st.markdown(
                '<div class="sidebar-brand-title">ATLAS PPC</div>'
                '<div class="sidebar-brand-subtitle">Production Control</div>',
                unsafe_allow_html=True,
            )


    # ---------------------------------
    # Refresh data
    # ---------------------------------

    if st.button(
        "🔄 Refresh Data",
        width="stretch",
        key="refresh_data_button",
    ):

        st.cache_data.clear()
        st.session_state.last_refreshed_at = pd.Timestamp.now()

        for key in [
            "report_results",
            "filtered_master",
            "report_error",
            "report_label",
        ]:
            st.session_state.pop(
                key,
                None
            )

        st.rerun()


    with st.popover("📊 DASHBOARD", width="stretch"):
        st.caption("SUB INDEX")
        for _label, _page, _key in [
            ("YARN", "YARN_DASHBOARD", "yarn_dashboard_page_button"),
            ("YD", "YD_DASHBOARD", "yd_dashboard_page_button"),
            ("YD WVG", "YD_WVG_DASHBOARD", "yd_wvg_dashboard_page_button"),
            ("CUT TO PACK", "CUT_TO_PACK_DASHBOARD", "cut_to_pack_dashboard_page_button"),
            ("OVER ALL", "PROCESS_DASHBOARD", "process_dashboard_page_button"),
            ("TNA", "TNA_DASHBOARD", "tna_dashboard_page_button"),
        ]:
            if st.button(_label, width="stretch", key=_key):
                st.session_state.active_page = _page
                st.rerun()

    if st.button(
        "🗂️ TNA WORKSPACE",
        width="stretch",
        key="tna_workspace_page_button",
    ):
        st.session_state.active_page = "TNA_WORKSPACE"
        st.rerun()

    if st.button(
        "📦 LIVE ORDER STATUS",
        width="stretch",
        key="live_order_status_button",
    ):
        st.session_state.show_live_filters = not st.session_state.get(
            "show_live_filters",
            False,
        )
        st.session_state.active_page = "REPORT"
        st.rerun()

    # Widgets stay rendered (to keep their state) and are only hidden by CSS.
    if not st.session_state.get("show_live_filters", False):
        st.markdown(
            "<style>.st-key-live_filters_box{display:none;}</style>",
            unsafe_allow_html=True,
        )

    live_order_popover = st.container(key="live_filters_box")

    st.divider()


    with live_order_popover:
        # ---------------------------------
        # Locate filter columns
        # ---------------------------------

        buyer_column = (
            first_existing_column(
                master_df,
                [
                    "BUYER NO",
                    "BUYER",
                ]
            )
        )

        order_column = (
            first_existing_column(
                master_df,
                [
                    "ORDER NO",
                ]
            )
        )


        # ---------------------------------
        # Buyer filter
        # ---------------------------------

        buyers = ["ALL"]

        if buyer_column is not None:

            buyers += sorted(
                master_df[
                    buyer_column
                ]
                .dropna()
                .astype(str)
                .unique()
                .tolist()
            )

        selected_buyers = st.multiselect(
            "Buyer",
            buyers,
            default=["ALL"],
            placeholder="Search Buyer...",
            key="selected_buyers",
        )


        # ---------------------------------
        # Process filter
        # ---------------------------------

        selected_processes = st.multiselect(
            "Process",
            [
                "ALL",
                "YARN",
                "YD",
                "YD WEAVING",
                "GREIGE",
                "FDFP",
                "WASHING / SANFO",
                "OTHER PROCESS",
                "CUT TO PACK",
            ],
            default=["ALL"],
            placeholder="Search Process...",
            key="selected_processes",
        )


        # ---------------------------------
        # Cascade Buyer into Order
        # ---------------------------------

        filtered_orders_df = master_df

        if (
            selected_buyers
            and "ALL" not in selected_buyers
            and buyer_column is not None
        ):

            filtered_orders_df = (
                filtered_orders_df[
                    filtered_orders_df[
                        buyer_column
                    ]
                    .astype(str)
                    .isin(
                        selected_buyers
                    )
                ]
            )


        # ---------------------------------
        # Optional process cascade
        # ---------------------------------

        if (
            selected_processes
            and "ALL"
            not in selected_processes
        ):

            process_mask = pd.Series(
                False,
                index=filtered_orders_df.index,
            )

            for process_name in (
                selected_processes
            ):

                flag_column = (
                    process_flag_name(
                        process_name
                    )
                )

                if (
                    flag_column
                    in filtered_orders_df.columns
                ):

                    process_mask = (
                        process_mask
                        |
                        filtered_orders_df[
                            flag_column
                        ]
                        .fillna(False)
                    )

            filtered_orders_df = (
                filtered_orders_df[
                    process_mask
                ]
            )


        # ---------------------------------
        # Order filter
        # ---------------------------------

        order_list = ["ALL"]

        if order_column is not None:

            order_list += sorted(
                filtered_orders_df[
                    order_column
                ]
                .dropna()
                .astype(str)
                .unique()
                .tolist()
            )

        selected_orders = st.multiselect(
            "Order Number",
            order_list,
            default=["ALL"],
            placeholder="Search Order...",
            key="selected_orders",
        )


        # ---------------------------------
        # Delivery filter
        # ---------------------------------

        delivery_period = st.selectbox(
            "Delivery Schedule",
            [
                "ALL",
                "Previous Week",
                "Current Week",
                "Next Week",
                "Till Booking",
            ],
            key="delivery_period",
        )


        st.divider()


        # ---------------------------------
        # Run report
        # ---------------------------------

        run_query = st.button(
            "▶ Run Report",
            width="stretch",
            type="primary",
            key="run_report_button",
        )

        st.caption(
            "Select Buyer, Process, Order, "
            "or Delivery Schedule and click "
            "Run Report."
        )

    st.divider()
    render_chatbot_corner()

if run_query:
    st.session_state.active_page = "REPORT"
    try:
        filtered_master = apply_report_filters(
            master_df,
            selected_buyers,
            selected_orders,
            selected_processes,
            delivery_period,
        )

        if filtered_master.empty:
            st.session_state.report_error = "No matching records found."
            st.session_state.report_results = None
            st.session_state.filtered_master = None
        else:
            st.session_state.filtered_master = filtered_master
            st.session_state.report_results = get_results_for_master_subset(filtered_master)
            st.session_state.report_error = ""

            unique_orders = (
                filtered_master["_ORDER_KEY"].replace("", pd.NA).dropna().nunique()
            )
            if unique_orders == 1:
                st.session_state.report_label = "Single Order"
            elif selected_buyers and "ALL" not in selected_buyers:
                st.session_state.report_label = "Buyer-wise"
            elif selected_processes and "ALL" not in selected_processes:
                st.session_state.report_label = "Process-wise"
            elif delivery_period != "ALL":
                st.session_state.report_label = "Delivery-wise"
            else:
                st.session_state.report_label = "Overall"

    except Exception as error:
        st.session_state.report_error = str(error)
        st.session_state.report_results = None
        st.session_state.filtered_master = None

if st.session_state.active_page == "PROCESS_DASHBOARD":
    render_process_dashboard_page()
    st.stop()

if st.session_state.active_page == "YD_DASHBOARD":
    render_yd_dashboard_page()
    st.stop()

if st.session_state.active_page == "YARN_DASHBOARD":
    render_yarn_dashboard_page()
    st.stop()

if st.session_state.active_page == "YD_WVG_DASHBOARD":
    render_yd_wvg_dashboard_page()
    st.stop()

if st.session_state.active_page == "CUT_TO_PACK_DASHBOARD":
    render_cut_to_pack_dashboard_page()
    st.stop()

if st.session_state.active_page == "TNA_DASHBOARD":
    render_tna_dashboard_page()
    st.stop()

if st.session_state.active_page == "TNA_WORKSPACE":
    render_tna_workspace_page()
    st.stop()

if st.session_state.report_error:
    st.error(st.session_state.report_error)
# =========================================================
# MAIN REPORT AREA
# =========================================================

results = st.session_state.report_results
filtered_master = st.session_state.filtered_master

if results is None or filtered_master is None:
    st.stop()

order_summary = build_order_list_summary(filtered_master)
unique_order_count = filtered_master["_ORDER_KEY"].replace("", pd.NA).dropna().nunique()

st.success(
    f"{st.session_state.report_label} report: "
    f"{unique_order_count} order(s), {len(filtered_master)} master row(s)."
)

if unique_order_count == 1:
    header_data = build_order_header(results)
    c1, c2, c3 = st.columns(3)
    c1.metric("Buyer", header_data.get("buyer_no", "Not Available"))
    c2.metric("Order Number", header_data.get("order_no", "Not Available"))
    c3.metric("Master SKUs", header_data.get("master_sku", 0))
    c4, c5, c6 = st.columns(3)
    c4.metric("Order Qty", format_qty(header_data.get("order_qty")))
    c5.metric("PP Meeting Date", format_date(header_data.get("pp_date")))
    c6.metric("Ex-Factory Date", format_date(header_data.get("ex_factory")))
    _code_dot(extra_objects=(build_order_header,))
else:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Orders", unique_order_count)
    c2.metric(
        "Master SKUs",
        filtered_master["_MATCH_KEY"].replace("", pd.NA).dropna().nunique(),
    )
    c3.metric("Order Qty", format_qty(safe_numeric_sum(filtered_master, ["PO QTY"])))
    c4.metric(
        "Buyers",
        filtered_master[buyer_column].dropna().astype(str).nunique()
        if buyer_column is not None else 0,
    )
    _code_dot()

report_view = st.radio(
    "Select Report View",
    ["SUMMARY", "TNA", "DRILL DOWN"],
    horizontal=True,
    key="report_view",
)
if report_view == "SUMMARY":
    st.subheader("Process-wise Summary")
    summary_df = build_process_summary(results, include_fdfp_greige=True)
    display_summary = summary_df.copy()
    for column in ["Master Qty", "Process Qty", "Qty", "Completed", "Balance"]:
        if column in display_summary.columns:
            display_summary[column] = display_summary[column].apply(format_qty)
    display_summary = display_summary.rename(columns={"Process Qty": "Order Qty"})
    st.dataframe(display_summary,width="stretch",hide_index=True)

    if unique_order_count > 1:
        st.subheader("Matching Orders")
    display_orders = order_summary.copy()
    display_orders["Ex-Factory"] = display_orders["Ex-Factory"].apply(format_date)
    display_orders = display_orders.reset_index(drop=True)

    st.caption(
        "Click a **Master SKUs** cell to see each design's quantities, or a "
        "**Process** cell to see that process's source details."
    )
    orders_builder = GridOptionsBuilder.from_dataframe(display_orders)
    orders_builder.configure_default_column(
        filter=True,
        floatingFilter=True,
        sortable=True,
        resizable=True,
        minWidth=110,
    )
    orders_builder.configure_column(
        "Master SKUs",
        cellStyle={"cursor": "pointer", "color": "#1a56db", "fontWeight": "600"},
    )
    orders_builder.configure_column(
        "Process",
        cellStyle={"cursor": "pointer", "color": "#1a56db"},
        minWidth=220,
    )
    orders_response = AgGrid(
        display_orders,
        gridOptions=orders_builder.build(),
        height=min(420, 90 + 36 * len(display_orders)),
        fit_columns_on_grid_load=True,
        update_on=["cellClicked"],
        theme="streamlit",
        key="report_orders_grid",
    )
    clicked_column, clicked_row = _clicked_grid_cell(orders_response.event_data)
    if clicked_column in ("Master SKUs", "Process") and clicked_row.get(
        "Order Number"
    ):
        st.session_state["report_drill"] = {
            "column": clicked_column,
            "order": str(clicked_row["Order Number"]),
            "process": str(clicked_row.get("Process", "")),
        }
    _render_report_drill(filtered_master, st.session_state.get("report_drill"))

elif report_view == "TNA":

    st.subheader(
        "Commitment vs Actual | TNA"
    )

    design_tna_df = (
        build_design_tna(
            results
        )
    )
   
    if design_tna_df.empty:

        st.info(
            "TNA information is not "
            "available for this selection."
        )

    else:

        tna_summary_df = (
            build_tna_summary(
                design_tna_df
            )
        )


        # ---------------------------------
        # Format summary dates
        # ---------------------------------

        summary_display = (
            tna_summary_df[
                [
                    "Order",
                    "Design",
                    "Process",
                    "Commitment Date",
                    "Completed Date",
                    "Status"
                ]
            ].copy()
        )

        summary_display[
            "Commitment Date"
        ] = summary_display[
            "Commitment Date"
        ].apply(format_date)

        summary_display[
            "Completed Date"
        ] = summary_display[
            "Completed Date"
        ].apply(format_date)


        # ---------------------------------
        # Click/select one order row
        # ---------------------------------

        st.caption(
            "Select any row to view all "
            "designs and processes for "
            "that order."
        )

        tna_event = st.dataframe(
            summary_display.style.map(
                lambda value:
                    (
                        "background-color:"
                        "#E2F0DD;"
                        "color:#365B32;"
                        "font-weight:bold;"
                    )
                    if (
                        isinstance(
                            value,
                            str
                        )
                        and "On Time"
                        in value
                    )
                    else (
                        "background-color:"
                        "#F2E0E5;"
                        "color:#784453;"
                        "font-weight:bold;"
                    )
                    if (
                        isinstance(
                            value,
                            str
                        )
                        and "Delay"
                        in value
                    )
                    else (
                        "background-color:"
                        "#F3EAD2;"
                        "color:#705B2D;"
                    )
                    if (
                        isinstance(
                            value,
                            str
                        )
                        and "Pending"
                        in value
                    )
                    else "",
                subset=["Status"]
            ),
            width="stretch",
            hide_index=True,
            key="tna_summary_table",
            on_select="rerun",
            selection_mode="single-row"
        )


        # ---------------------------------
        # Design-wise TNA after row click
        # ---------------------------------

        selected_rows = (
            tna_event.selection.rows
            if tna_event is not None
            else []
        )

        if selected_rows:

            selected_row_index = (
                selected_rows[0]
            )

            selected_order = (
                summary_display.iloc[
                    selected_row_index
                ]["Order"]
            )

            order_design_tna = (
                design_tna_df[
                    design_tna_df[
                        "Order"
                    ].astype(str)
                    ==
                    str(selected_order)
                ].copy()
            )


            st.subheader(
                f"Design-wise TNA | "
                f"Order {selected_order}"
            )


            design_display = (
                order_design_tna[
                    [
                        "Order",
                        "Design",
                        "Process",
                        "Commitment Date",
                        "Completed Date",
                        "Status"
                    ]
                ].copy()
            )

            design_display[
                "Commitment Date"
            ] = design_display[
                "Commitment Date"
            ].apply(format_date)

            design_display[
                "Completed Date"
            ] = design_display[
                "Completed Date"
            ].apply(format_date)


            st.dataframe(
                design_display.style.map(
                    lambda value:
                        (
                            "background-color:"
                            "#E2F0DD;"
                            "color:#365B32;"
                            "font-weight:bold;"
                        )
                        if (
                            isinstance(
                                value,
                                str
                            )
                            and "On Time"
                            in value
                        )
                        else (
                            "background-color:"
                            "#F2E0E5;"
                            "color:#784453;"
                            "font-weight:bold;"
                        )
                        if (
                            isinstance(
                                value,
                                str
                            )
                            and "Delay"
                            in value
                        )
                        else (
                            "background-color:"
                            "#F3EAD2;"
                            "color:#705B2D;"
                        )
                        if (
                            isinstance(
                                value,
                                str
                            )
                            and "Pending"
                            in value
                        )
                        else "",
                    subset=["Status"]
                ),
                width="stretch",
                hide_index=True
            )

elif report_view == "DRILL DOWN":

    st.subheader(
        "Process Drill-Down"
    )

    # ---------------------------------
    # Choose one order for drill-down
    # ---------------------------------

    if unique_order_count > 1:

        order_options = (
            order_summary[
                "Order Number"
            ]
            .dropna()
            .astype(str)
            .tolist()
        )

        drill_order = st.selectbox(
            "Select Order to Drill Down",
            order_options,
            key="drill_order"
        )

        drill_results = get_order_status(
            drill_order
        )

        drill_master = drill_results[
            "master"
        ]

    else:

        drill_results = results

        drill_master = results[
            "master"
        ]


    # ---------------------------------
    # Process progress summary
    # ---------------------------------

    st.subheader(
        "Process Progress Summary"
    )

    drill_summary = (
        build_process_summary(
            drill_results
        )
    )

    if drill_summary.empty:

        st.info(
            "Process summary is not "
            "available for this order."
        )

    else:

        progress_display = (
            drill_summary.copy()
        )

        qty_column = (
            "Process Qty"
            if "Process Qty"
            in progress_display.columns
            else "Qty"
        )

        if (
            qty_column
            in progress_display.columns
        ):

            completed_values = (
                pd.to_numeric(
                    progress_display[
                        "Completed"
                    ],
                    errors="coerce"
                )
                if "Completed"
                in progress_display.columns
                else pd.Series(
                    float("nan"),
                    index=progress_display.index
                )
            )
            required_values = pd.to_numeric(
                progress_display[
                    qty_column
                ],
                errors="coerce"
            )

            progress_display[
                "% Complete"
            ] = (
                completed_values
                .div(
                    required_values.where(
                        required_values > 0
                    )
                )
                .mul(100)
                .fillna(0)
                .round(1)
            )

            progress_display[
                "% Complete"
            ] = progress_display[
                "% Complete"
            ].apply(
                lambda value:
                    "✅ 100% Completed"
                    if value >= 100
                    else f"{value:.1f}%"
            )

        summary_columns = [
            "Process",
            qty_column,
            "Completed",
            "Balance",
            "% Complete",
            "Remarks"
        ]

        summary_columns = [
            column
            for column in summary_columns
            if column
            in progress_display.columns
        ]

        for column in [
            qty_column,
            "Completed",
            "Balance"
        ]:

            if (
                column
                in progress_display.columns
            ):

                progress_display[
                    column
                ] = progress_display[
                    column
                ].apply(format_qty)

        progress_display = (
            progress_display[
                summary_columns
            ]
        )

        styled_progress = (
            progress_display.style.map(
                lambda value:
                    (
                        "background-color:"
                        "#E2F0DD;"
                        "color:#365B32;"
                        "font-weight:bold;"
                    )
                    if (
                        isinstance(
                            value,
                            str
                        )
                        and "100% Completed"
                        in value
                    )
                    else "",
                subset=["% Complete"]
                if (
                    "% Complete"
                    in progress_display.columns
                )
                else None
            )
        )

        st.dataframe(
            styled_progress,
            width="stretch",
            hide_index=True
        )


    # ---------------------------------
    # Select process for source details
    # ---------------------------------

    drill_process = st.selectbox(
        "Select Process",
        [
            "MASTER DESIGN DETAILS",
            "YARN",
            "YD",
            "YD WEAVING",
            "GREIGE CURRENT",
            "GREIGE COMPLETED",
            "FDFP",
            "CUT TO PACK",
        ],
        key="drill_process",
    )

    source_mapping = {
        "YARN": "yarn",
        "YD": "yd",
        "YD WEAVING": "yd_wvg",
        "GREIGE CURRENT":
            "greige_current",
        "GREIGE COMPLETED":
            "greige_completed",
        "FDFP": "fdfp",
    }


    # ---------------------------------
    # Master design details
    # ---------------------------------

    if (
        drill_process
        == "MASTER DESIGN DETAILS"
    ):

        columns = [
            "BUYER NO",
            "ORDER NO",
            "DESIGN NO",
            "DESIGN NAME",
            "PRODUCT",
            "SIZE",
            "COLOUR",
            "PO QTY",
            "PROCESS",
            "CURRENT STATUS",
        ]

        available = [
            column
            for column in columns
            if column
            in drill_master.columns
        ]

        st.dataframe(
            drill_master[
                available
            ],
            width="stretch",
            hide_index=True
        )


    # ---------------------------------
    # Cut-to-pack details
    # ---------------------------------

    elif drill_process == "CUT TO PACK":

        columns = [
            "ORDER NO",
            "DESIGN NO",
            "PRODUCT",
            "SIZE",
            "COLOUR",
            "PO QTY",
            "WH ISSUED QTY",
            "WH BALANCE TO REC",
            "CUTTING QTY",
            "CUTTING BAL",
            "STITCHED QTY",
            "SEW BLANCE QTY",
            "CHECKED QTY",
            "FILLING QTY",
            "FILL BALANCE",
            "PACKED QTY",
            "PACKED BAL QTY",
            "EX FACTORY",
        ]

        available = [
            column
            for column in columns
            if column
            in drill_master.columns
        ]

        st.dataframe(
            drill_master[
                available
            ],
            width="stretch",
            hide_index=True
        )


    # ---------------------------------
    # Source-file process details
    # ---------------------------------

    else:

        source_key = source_mapping[
            drill_process
        ]

        source_df = drill_results[
            source_key
        ]

        if source_df.empty:

            st.info(
                f"{drill_process} information "
                "is not available for this order."
            )

        else:

            visible = [
                column
                for column
                in source_df.columns
                if not str(
                    column
                ).startswith("_")
            ]

            st.dataframe(
                source_df[
                    visible
                ],
                width="stretch",
                hide_index=True
            )
