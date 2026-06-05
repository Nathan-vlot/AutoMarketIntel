from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from openpyxl import Workbook, load_workbook

from config import HEADERS, PRODUCT_MASTER_PATH, SHEETS


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def ensure_master_file(path: Path = PRODUCT_MASTER_PATH) -> None:
    """Create master workbook with standard sheets if missing."""
    if path.exists():
        _ensure_sheets_exist(path)
        return

    wb = Workbook()
    default = wb.active
    wb.remove(default)

    for _sheet_key, sheet_name in SHEETS.items():
        ws = wb.create_sheet(sheet_name)
        ws.append(HEADERS[sheet_name])

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def _ensure_sheets_exist(path: Path) -> None:
    """Add any missing sheets to an existing workbook."""
    book = load_workbook(path)
    changed = False

    for _sheet_key, sheet_name in SHEETS.items():
        if sheet_name not in book.sheetnames:
            ws = book.create_sheet(sheet_name)
            ws.append(HEADERS[sheet_name])
            changed = True

    if changed:
        book.save(path)


def read_sheet(sheet_name: str, path: Path = PRODUCT_MASTER_PATH) -> pd.DataFrame:
    ensure_master_file(path)
    try:
        df = pd.read_excel(path, sheet_name=sheet_name, dtype=str)
    except ValueError:
        df = pd.DataFrame(columns=HEADERS[sheet_name])
    return df.fillna("")


def write_sheet(sheet_name: str, df: pd.DataFrame, path: Path = PRODUCT_MASTER_PATH) -> None:
    ensure_master_file(path)

    book = load_workbook(path)
    if sheet_name in book.sheetnames:
        del book[sheet_name]
    ws = book.create_sheet(sheet_name)

    headers = HEADERS[sheet_name]
    ws.append(headers)
    for _, row in df.iterrows():
        ws.append([row.get(h, "") for h in headers])

    book.save(path)


def append_rows(
    sheet_name: str, rows: list[dict[str, Any]], path: Path = PRODUCT_MASTER_PATH
) -> int:
    df_old = read_sheet(sheet_name, path)
    df_new = pd.DataFrame(rows)
    if df_new.empty:
        return 0

    for col in HEADERS[sheet_name]:
        if col not in df_new.columns:
            df_new[col] = ""

    df_new = df_new[HEADERS[sheet_name]]
    df_all = pd.concat([df_old, df_new], ignore_index=True)
    write_sheet(sheet_name, df_all, path)
    return len(df_new)


def upsert_master_asin(
    asin: str,
    marketplace: str = "US",
    source_file: str = "",
    path: Path = PRODUCT_MASTER_PATH,
) -> None:
    df = read_sheet(SHEETS["master"], path)
    asin = asin.upper().strip()
    now = _now()

    if not df.empty and "asin" in df.columns and (df["asin"].str.upper() == asin).any():
        idx = df.index[df["asin"].str.upper() == asin][0]
        df.at[idx, "updated_at"] = now
        if source_file:
            df.at[idx, "notes"] = f"last_import={source_file}"
    else:
        if df.empty:
            df = pd.DataFrame(columns=HEADERS[SHEETS["master"]])
        df = pd.concat(
            [
                df,
                pd.DataFrame(
                    [
                        {
                            "asin": asin,
                            "marketplace": marketplace,
                            "title": "",
                            "category": "",
                            "compliance": "legal",
                            "fitment_hint": "",
                            "status": "active",
                            "notes": f"auto_created from {source_file}",
                            "created_at": now,
                            "updated_at": now,
                        }
                    ]
                ),
            ],
            ignore_index=True,
        )

    write_sheet(SHEETS["master"], df, path)


def log_import(
    asin: str,
    marketplace: str,
    export_date: str,
    source_file: str,
    sheets_parsed: list[str],
    rows_written: int,
    status: str,
    message: str = "",
    path: Path = PRODUCT_MASTER_PATH,
) -> None:
    append_rows(
        SHEETS["import_log"],
        [
            {
                "import_id": str(uuid.uuid4()),
                "source_file": source_file,
                "asin": asin,
                "marketplace": marketplace,
                "export_date": export_date,
                "sheets_parsed": "|".join(sheets_parsed),
                "rows_written": rows_written,
                "status": status,
                "message": message,
                "imported_at": _now(),
            }
        ],
        path,
    )


def get_all_asins(path: Path = PRODUCT_MASTER_PATH) -> list[str]:
    df = read_sheet(SHEETS["master"], path)
    if df.empty or "asin" not in df.columns:
        return []
    return sorted(df["asin"].astype(str).str.upper().unique().tolist())


def query_for_charts(asin: str, path: Path = PRODUCT_MASTER_PATH) -> dict[str, Any]:
    asin = asin.upper().strip()
    monthly = read_sheet(SHEETS["sales_monthly"], path)
    bsr = read_sheet(SHEETS["bsr"], path)
    yearly = read_sheet(SHEETS["sales_yearly"], path)
    yoy = read_sheet(SHEETS["sales_yoy"], path)

    if not monthly.empty and "asin" in monthly.columns:
        monthly = monthly[monthly["asin"].str.upper() == asin].copy()
    else:
        monthly = pd.DataFrame()

    if not bsr.empty and "asin" in bsr.columns:
        bsr = bsr[bsr["asin"].str.upper() == asin].copy()
    else:
        bsr = pd.DataFrame()

    if not yearly.empty and "asin" in yearly.columns:
        yearly = yearly[yearly["asin"].str.upper() == asin].copy()
    else:
        yearly = pd.DataFrame()

    if not yoy.empty and "asin" in yoy.columns:
        yoy = yoy[yoy["asin"].str.upper() == asin].copy()
    else:
        yoy = pd.DataFrame()

    return {
        "asin": asin,
        "monthly": monthly.to_dict(orient="records"),
        "yearly": yearly.to_dict(orient="records"),
        "yoy": yoy.to_dict(orient="records"),
        "bsr": bsr.to_dict(orient="records"),
    }
