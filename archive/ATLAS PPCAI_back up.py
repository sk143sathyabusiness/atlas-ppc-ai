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

    return clean_columns(
        pd.read_excel(
            file_path,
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
            sheet_name=3,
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
        source_records["_MATCH_KEY"]
        .replace("", pd.NA)
        .dropna()
        .nunique()
        if (
            not source_records.empty
            and "_MATCH_KEY"
            in source_records.columns
        )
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

    return {
    "Process": process_name,
    "Source SKU": source_sku,
    "Process Qty": required,
    "UOM": uom,
    "Completed": completed,
    "Balance": balance,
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
    greige_records = pd.concat(
        [
            results["greige_current"],
            results["greige_completed"],
        ],
        ignore_index=True,
    )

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
        }
    )

    return pd.DataFrame(rows)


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
# STREAMLIT UI
# =========================================================

st.title(
    "🏭 Atlas PPC AI | Live Order Journey"
)



refresh_col1, refresh_col2 = (
    st.columns([1, 5])
)

with refresh_col1:

    if st.button(
        "🔄 Refresh Data",
        use_container_width=True,
    ):

        st.cache_data.clear()

        st.session_state.order_results = None
        st.session_state.searched_order = ""
        st.session_state.report_error = ""

        st.rerun()


if "order_results" not in st.session_state:
    st.session_state.order_results = None

if "searched_order" not in st.session_state:
    st.session_state.searched_order = ""

if "report_error" not in st.session_state:
    st.session_state.report_error = ""


search_col1, search_col2 = (
    st.columns([4, 1])
)

with search_col1:


    st.subheader("Filters")

    filter_col1, filter_col2 = st.columns(2)

    with filter_col1:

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
                )
            )

        selected_buyers = st.multiselect(
            "Buyer",
            buyers,
            default=["ALL"],
            placeholder="Search Buyer..."
        )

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
                "CUT TO PACK"
            ],
            default=["ALL"],
            placeholder="Search Process..."
        )

    with filter_col2:

        order_column = first_existing_column(
            master_df,
            ["ORDER NO"]
        )

        order_list = ["ALL"]

        if order_column is not None:

            order_list.extend(
                sorted(
                    master_df[order_column]
                    .dropna()
                    .astype(str)
                    .unique()
                )
            )

        selected_orders = st.multiselect(
            "Order Number",
            order_list,
            default=[],
            placeholder="Search Order..."
        )

        delivery_period = st.selectbox(
            "Delivery Schedule",
            [
                "ALL",
                "Previous Week",
                "Current Week",
                "Next Week",
                "Till Booking"
            ]
        )

with search_col2:

    st.write("")
    st.write("")

    run_query = st.button(
        "Run Report",
        use_container_width=True,
        type="primary"
    )

if run_query:

    filtered_master = master_df.copy()

    # --------------------------------
    # Buyer Filter
    # --------------------------------

    if (
        selected_buyers
        and "ALL" not in selected_buyers
    ):

        buyer_column = first_existing_column(
            filtered_master,
            ["BUYER NO", "BUYER"]
        )

        if buyer_column is not None:

            filtered_master = (
                filtered_master[
                    filtered_master[
                        buyer_column
                    ]
                    .astype(str)
                    .isin(
                        selected_buyers
                    )
                ]
            )

    # --------------------------------
    # Order Filter
    # --------------------------------

    if selected_orders:

        filtered_master = (
            filtered_master[
                filtered_master[
                    "ORDER NO"
                ]
                .astype(str)
                .isin(
                    selected_orders
                )
            ]
        )

    if filtered_master.empty:

        st.session_state.report_error = (
            "No matching records found."
        )

        st.session_state.order_results = None

    else:

        order_no = (
            str(
                filtered_master[
                    "ORDER NO"
                ]
                .iloc[0]
            )
        )

        retrieved_results = (
            get_order_status(
                order_no
            )
        )

        st.session_state.order_results = (
            retrieved_results
        )

        st.session_state.searched_order = (
            order_no
        )

        st.session_state.report_error = ""
        # --------------------------------
# Process Filter
# --------------------------------

