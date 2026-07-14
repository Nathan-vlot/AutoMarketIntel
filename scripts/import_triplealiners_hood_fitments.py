import json
import re
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd


DB_PATH = Path("data/production/prod.sqlite")
BACKUP_DIR = Path("data/production/database_backups")
SOURCE_PATH = Path(r"C:\Users\admin\Documents\Zi_Files\TripleAliners_Hood_Deflector_车型匹配数据.xlsx")


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def int_or_none(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_year_range(value: str) -> tuple[int | None, int | None]:
    text = str(value or "").strip()
    match = re.search(r"(19\d{2}|20\d{2})\s*[-–]\s*(19\d{2}|20\d{2})", text)
    if match:
        start = int(match.group(1))
        end = int(match.group(2))
        return min(start, end), max(start, end)
    match = re.search(r"(19\d{2}|20\d{2})\s*\+", text)
    if match:
        return int(match.group(1)), None
    match = re.search(r"(19\d{2}|20\d{2})", text)
    if match:
        year = int(match.group(1))
        return year, year
    return None, None


def normalize_model(make: str, model: str) -> str:
    model = re.sub(r"\s+", " ", str(model or "").strip())
    if make.lower() == "ram" and model.lower() == "ram 1500":
        return "1500"
    return model


def vehicle_key(make: str, model: str, year_start, year_end) -> tuple[str, str, int, int]:
    return (
        str(make or "").strip().lower(),
        str(model or "").strip().lower(),
        int_or_none(year_start) or 0,
        int_or_none(year_end) or 0,
    )


def load_rows() -> list[dict]:
    df = pd.read_excel(SOURCE_PATH, dtype=str).fillna("")
    rows = []
    for _, row in df.iterrows():
        make = str(row.iloc[0]).strip()
        raw_model = str(row.iloc[1]).strip()
        year_text = str(row.iloc[2]).strip()
        variant = str(row.iloc[3]).strip()
        asin = str(row.iloc[4]).strip().upper()
        if not make or not raw_model or not asin:
            continue
        year_start, year_end = parse_year_range(year_text or variant)
        rows.append(
            {
                "make": make,
                "raw_model": raw_model,
                "model": normalize_model(make, raw_model),
                "year_text": year_text,
                "year_start": year_start,
                "year_end": year_end,
                "variant_note": variant,
                "asin": asin,
            }
        )
    return rows


def existing_context(conn: sqlite3.Connection, rows: list[dict]) -> dict:
    makes = sorted({row["make"] for row in rows})
    out = {
        "source_file": str(SOURCE_PATH),
        "source_rows": len(rows),
        "source_asins": len({row["asin"] for row in rows}),
        "source_makes": makes,
        "source_models": sorted({f"{row['make']} {row['model']}" for row in rows}),
        "existing_vehicle_matches": [],
        "existing_fitment_matches": [],
    }
    for row in rows:
        exact = conn.execute(
            """
            select *
            from vehicles
            where lower(brand)=lower(?)
              and lower(model)=lower(?)
              and coalesce(year_start,0)=coalesce(?,0)
              and coalesce(year_end,0)=coalesce(?,0)
            """,
            (row["make"], row["model"], row["year_start"], row["year_end"]),
        ).fetchone()
        if exact:
            out["existing_vehicle_matches"].append(
                {
                    "asin": row["asin"],
                    "vehicle_id": exact["id"],
                    "make": exact["brand"],
                    "model": exact["model"],
                    "year_start": exact["year_start"],
                    "year_end": exact["year_end"],
                }
            )
        fit = conn.execute(
            """
            select af.id, af.vehicle_id
            from asin_fitments af
            join vehicles v on v.id=af.vehicle_id
            where upper(af.asin)=?
              and lower(v.brand)=lower(?)
              and lower(v.model)=lower(?)
              and coalesce(af.year_start,0)=coalesce(?,0)
              and coalesce(af.year_end,0)=coalesce(?,0)
            limit 1
            """,
            (row["asin"], row["make"], row["model"], row["year_start"], row["year_end"]),
        ).fetchone()
        if fit:
            out["existing_fitment_matches"].append({"asin": row["asin"], "fitment_id": fit["id"], "vehicle_id": fit["vehicle_id"]})
    return out


def find_or_create_vehicle(conn: sqlite3.Connection, row: dict) -> tuple[int, bool]:
    existing = conn.execute(
        """
        select id
        from vehicles
        where lower(brand)=lower(?)
          and lower(model)=lower(?)
          and coalesce(year_start,0)=coalesce(?,0)
          and coalesce(year_end,0)=coalesce(?,0)
          and coalesce(engine_code,'')=''
        limit 1
        """,
        (row["make"], row["model"], row["year_start"], row["year_end"]),
    ).fetchone()
    if existing:
        return int(existing["id"]), False
    stamp = now()
    conn.execute(
        """
        insert into vehicles(
            brand,model,generation,chassis_code,year_start,year_end,engine_code,
            vehicle_type,image_url,notes,created_at,updated_at
        ) values(?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            row["make"],
            row["model"],
            row["year_text"] or "年份待补",
            "",
            row["year_start"],
            row["year_end"],
            "",
            "Automotive",
            "",
            f"Imported from TripleAliners hood deflector fitment file. Raw model: {row['raw_model']}. Variant: {row['variant_note']}",
            stamp,
            stamp,
        ),
    )
    return int(conn.execute("select last_insert_rowid()").fetchone()[0]), True


def upsert_fitment(conn: sqlite3.Connection, row: dict, vehicle_id: int) -> tuple[int | None, bool]:
    existing = conn.execute(
        """
        select id
        from asin_fitments
        where upper(asin)=?
          and vehicle_id=?
          and coalesce(year_start,0)=coalesce(?,0)
          and coalesce(year_end,0)=coalesce(?,0)
        limit 1
        """,
        (row["asin"], vehicle_id, row["year_start"], row["year_end"]),
    ).fetchone()
    stamp = now()
    note = f"TripleAliners Hood Deflector fitment. {row['variant_note']}".strip()
    if existing:
        conn.execute(
            """
            update asin_fitments
            set fitment_source=coalesce(nullif(fitment_source,''), ?),
                fitment_note=coalesce(nullif(fitment_note,''), ?),
                verified_status=coalesce(nullif(verified_status,''), 'Imported'),
                updated_at=?
            where id=?
            """,
            ("TripleAliners fitment sheet", note, stamp, existing["id"]),
        )
        return int(existing["id"]), False
    conn.execute(
        """
        insert into asin_fitments(
            asin,vehicle_id,brand,model,generation,chassis_code,year_start,year_end,
            engine_code,trim,fitment_confidence,fitment_source,fitment_note,
            verified_status,created_at,updated_at
        ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            row["asin"],
            vehicle_id,
            row["make"],
            row["model"],
            row["year_text"] or "",
            "",
            row["year_start"],
            row["year_end"],
            "",
            "",
            "High",
            "TripleAliners fitment sheet",
            note,
            "Imported",
            stamp,
            stamp,
        ),
    )
    return int(conn.execute("select last_insert_rowid()").fetchone()[0]), True


def ensure_aliases(conn: sqlite3.Connection) -> int:
    aliases = [
        ("F150", "Ford", "F-150", "vehicle_alias", 0.95, "Common spelling for Ford F-150."),
        ("F-150", "Ford", "F-150", "vehicle_alias", 1.0, "Standard spelling."),
        ("Ford Super Duty", "Ford", "Super Duty", "vehicle_alias", 0.9, "Fitment sheet naming."),
        ("Ram 1500", "Ram", "1500", "vehicle_alias", 0.95, "Normalize Ram brand plus model."),
    ]
    stamp = now()
    count = 0
    for alias_name, make, model, alias_type, confidence, note in aliases:
        conn.execute(
            """
            insert into vehicle_alias(alias_name,standard_make,standard_model,alias_type,confidence,note,created_at,updated_at)
            values(?,?,?,?,?,?,?,?)
            on conflict(alias_name, alias_type) do update set
                standard_make=excluded.standard_make,
                standard_model=excluded.standard_model,
                confidence=excluded.confidence,
                note=excluded.note,
                updated_at=excluded.updated_at
            """,
            (alias_name, make, model, alias_type, confidence, note, stamp, stamp),
        )
        count += 1
    return count


def apply_import() -> dict:
    rows = load_rows()
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backup = BACKUP_DIR / f"backup_before_triplealiners_hood_fitments_{datetime.now().strftime('%Y%m%d_%H%M%S')}.sqlite"
    shutil.copy2(DB_PATH, backup)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    result = {
        "backup": str(backup),
        "source_file": str(SOURCE_PATH),
        "rows": len(rows),
        "created_vehicles": 0,
        "reused_vehicles": 0,
        "created_fitments": 0,
        "updated_fitments": 0,
        "alias_upserts": 0,
        "items": [],
    }
    try:
        with conn:
            result["alias_upserts"] = ensure_aliases(conn)
            for row in rows:
                vehicle_id, created_vehicle = find_or_create_vehicle(conn, row)
                fitment_id, created_fitment = upsert_fitment(conn, row, vehicle_id)
                result["created_vehicles" if created_vehicle else "reused_vehicles"] += 1
                result["created_fitments" if created_fitment else "updated_fitments"] += 1
                result["items"].append(
                    {
                        **row,
                        "vehicle_id": vehicle_id,
                        "vehicle_created": created_vehicle,
                        "fitment_id": fitment_id,
                        "fitment_created": created_fitment,
                    }
                )
    finally:
        conn.close()
    return result


def main() -> None:
    rows = load_rows()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    if "--apply" in sys.argv:
        print(json.dumps(apply_import(), ensure_ascii=False, indent=2))
        return
    print(json.dumps(existing_context(conn, rows), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
