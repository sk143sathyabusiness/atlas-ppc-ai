"""Load the factory Excel workbooks into Supabase.

Usage (from backend/):
    python scripts/ingest_excel.py ../data
    python scripts/ingest_excel.py ../data --only master
    python scripts/ingest_excel.py ../data --dry-run

Each detected workbook replaces the previous rows for its source, so running
this after the morning export is safe and idempotent.
"""

import argparse
import csv
import sys
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_ROOT))

from src import settings  # noqa: E402
from src.services import ingest  # noqa: E402


def _rows_from_csv(path: Path) -> tuple[list[Any], list[tuple[Any, ...]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        rows = [tuple(row) for row in reader]
    if not rows:
        return [], []
    return list(rows[0]), rows[1:]


def _load_csv(path: Path, source: str, replace: bool) -> dict[str, Any]:
    header, rows = _rows_from_csv(path)
    return ingest.ingest_rows(
        header, rows, file_name=path.name, source=source, replace=replace
    )


def _load_xlsx(
    path: Path,
    source: str,
    *,
    sheet: str | None = None,
    header_row: int | None = None,
    replace: bool = True,
) -> dict[str, Any]:
    return ingest.ingest_workbook(
        path.read_bytes(),
        file_name=path.name,
        source=source,
        sheet=sheet,
        header_row=header_row,
        replace=replace,
    )


def load_workbook(path: Path) -> list[dict[str, Any]]:
    name = path.name.lower()
    suffix = path.suffix.lower()
    results: list[dict[str, Any]] = []

    def load(source: str, **kwargs: Any) -> None:
        if suffix == ".csv":
            results.append(_load_csv(path, source, kwargs.pop("replace", True)))
        else:
            results.append(_load_xlsx(path, source, **kwargs))

    if "factory" in name and "plan" in name:
        load("FACTORY_PLAN")
    elif "over all" in name or "overall" in name or "meeting" in name:
        load("master")
    elif "yd" in name and "fabric" in name:
        load("YD")
    elif "greige" in name or "grey" in name:
        load("GREIGE")
        load("GREIGE", sheet="COMPLETED", header_row=1, replace=False)
    elif "fdfp" in name:
        load("FDFP")
    elif "jcr" in name or "planning" in name:
        print(f"  skip {path.name}: planning file is not stored in fact tables")
    else:
        print(f"  skip {path.name}: unrecognised workbook name")
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "folder",
        nargs="?",
        default=str(BACKEND_ROOT.parent / "data"),
        help="Folder containing the Excel workbooks (default: ../data)",
    )
    parser.add_argument(
        "--only",
        choices=["master", "YARN", "YD", "YD_WVG", "GREIGE", "FDFP", "FACTORY_PLAN"],
        help="Load a single source from every workbook in the folder",
    )
    parser.add_argument("--dry-run", action="store_true", help="List files only")
    args = parser.parse_args()

    folder = Path(args.folder).expanduser().resolve()
    if not folder.is_dir():
        print(f"Folder not found: {folder}")
        return 1

    files = sorted(
        path
        for path in folder.iterdir()
        if path.suffix.lower() in {".xlsx", ".xlsm", ".xlsb", ".csv"} and not path.name.startswith("~$")
    )
    if not files:
        print(f"No .xlsx/.xlsb/.csv workbooks found in {folder}")
        return 1

    if not args.dry_run and not settings.supabase_configured():
        print(
            "Supabase is not configured. Copy backend/.env.example to backend/.env "
            "and fill SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY."
        )
        return 1

    total = 0
    for path in files:
        print(f"- {path.name}")
        if args.dry_run:
            continue
        try:
            if args.only:
                source = args.only
                if path.suffix.lower() == ".csv":
                    batch = [_load_csv(path, source, True)]
                elif source == "GREIGE":
                    batch = [
                        _load_xlsx(path, source),
                        _load_xlsx(path, source, sheet="COMPLETED", header_row=1, replace=False),
                    ]
                else:
                    batch = [_load_xlsx(path, source)]
            else:
                batch = load_workbook(path)
            for result in batch:
                total += result["rows"]
                print(
                    f"    {result['source']}: {result['rows']} rows "
                    f"({result['skipped']} skipped)"
                )
        except Exception as error:
            print(f"    FAILED: {error}")
            return 1

    print(f"Done. {total} rows loaded.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