if (
    selected_processes
    and "ALL" not in selected_processes
):

    process_column = first_existing_column(
        filtered_master,
        ["PROCESS"]
    )

    if process_column is not None:

        process_mask = False

        for process_name in (
            selected_processes
        ):

            process_mask = (
                process_mask
                |
                filtered_master[
                    process_column
                ]
                .fillna("")
                .str.upper()
                .str.contains(
                    process_name,
                    regex=False
                )
            )

        filtered_master = (
            filtered_master[
                process_mask
            ]
        )

    else:

        order_no = selected_orders[0]

        try:

            retrieved_results = get_order_status(
                order_no
            )

            master_result = (
                retrieved_results["master"]
            )

            if master_result.empty:

                st.session_state.report_error = (
                    f"Order {order_no} was not found "
                    "in the Master file."
                )

                st.session_state.order_results = None

            else:

                st.session_state.order_results = (
                    retrieved_results
                )

                st.session_state.searched_order = (
                    order_no
                )

                st.session_state.report_error = ""

        except Exception as error:

            st.session_state.report_error = (
                str(error)
            )

            st.session_state.order_results = None

results = st.session_state.order_results

if results is None:
    st.stop()

master_result = results["master"]

header_data = build_order_header(
    results
)

selected_order_label = (
    st.session_state.searched_order
)

st.success(
    f"Selected Order(s): "
    f"{selected_order_label}. "
    f"{len(master_result)} master rows identified."
)
header_col1, header_col2, header_col3 = (
        st.columns(3)
    )
header_col1.metric(
        "Buyer",
        header_data.get(
            "buyer_no",
            "Not Available",
        ),
    )

header_col2.metric(
        "Order Number",
        header_data.get(
            "order_no",
            "Not Available",
        ),
    )

header_col3.metric(
        "Master SKUs",
        header_data.get(
            "master_sku",
            0,
        ),
    )


header_col4, header_col5, header_col6 = (
        st.columns(3)
    )

header_col4.metric(
        "Order Qty",
        format_qty(
            header_data.get(
                "order_qty"
            )
        ),
    )

header_col5.metric(
        "PP Meeting Date",
        format_date(
            header_data.get(
                "pp_date"
            )
        ),
    )

header_col6.metric(
        "Ex-Factory Date",
        format_date(
            header_data.get(
                "ex_factory"
            )
        ),
    )

report_view = st.radio(
        "Select Report View",
        [
            "SUMMARY",
            "TNA",
            "DRILL DOWN",
        ],
        horizontal=True,
        key="report_view",
    )

if report_view == "SUMMARY":

        st.subheader(
            "Process-wise Summary"
        )

        summary_df = (
            build_process_summary(
                results
            )
        )

        if summary_df.empty:

            st.info(
                "Summary information is "
                "not available for this order."
            )

        else:

            display_summary = (
                summary_df.copy()
            )

            for column in [
                "Master Qty",
                "Process Qty",
                "Completed",
                "Balance",
            ]:

                if column in (
                    display_summary.columns
                ):

                    display_summary[column] = (
                        display_summary[column]
                        .apply(format_qty)
                    )

            st.dataframe(
                display_summary,
                use_container_width=True,
                hide_index=True,
            )


        st.subheader(
            "Master Cut-to-Pack Details"
        )

        cut_to_pack_columns = [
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

        available_columns = [
            column
            for column in cut_to_pack_columns
            if column in master_result.columns
        ]

        st.dataframe(
            master_result[
                available_columns
            ],
            use_container_width=True,
            hide_index=True,
        )


elif report_view == "TNA":

        st.subheader(
            "Commitment vs Actual | TNA"
        )

        st.info(
            "TNA calculation is the next "
            "controlled development step."
        )


elif report_view == "DRILL DOWN":

        st.subheader(
            "Process Drill-Down"
        )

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

        if (
            drill_process
            == "MASTER DESIGN DETAILS"
        ):

            display_columns = [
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

            available_columns = [
                column
                for column in display_columns
                if column in master_result.columns
            ]

            st.dataframe(
                master_result[
                    available_columns
                ],
                use_container_width=True,
                hide_index=True,
            )

        elif drill_process == "CUT TO PACK":

            display_columns = [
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

            available_columns = [
                column
                for column in display_columns
                if column in master_result.columns
            ]

            st.dataframe(
                master_result[
                    available_columns
                ],
                use_container_width=True,
                hide_index=True,
            )

        else:

            source_key = source_mapping[
                drill_process
            ]

            source_df = results[
                source_key
            ]

            if source_df.empty:

                st.info(
                    f"{drill_process} information "
                    "is not available for this order."
                )

            else:

                visible_columns = [
                    column
                    for column in source_df.columns
                    if not str(
                        column
                    ).startswith("_")
                ]

                st.dataframe(
                    source_df[
                        visible_columns
                    ],
                    use_container_width=True,
                    hide_index=True,
                )
