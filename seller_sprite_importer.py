from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from config import SHEETS
from excel_store import append_rows, log_import, upsert_master_asin

FILENAME_RE = re.compile(
    r"^(?P<marketplace>[A-Z]{2})-(?P<asin>B0[A-Z0-9]+)-sales-(?P<export_date>\d{8})\.xlsx$",
    re.IGNORECASE,
)


def parse_filename(path: Path) -> dict[str, str]:
    m = FILENAME_RE.match(path.name)
    if not m:
        raise ValueError(
            f"Filename must match US-B0XXXX-sales-YYYYMMDD.xlsx, got: {path.name}"
        )
    export_date = datetime.strptime(m.group("export_date"), "%Y%m%d").strftime(
        "%Y-%m-%d"
    )
    return {
        "marketplace": m.group("marketplace").upper(),
        "asin": m.group("asin").upper(),
        "export_date": export_date,
    }


def _clean_df(raw: pd.DataFrame) -> pd.DataFrame:
    raw = raw.dropna(how="all")
    raw.columns = [str(c).strip() for c in raw.columns]
    return raw


def _detect_sheet_role(df: pd.DataFrame) -> str | None:
    cols = [str(c).lower() for c in df.columns]
    joined = " ".join(cols)

    if "bsr" in joined or "排名" in joined:
        return "bsr"
    if "年份" in joined or "year" in joined:
        return "yearly"
    if "2026" in joined and "2025" in joined:
        return "yoy"
    if ("月份" in joined or "month" in joined) and (
        "销量" in joined or "sales" in joined or "units" in joined or "销售额" in joined
    ):
        return "monthly"
    return None


def import_seller_sprite_file(path: Path) -> dict[str, Any]:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(str(path))

    meta = parse_filename(path)
    asin = meta["asin"]
    marketplace = meta["marketplace"]
    export_date = meta["export_date"]
    imported_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    source_file = path.name

    xls = pd.ExcelFile(path)
    rows_written = 0
    parsed_sheets: list[str] = []

    monthly_rows: list[dict] = []
    yearly_rows: list[dict] = []
    yoy_rows: list[dict] = []
    bsr_rows: list[dict] = []

    for sheet_name in xls.sheet_names:
        df = _clean_df(pd.read_excel(path, sheet_name=sheet_name))
        if df.empty or len(df.columns) < 2:
            continue

        role = _detect_sheet_role(df)
        if role is None:
            continue

        parsed_sheets.append(f"{sheet_name}:{role}")

        if role == "monthly":
            c0, c1 = df.columns[0], df.columns[1]
            c2 = df.columns[2] if len(df.columns) > 2 else None
            for _, r in df.iterrows():
                monthly_rows.append(
                    {
                        "asin": asin,
                        "marketplace": marketplace,
                        "period_month": str(r[c0]).strip(),
                        "units": r[c1],
                        "revenue": r[c2] if c2 is not None else "",
                        "export_date": export_date,
                        "source_file": source_file,
                        "imported_at": imported_at,
                    }
                )

        elif role == "yearly":
            c0, c1 = df.columns[0], df.columns[1]
            c2 = df.columns[2] if len(df.columns) > 2 else None
            for _, r in df.iterrows():
                yearly_rows.append(
                    {
                        "asin": asin,
                        "marketplace": marketplace,
                        "year": str(r[c0]).strip(),
                        "units": r[c1],
                        "revenue": r[c2] if c2 is not None else "",
                        "export_date": export_date,
                        "source_file": source_file,
                        "imported_at": imported_at,
                    }
                )

        elif role == "yoy":
            c0 = df.columns[0]
            year_cols = list(df.columns[1:])
            for _, r in df.iterrows():
                month_num = str(r[c0]).strip()
                for ycol in year_cols:
                    year_match = re.search(r"(20\d{2})", str(ycol))
                    year = year_match.group(1) if year_match else str(ycol)
                    yoy_rows.append(
                        {
                            "asin": asin,
                            "marketplace": marketplace,
                            "month_num": month_num,
                            "year": year,
                            "units": r[ycol],
                            "export_date": export_date,
                            "source_file": source_file,
                            "imported_at": imported_at,
                        }
                    )

        elif role == "bsr":
            c0, c1 = df.columns[0], df.columns[1]
            c2 = df.columns[2] if len(df.columns) > 2 else None
            for _, r in df.iterrows():
                bsr_rows.append(
                    {
                        "asin": asin,
                        "marketplace": marketplace,
                        "datetime": str(r[c0]).strip(),
                        "bsr_automotive": r[c1],
                        "bsr_shifters": r[c2] if c2 is not None else "",
                        "export_date": export_date,
                        "source_file": source_file,
                        "imported_at": imported_at,
                    }
                )

    upsert_master_asin(asin, marketplace, source_file)

    if monthly_rows:
        rows_written += append_rows(SHEETS["sales_monthly"], monthly_rows)
    if yearly_rows:
        rows_written += append_rows(SHEETS["sales_yearly"], yearly_rows)
    if yoy_rows:
        rows_written += append_rows(SHEETS["sales_yoy"], yoy_rows)
    if bsr_rows:
        rows_written += append_rows(SHEETS["bsr"], bsr_rows)

    log_import(
        asin=asin,
        marketplace=marketplace,
        export_date=export_date,
        source_file=source_file,
        sheets_parsed=parsed_sheets,
        rows_written=rows_written,
        status="success",
        message="import completed",
    )

    return {
        "asin": asin,
        "marketplace": marketplace,
        "export_date": export_date,
        "rows_written": rows_written,
        "sheets_parsed": parsed_sheets,
    }
