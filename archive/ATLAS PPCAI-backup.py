import os
import re
import unicodedata
from pathlib import Path

import pandas as pd
import streamlit as st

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
# CONFIGURATION
# =========================================================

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
            break

    workbook.close()

    if master_sheet is None:
        raise ValueError(
            "No master data sheet with ORDER NO, PO QTY, "
            "EX FACTORY, and PROCESS columns was found in "
            "OVER ALL MEETING FILE.xlsx."
        )

    return clean_columns(
        pd.read_excel(
            file_path,
            sheet_name=master_sheet,
            header=1
        )
    )


@st.cache_data
def load_yd_file():

    file_path = os.path.join(
        DATA_FOLDER,
        "YD fabrics status.xlsx"
    )

    sheets = {}

    sheets["YD"] = clean_columns(
        pd.read_excel(
            file_path,
            sheet_name="YD",
            header=1
        )
    )

    sheets["YD-Wvg"] = clean_columns(
        pd.read_excel(
            file_path,
            sheet_name="YD-Wvg ",
            header=1
        )
    )

    sheets["Yarn"] = clean_columns(
        pd.read_excel(
            file_path,
            sheet_name="Yarn",
            header=0
        )
    )

    return sheets


@st.cache_data
def load_greige_file():

    file_path = os.path.join(
        DATA_FOLDER,
        "GREIGE FABRIC STATUS.xlsx"
    )

    sheets = {}

    sheets["CURRENT ORDERS"] = (
        clean_columns(
            pd.read_excel(
                file_path,
                sheet_name="CURRENT ORDERS",
                header=4
            )
        )
    )

    sheets["COMPLETED"] = (
        clean_columns(
            pd.read_excel(
                file_path,
                sheet_name="COMPLETED",
                header=0
            )
        )
    )

    return sheets


@st.cache_data
def load_fdfp_file():

    file_path = os.path.join(
        DATA_FOLDER,
        "FDFP STATUS.xlsx"
    )

    return clean_columns(
        pd.read_excel(
            file_path,
            sheet_name="FDFP",
            header=0
        )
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

fdfp_df = load_fdfp_file()


# =========================================================
# CREATE MATCH KEYS
# =========================================================

master_df = create_match_key(
    master_df,
    order_columns=[
        "ORDER NO",
    ],
    design_columns=[
        "DESIGN NO",
    ],
    product_columns=[
        "PRODUCT",
    ],
    size_columns=[
        "SIZE",
    ],
    colour_columns=[
        "COLOUR",
    ],
)


yarn_df = create_match_key(
    yarn_df,
    order_columns=[
        "Order No",
        "Order no",
        "ORDER NO",
    ],
    design_columns=[
        "Design No",
        "Design no",
        "DESIGN NO",
    ],
    product_columns=[
        "Product",
        "Description",
        "Details",
    ],
    size_columns=[
        "Size",
    ],
    colour_columns=[
        "Colour",
        "Color",
    ],
)


yd_df = create_match_key(
    yd_df,
    order_columns=[
        "Order no",
        "Order No",
    ],
    design_columns=[
        "Design no",
        "Design No",
        "Card No",
    ],
    product_columns=[
        "Product",
    ],
    size_columns=[
        "Size",
    ],
    colour_columns=[
        "Colour",
        "Color",
    ],
)


yd_wvg_df = create_match_key(
    yd_wvg_df,
    order_columns=[
        "Order No",
        "Order no",
    ],
    design_columns=[
        "Design no",
        "Design No",
    ],
    product_columns=[
        "Product",
        "Design name",
    ],
    size_columns=[
        "Size",
        "Width",
    ],
    colour_columns=[
        "Colour",
        "Color",
    ],
)


greige_current_df = create_match_key(
    greige_sheets["CURRENT ORDERS"],
    order_columns=[
        "Work order number",
        "Order No",
        "Order no",
    ],
    design_columns=[
        "Design No",
        "Design no",
    ],
    product_columns=[
        "Product",
        "Quality",
    ],
    size_columns=[
        "Fab Size",
        "Size",
    ],
    colour_columns=[
        "Colour",
        "Color",
    ],
)


greige_completed_df = create_match_key(
    greige_sheets["COMPLETED"],
    order_columns=[
        "Work order number",
        "Order No",
        "Order no",
    ],
    design_columns=[
        "Design No",
        "Design no",
    ],
    product_columns=[
        "Product",
        "Quality",
    ],
    size_columns=[
        "Fab Size",
        "Size",
    ],
    colour_columns=[
        "Colour",
        "Color",
    ],
)


fdfp_df = create_match_key(
    fdfp_df,
    order_columns=[
        "PO NO",
        "Order No",
        "Order no",
    ],
    design_columns=[
        "DESIGN NO",
        "DESIGN NO.",
        "Design No",
    ],
    product_columns=[
        "PRODUCT",
        "Product",
    ],
    size_columns=[
        "SIZE",
        "Size",
    ],
    colour_columns=[
        "FABRIC DYEING COLOR",
        "FABRIC PRINT COLOR",
        "COLOUR",
        "Colour",
    ],
)


# =========================================================
# ADD MASTER PROCESS FLAGS
# =========================================================

process_column = find_column(
    master_df,
    ["PROCESS"]
)

if process_column is None:
    raise KeyError(
        "PROCESS column was not found "
        "in the Master file."
    )


master_df["_PROCESS_LIST"] = (
    master_df[process_column]
    .apply(classify_master_processes)
)


for process_name in PROCESS_OPTIONS:

    if process_name == "OVERALL":
        continue

    flag_column = process_flag_name(
        process_name
    )

    master_df[flag_column] = (
        master_df["_PROCESS_LIST"]
        .apply(
            lambda values:
            process_name in values
        )
    )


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

    # CURRENT STATUS must not appear
    # against Yarn, YD, Weaving, Greige,
    # FDFP, Washing/Sanfo, or Other Process.
    # It will be assigned separately only
    # to the derived CUT TO PACK row.
    remarks = ""

    return {
        "Process": process_name,
        "Source SKU": display_source_sku,
        "Process Qty": display_required,
        "UOM": uom,
        "Completed": display_completed,
        "Balance": display_balance,
        "Remarks": remarks,
    }

def build_process_summary(results):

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
                "QNTY IN MTRS",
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
            "Received date",
            "Inspection cleared"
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

    filtered = master_df.copy()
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
        ].copy()

    if selected_processes and "ALL" not in selected_processes:
        process_mask = pd.Series(
            False,
            index=filtered.index,
        )
        for process_name in selected_processes:
            flag_column = process_flag_name(process_name)
            if flag_column in filtered.columns:
                process_mask |= filtered[flag_column].fillna(False)
        filtered = filtered[process_mask].copy()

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
        ].copy()

    return filtered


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

    month_source = master_df.copy()
    if selected_buyers and "ALL" not in selected_buyers:
        if buyer_column is not None:
            month_source = month_source[
                month_source[buyer_column]
                .astype(str)
                .isin(selected_buyers)
            ].copy()

    if selected_processes and "ALL" not in selected_processes:
        process_mask = pd.Series(
            False,
            index=month_source.index,
        )
        for process_name in selected_processes:
            flag_column = process_flag_name(process_name)
            if flag_column in month_source.columns:
                process_mask |= month_source[flag_column].fillna(False)
        month_source = month_source[process_mask].copy()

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
    "Completed": "#2E7D32",
    "Previous stage complete, current stage pending": "#A5D6A7",
    "WH received, cutting pending": "#A5D6A7",
    "WH received, earlier stages pending": "#1976D2",
    "Delayed, yet to receive": "#D32F2F",
    "On track, yet to receive": "#FBC02D",
    "Delivery date unavailable": "#9E9E9E",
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
    "Fabric washing completed": "#2E7D32",
    "Weaving complete, awaiting fabric washing": "#A5D6A7",
    "Yet to receive, on track": "#FBC02D",
    "Yet to receive, delayed": "#D32F2F",
    "Delivery date unavailable": "#9E9E9E",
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
    st.title("Cut to Pack")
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
    kpi1, kpi2, kpi3 = st.columns(3)
    kpi1.metric("Orders", order_count)
    kpi2.metric("SKUs", sku_count)
    kpi3.metric("Order Qty", format_qty(order_qty))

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

    st.title("Process Dashboard")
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
            "Balance to ship by EX FACTORY date: red = delayed, "
            "yellow = due within 14 days, green = later. "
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
                                            "#D32F2F",
                                            "#FBC02D",
                                            "#388E3C",
                                            "#9E9E9E",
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
                                "color": "#4527A0",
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
                                "range": ["#1976D2", "#F57C00"],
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

def render_tna_dashboard_page():

    st.title("TNA Dashboard")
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

    kpi1, kpi2, kpi3 = st.columns(3)
    kpi1.metric(
        "Delayed Orders",
        len(delayed_order_keys)
    )
    kpi2.metric(
        "Delayed Process Rows",
        len(delayed)
    )
    kpi3.metric(
        "Delayed Order Qty",
        format_qty(delayed_order_qty)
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
        "green = on time, red = delayed."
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
            st.metric("OTD", f"{otd_percentage:.1f}%")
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
                                "range": ["#2E7D32", "#D32F2F"],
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
                        "range": ["#2E7D32", "#D32F2F"],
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
                            "#2E7D32",
                            "#FBC02D",
                            "#D32F2F",
                            "#9E9E9E",
                            "#A5D6A7",
                            "#FBC02D",
                            "#D32F2F",
                            "#9E9E9E",
                            "#607D8B",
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


def render_yd_dashboard_page():
    st.title("YD Dashboard")
    st.caption(
        "Yarn-dyeing status for Kgs rows only. Balance is shown in Kgs."
    )
    today = pd.Timestamp.today().normalize()
    st.caption(
        f"Status as of {today:%d %b %Y}: pending rows due today or earlier "
        "are delayed."
    )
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

    filters = st.columns(3)
    buyers = _dashboard_filter_values(source, "Buyer")
    units = _dashboard_filter_values(source, "Dyed By")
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
    selected_status = filters[2].multiselect(
        "Status",
        ["ALL", "Completed", "Delayed", "On track", "No commitment date"],
        default=["ALL"],
        key="yd_dashboard_status",
    )

    source = _filter_source_column(source, "Buyer", selected_buyers)
    source = _filter_source_column(source, "Dyed By", selected_units)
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

    delayed = source[source["_STATUS"] == "Delayed"]
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Order / Colour Rows", f"{len(source):,}")
    k2.metric(
        "Orders",
        f"{source['Order no'].nunique():,}"
        if "Order no" in source.columns else "—",
    )
    k3.metric("Dyeing Units", f"{source['Dyed By'].nunique():,}")
    k4.metric("Delayed Rows", f"{len(delayed):,}")
    k5.metric(
        "Process Balance (Kgs)",
        f"{source['_PROCESS_BALANCE_QTY'].sum():,.2f}",
    )
    dyed_by = (
        source["Dyed By"]
        .fillna("")
        .astype(str)
        .str.strip()
        .str.casefold()
    )
    unit_balance_kpis = st.columns(3)
    unit_balance_kpis[0].metric(
        "APM Balance (Kgs)",
        f"{source.loc[dyed_by.eq('apm'), '_PROCESS_BALANCE_QTY'].sum():,.2f}",
    )
    unit_balance_kpis[1].metric(
        "Yet to Plan Balance (Kgs)",
        f"{source.loc[dyed_by.eq(''), '_PROCESS_BALANCE_QTY'].sum():,.2f}",
    )
    unit_balance_kpis[2].metric(
        "OSD Balance (Kgs)",
        f"{source.loc[~dyed_by.isin(['apm', '']), '_PROCESS_BALANCE_QTY'].sum():,.2f}",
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
    period_view = st.radio(
        "Time view",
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
            balance_source["_COMMIT_MONTH"].unique(),
            reverse=True,
        )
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

    with monthly_column:
        st.subheader("Dyeing Balance by Month / Week (Kgs)")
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
                    "mark": {"type": "bar"},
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
                                    "#D32F2F",
                                    "#FBC02D",
                                    "#1976D2",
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

    with location_column:
        st.subheader("Location-wise Dyeing Balance (Kgs)")
        if balance_source.empty:
            st.info(
                "No backlog or remaining Kgs balance with a PP meeting "
                "commitment date is available for this selection."
            )
        else:
            location_order = (
                balance_source.groupby(
                    "Dyed By",
                    dropna=False,
                )["_BALANCE_QTY"]
                .sum()
                .sort_values(ascending=False)
                .index.fillna("Not assigned")
                .tolist()
            )
            location_chart = (
                balance_source.groupby(
                    ["Dyed By", "_REPORT_SERIES"],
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
                        "Dyed By": "Location",
                        "_REPORT_SERIES": "Balance Type",
                    }
                )
            )
            location_chart["Location"] = location_chart["Location"].fillna(
                "Not assigned"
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
                                    "Backlog Balance",
                                    "Remaining Balance",
                                    "Yarn Yet to Receive",
                                ],
                                "range": [
                                    "#D32F2F",
                                    "#FBC02D",
                                    "#1976D2",
                                ],
                            },
                            "legend": {"title": "Dyeing balance"},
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
                    "height": 270,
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
    sku_balance_source = (
        source.loc[
            (source["_PROCESS_BALANCE_QTY"] > 0)
            & source["_MATCH_KEY"].fillna("").astype(str).ne("")
        ]
        .groupby("_MATCH_KEY", as_index=False, dropna=False)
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
    sku_range_counts = (
        sku_balance_source.dropna(subset=["_BALANCE_RANGE"])
        .groupby("_BALANCE_RANGE", observed=False)["_MATCH_KEY"]
        .nunique()
        .reindex(sku_balance_ranges, fill_value=0)
        .rename("SKU Count")
        .rename_axis("Process Balance Range (Kgs)")
        .reset_index()
    )
    st.subheader("Process Balance by SKU Range (Kgs)")
    st.vega_lite_chart(
        sku_range_counts,
        {
            "mark": {"type": "bar", "color": "#1976D2"},
            "encoding": {
                "x": {
                    "field": "Process Balance Range (Kgs)",
                    "type": "ordinal",
                    "sort": sku_balance_ranges,
                    "axis": {"labelAngle": -35, "title": None},
                },
                "y": {
                    "field": "SKU Count",
                    "type": "quantitative",
                    "title": "Number of SKUs",
                },
                "tooltip": [
                    {
                        "field": "Process Balance Range (Kgs)",
                        "type": "ordinal",
                    },
                    {"field": "SKU Count", "type": "quantitative"},
                ],
            },
            "width": "container",
            "height": 250,
        },
        key="yd_dashboard_sku_balance_ranges",
    )

    st.subheader("Dyeing Unit Summary")
    unit_summary = (
        source.groupby("Dyed By", dropna=False)
        .agg(
            Orders=("Order no", "nunique"),
            **{
                "Received Qty (Kgs)": ("_RECEIVED_QTY", "sum"),
                "Process Balance (Kgs)": ("_PROCESS_BALANCE_QTY", "sum"),
                "Delayed Rows": (
                    "_STATUS",
                    lambda values: int(values.eq("Delayed").sum()),
                ),
            }
        )
        .reset_index()
        .rename(columns={"Dyed By": "Dyeing Unit"})
    )
    st.dataframe(unit_summary, width="stretch", hide_index=True, height=220)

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
    st.dataframe(detail, width="stretch", hide_index=True, height=260)


def render_yd_wvg_dashboard_page():
    st.title("YD Weaving Dashboard")
    st.caption(
        "Weaving and fabric-washing status from the YD-Wvg source sheet. "
        "Quantity summaries stay separated by UOM."
    )
    source = yd_wvg_df.copy()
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

    complete_count = source["_STATUS"].eq("Completed").sum()
    awaiting_count = source["_STATUS"].eq(
        "Weaving complete — awaiting process"
    ).sum()
    delayed_count = source["_STATUS"].eq("Yet to receive — delayed").sum()
    k1, k2, k3, k4 = st.columns(4)
    k1.metric(
        "Orders",
        f"{source['Order No'].nunique():,}"
        if "Order No" in source.columns else "—",
    )
    k2.metric("Fabric Washing Completed", f"{complete_count:,}")
    k3.metric("Woven Complete / Awaiting Process", f"{awaiting_count:,}")
    k4.metric("Delayed Yet to Receive", f"{delayed_count:,}")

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
    source["_PRODUCT_CATEGORY"] = "Others"
    source.loc[is_terry, "_PRODUCT_CATEGORY"] = "Terry"
    source.loc[is_jacquard, "_PRODUCT_CATEGORY"] = "Jacquard"
    source.loc[is_mat, "_PRODUCT_CATEGORY"] = "Mat"

    valid_sku = (
        source["_MATCH_KEY"].fillna("").astype(str).str.strip().ne("")
        if "_MATCH_KEY" in source.columns
        else pd.Series(False, index=source.index)
    )
    source["_SKU_KEY"] = source["_MATCH_KEY"].fillna("").astype(str).str.strip()
    sku_keys = source.loc[valid_sku, "_SKU_KEY"]
    is_seer_sucker = category_text.str.contains(
        r"seer\s*sucker",
        regex=True,
        na=False,
    )
    sku_metrics = [
        ("SKUs", sku_keys.nunique()),
        (
            "Seer Sucker SKUs",
            source.loc[
                valid_sku & is_seer_sucker,
                "_SKU_KEY",
            ].nunique(),
        ),
        (
            "Jacquard SKUs",
            source.loc[
                valid_sku & source["_PRODUCT_CATEGORY"].eq("Jacquard"),
                "_SKU_KEY",
            ].nunique(),
        ),
        (
            "Mat SKUs",
            source.loc[
                valid_sku & source["_PRODUCT_CATEGORY"].eq("Mat"),
                "_SKU_KEY",
            ].nunique(),
        ),
    ]
    st.subheader("SKU Summary")
    sku_columns = st.columns(len(sku_metrics))
    for column, (label, value) in zip(sku_columns, sku_metrics):
        column.metric(label, f"{value:,}")

    normalized_uom = (
        source["UOM"].fillna("").astype(str).str.strip().str.casefold()
    )
    st.subheader("Overall Weaving Balance")
    for unit_key, unit_label in [("mtrs", "Mtrs"), ("pcs", "Pcs")]:
        st.markdown(f"**Balance {unit_label}**")
        unit_mask = normalized_uom.eq(unit_key)
        category_columns = st.columns(4)
        for column, category in zip(
            category_columns,
            ["Jacquard", "Mat", "Terry", "Others"],
        ):
            balance = source.loc[
                unit_mask & source["_PRODUCT_CATEGORY"].eq(category),
                "_WVG_BALANCE",
            ].sum()
            column.metric(
                f"{category} Balance ({unit_label})",
                f"{balance:,.0f}",
            )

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
            "Order / design details",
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
                [("_WVG_BALANCE", "Balance to Weave", "#D32F2F")],
            )
        elif report_type == "Ex-factory balance":
            render_period_report(
                report_source,
                "_DELIVERY_DATE",
                "Weaving Balance by Ex-Factory Date",
                f"yd_wvg_exfactory_{report_uom_key}",
                [("_WVG_BALANCE", "Balance to Weave", "#D32F2F")],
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
                    ("_WARPING_BALANCE_QTY", "Warping Balance", "#D32F2F"),
                    ("_WARPING_COMPLETED_QTY", "Completed", "#2E7D32"),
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
    else:
        display_columns = [
            column
            for column in [
                "Buyer ", "Order No", "Design no", "Design name",
                "Count / Construction", "Order Qty", "UOM", "Controller",
                "Warping Plan", "Weaving unit", "Warping status",
                "Weaving status", "Wvg received qty", "balance",
                "Process", "Process issued", "Process recd", "Process WIP",
                "EX FACTORY", "Ageing", "Process Status",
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
            "Dashboard Status Qty",
            source["_STATUS_QTY"].to_numpy(),
        )
        st.dataframe(
            detail,
            width="stretch",
            hide_index=True,
            height=360,
        )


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
        pd.to_datetime(working[ex_factory_column], errors="coerce")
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


def _answer_structured_ppc_question(user_question, dataframes):
    question = user_question.strip()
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
        and re.search(r"\b(delay(?:ed)?|overdue|late)\b", question, re.I)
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
        display_columns = []
        if buyer_column is not None:
            display_columns.append(buyer_column)
        display_columns.append(order_column)
        delayed_orders = delayed[display_columns].drop_duplicates()
        buyer_and_order_count = len(delayed_orders)
        order_count = delayed_orders[order_column].nunique()
        record_limit = 50
        answer = (
            f"{order_count} delayed YD order(s) across {buyer_and_order_count} "
            f"buyer/order pair(s), as of {today:%d %b %Y}. "
            "This uses the dashboard rule: Kgs rows with more than 5% balance "
            "and commitment due today or earlier.\n\n"
            + delayed_orders.head(record_limit).to_string(index=False)
        )
        if len(delayed_orders) > record_limit:
            answer += (
                f"\n\nShowing the first {record_limit} of "
                f"{buyer_and_order_count} buyer/order pairs."
            )
        return answer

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
def _build_ppc_vector_index(dataframes):
    import faiss
    from sentence_transformers import SentenceTransformer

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

    embedder = SentenceTransformer(PPC_EMBEDDING_MODEL)
    vectors = embedder.encode(
        documents,
        batch_size=64,
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    vectors = vectors.astype("float32", copy=False)
    vector_index = faiss.IndexFlatIP(vectors.shape[1])
    vector_index.add(vectors)
    return {
        "embedder": embedder,
        "index": vector_index,
        "documents": documents,
        "metadata": metadata,
        "identifier_lookup": identifier_lookup,
    }


def _retrieve_ppc_context(user_question, dataframes):
    rag_index = _build_ppc_vector_index(dataframes)
    query_vector = rag_index["embedder"].encode(
        [user_question],
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=False,
    ).astype("float32", copy=False)
    hit_count = min(PPC_RAG_TOP_K, rag_index["index"].ntotal)
    scores, indices = rag_index["index"].search(query_vector, hit_count)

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

    if not unique_exact_matches:
        for score, document_index in zip(scores[0], indices[0]):
            if document_index < 0 or document_index in seen:
                continue
            candidates.append((int(document_index), f"semantic similarity {score:.3f}"))
            seen.add(int(document_index))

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
    return "\n".join(context_parts)


def ask_ppc_ai(
    user_question,
    order_summary_df,
    summary_df=None,
    tna_df=None,
    dataframes=None,
):

    try:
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
when the retrieved evidence is incomplete.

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

        return str(
            response.content
            if hasattr(
                response,
                "content"
            )
            else response
        )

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


def render_chatbot_corner():
    if "ppc_chat_history" not in st.session_state:
        st.session_state.ppc_chat_history = []

    with st.popover(
        "Atlas PPC Assistant",
        icon="💬",
        type="primary",
        width=420,
    ):
        st.caption("Ask about buyers, orders, delivery, delays, and processes.")

        with st.container(height=390):
            for message in st.session_state.ppc_chat_history:
                with st.chat_message(message["role"]):
                    st.write(message["content"])

        with st.form("ppc_chat_form", clear_on_submit=True):
            user_question = st.text_input(
                "Question",
                placeholder="Ask about delays, buyers, orders, risks...",
                label_visibility="collapsed",
            )
            submitted = st.form_submit_button(
                "Send",
                type="primary",
                width="stretch",
            )

        if submitted and user_question.strip():
            question = user_question.strip()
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
            with st.spinner("Searching PPC records..."):
                answer = _answer_structured_ppc_question(
                    question,
                    ppc_chat_dataframes,
                )
                if answer is None:
                    chat_results = get_results_for_master_subset(master_df)
                    process_summary_df = build_process_summary(chat_results)
                    design_tna_df = build_design_tna(chat_results)
                    ppc_chat_dataframes["MASTER ORDER SUMMARY"] = (
                        _build_full_master_order_summary(master_df)
                    )
                    answer = ask_ppc_ai(
                        user_question=question,
                        order_summary_df=ppc_chat_dataframes[
                            "MASTER ORDER SUMMARY"
                        ],
                        summary_df=process_summary_df,
                        tna_df=design_tna_df,
                        dataframes=ppc_chat_dataframes,
                    )
            st.session_state.ppc_chat_history.append(
                {"role": "assistant", "content": answer}
            )
            with st.chat_message("user"):
                st.write(question)
            with st.chat_message("assistant"):
                st.write(answer)


# =========================================================
# STREAMLIT UI
# =========================================================

# =========================================================
# APPLICATION STYLING
# =========================================================

st.markdown(
    """
    <style>

    div[data-testid="stPopover"] {
        position: fixed;
        left: auto;
        right: 1.25rem;
        bottom: 1.25rem;
        z-index: 1000;
        width: max-content;
        max-width: calc(100vw - 2.5rem);
    }

    div[data-testid="stPopover"] > button {
        width: auto;
        border-radius: 999px;
        box-shadow: 0 4px 14px rgba(27, 39, 70, 0.22);
    }

    div[data-testid="stPopoverBody"] {
        max-height: min(72vh, 620px);
        overflow-y: auto;
    }

    .stApp {
        background-color: #F7F8FA;
    }

    [data-testid="stMain"] {
        overflow-y: auto !important;
        overflow-x: hidden;
        scrollbar-gutter: stable;
        scrollbar-color: #9AA4B2 #E9EDF2;
        scrollbar-width: auto;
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
        padding: 0.55rem 0.7rem;
    }

    div.stButton > button {
        min-height: 2.15rem;
        padding: 0.35rem 0.7rem;
        font-size: 0.84rem;
    }

    /* Sidebar styling */
    [data-testid="stSidebar"] {
        background-color: #FFF8D6;
        border-right: 2px solid #E6B800;
    }

    [data-testid="stSidebar"] > div:first-child {
        padding-top: 1rem;
    }

    /* Sidebar headings */
    [data-testid="stSidebar"] h1,
    [data-testid="stSidebar"] h2,
    [data-testid="stSidebar"] h3 {
        color: #202020;
    }

    /* Primary buttons */
    div.stButton > button[kind="primary"] {
        background-color: #E6B800;
        color: #111111;
        border: 1px solid #C99F00;
        font-weight: 700;
        border-radius: 7px;
    }

    div.stButton > button[kind="primary"]:hover {
        background-color: #F2C300;
        color: #000000;
        border-color: #B58E00;
    }

    </style>
    """,
    unsafe_allow_html=True,
)

render_chatbot_corner()


# =========================================================
# YELLOW APPLICATION HEADER
# =========================================================

header_col1, header_col2 = st.columns(
    [1, 8]
)

with header_col1:

    logo_file = os.path.join(
        os.path.dirname(__file__),
        "atlas_logo.jpg"
    )

    st.image(
        logo_file,
        width=90
    )

with header_col2:

    st.markdown(
        """
        <div style="
            background:#FFD84D;
            border:1px solid #D4AD00;
            border-radius:8px;
            padding:8px 12px;
        ">
            <h1 style="
                margin:0;
                color:black;
                font-size:24px;
            ">
                ATLAS PPC AI
            </h1>
        </div>
        """,
        unsafe_allow_html=True
    )

st.caption(
    "Live Order Journey and PPC Control Tower"
)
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
    filtered = source_df.copy()

    buyer_column = first_existing_column(filtered, ["BUYER NO", "BUYER"])
    order_column = first_existing_column(filtered, ["ORDER NO"])

    if selected_buyers and "ALL" not in selected_buyers:
        if buyer_column is None:
            return filtered.iloc[0:0].copy()
        filtered = filtered[
            filtered[buyer_column].astype(str).isin(selected_buyers)
        ].copy()

    if selected_orders and "ALL" not in selected_orders:
        if order_column is None:
            return filtered.iloc[0:0].copy()
        selected_order_keys = {
            normalize_order_number(value)
            for value in selected_orders
        }
        filtered = filtered[
            filtered["_ORDER_KEY"].isin(selected_order_keys)
        ].copy()

    if selected_processes and "ALL" not in selected_processes:
        process_mask = pd.Series(False, index=filtered.index)
        for process_name in selected_processes:
            flag_column = process_flag_name(process_name)
            if flag_column in filtered.columns:
                process_mask = process_mask | filtered[flag_column].fillna(False)
        filtered = filtered[process_mask].copy()

    return apply_delivery_filter(filtered, delivery_period)


# =========================================================
# SESSION STATE
# =========================================================

for key, default in {
    "report_results": None,
    "filtered_master": None,
    "report_error": "",
    "report_label": "",
    "active_page": "REPORT",
}.items():

    if key not in st.session_state:
        st.session_state[key] = default


# =========================================================
# LEFT SIDEBAR
# =========================================================

with st.sidebar:

    st.markdown(
        """
        <div style="
            background-color:#FFD84D;
            border:1px solid #D4AD00;
            border-radius:8px;
            padding:12px;
            margin-bottom:14px;
            text-align:center;
        ">
            <div style="
                font-size:20px;
                font-weight:800;
                color:#171717;
            ">
                REPORT FILTERS
            </div>
        </div>
        """,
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

    if st.button(
        "📊 Process Dashboard",
        width="stretch",
        key="process_dashboard_page_button",
    ):
        st.session_state.active_page = "PROCESS_DASHBOARD"

    if st.button(
        "🧶 YD Dashboard",
        width="stretch",
        key="yd_dashboard_page_button",
    ):
        st.session_state.active_page = "YD_DASHBOARD"

    if st.button(
        "🧵 YD Weaving Dashboard",
        width="stretch",
        key="yd_wvg_dashboard_page_button",
    ):
        st.session_state.active_page = "YD_WVG_DASHBOARD"

    if st.button(
        "✂️ Cut to Pack",
        width="stretch",
        key="cut_to_pack_dashboard_page_button",
    ):
        st.session_state.active_page = "CUT_TO_PACK_DASHBOARD"

    if st.button(
        "📅 TNA Dashboard",
        width="stretch",
        key="tna_dashboard_page_button",
    ):
        st.session_state.active_page = "TNA_DASHBOARD"


    st.divider()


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

    filtered_orders_df = (
        master_df.copy()
    )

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
            .copy()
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
            .copy()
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

if st.session_state.active_page == "YD_WVG_DASHBOARD":
    render_yd_wvg_dashboard_page()
    st.stop()

if st.session_state.active_page == "CUT_TO_PACK_DASHBOARD":
    render_cut_to_pack_dashboard_page()
    st.stop()

if st.session_state.active_page == "TNA_DASHBOARD":
    render_tna_dashboard_page()
    st.stop()

if st.session_state.report_error:
    st.error(st.session_state.report_error)
# =========================================================
# MAIN REPORT AREA
# =========================================================

st.markdown(
    """
    <div style="
        display:flex;
        align-items:center;
        justify-content:space-between;
        margin-top:4px;
        margin-bottom:8px;
    ">
        <div style="
            font-size:22px;
            font-weight:750;
            color:#242424;
        ">
            Report View
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)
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

report_view = st.radio(
    "Select Report View",
    ["SUMMARY", "TNA", "DRILL DOWN"],
    horizontal=True,
    key="report_view",
)
if report_view == "SUMMARY":
    st.subheader("Process-wise Summary")
    summary_df = build_process_summary(results)
    display_summary = summary_df.copy()
    for column in ["Master Qty", "Process Qty", "Qty", "Completed", "Balance"]:
        if column in display_summary.columns:
            display_summary[column] = display_summary[column].apply(format_qty)
    st.dataframe(display_summary,width="stretch",hide_index=True)

    if unique_order_count > 1:
        st.subheader("Matching Orders")
    display_orders = order_summary.copy()
    display_orders["Order Qty"] = display_orders["Order Qty"].apply(format_qty)
    display_orders["Ex-Factory"] = display_orders["Ex-Factory"].apply(format_date)

    st.dataframe(
        display_orders,
        width="stretch",
        hide_index=True
    )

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
                        "#C6EFCE;"
                        "color:#006100;"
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
                        "#FFC7CE;"
                        "color:#9C0006;"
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
                        "#FFEB9C;"
                        "color:#9C6500;"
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
                            "#C6EFCE;"
                            "color:#006100;"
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
                            "#FFC7CE;"
                            "color:#9C0006;"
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
                            "#FFEB9C;"
                            "color:#9C6500;"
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
                        "#C6EFCE;"
                        "color:#006100;"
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
