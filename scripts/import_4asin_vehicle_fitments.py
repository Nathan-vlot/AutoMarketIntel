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
SOURCE_PATH = Path(r"C:\Users\admin\Documents\Zi_Files\4个ASIN_车型匹配汇总.xlsx")


MODEL_MAKE = {
    "4runner": "Toyota",
    "bronco": "Ford",
    "camry": "Toyota",
    "colorado": "Chevrolet",
    "equinox": "Chevrolet",
    "expedition": "Ford",
    "explorer": "Ford",
    "f-150": "Ford",
    "f150": "Ford",
    "frontier": "Nissan",
    "gladiator": "Jeep",
    "gladiator jt": "Jeep",
    "land cruiser": "Toyota",
    "maverick": "Ford",
    "palisade": "Hyundai",
    "pilot": "Honda",
    "promaster": "Ram",
    "ram 1500": "Ram",
    "rav4": "Toyota",
    "ranger": "Ford",
    "ridgeline": "Honda",
    "santa fe": "Hyundai",
    "sierra": "GMC",
    "sierra 1500": "GMC",
    "silverado": "Chevrolet",
    "silverado 1500": "Chevrolet",
    "silverado 2500/3500hd": "Chevrolet",
    "silverado 2500hd/3500hd": "Chevrolet",
    "silverado lt": "Chevrolet",
    "sorento": "Kia",
    "super duty": "Ford",
    "tacoma": "Toyota",
    "telluride": "Kia",
    "transit": "Ford",
    "tundra": "Toyota",
    "wrangler jk": "Jeep",
    "wrangler jl": "Jeep",
}


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def clean_text(value: object) -> str:
    text = str(value or "").replace("✅", " ")
    return re.sub(r"\s+", " ", text).strip()


def parse_year_range(value: str) -> tuple[int | None, int | None]:
    text = clean_text(value)
    match = re.search(r"(19\d{2}|20\d{2})\s*[-–]\s*(19\d{2}|20\d{2})", text)
    if match:
        start = int(match.group(1))
        end = int(match.group(2))
        return min(start, end), max(start, end)
    match = re.search(r"(19\d{2}|20\d{2})\s*\+", text)
    if match:
        return int(match.group(1)), None
    years = [int(x) for x in re.findall(r"(19\d{2}|20\d{2})", text)]
    if len(years) >= 2:
        return min(years[:2]), max(years[:2])
    if len(years) == 1:
        return years[0], years[0]
    return None, None


def infer_make(model: str, variant: str) -> str:
    variant_lower = clean_text(variant).lower()
    if "chevy" in variant_lower or "chevrolet" in variant_lower:
        return "Chevrolet"
    if "ford" in variant_lower:
        return "Ford"
    if "toyota" in variant_lower:
        return "Toyota"
    if "honda" in variant_lower:
        return "Honda"
    if "jeep" in variant_lower:
        return "Jeep"
    if "nissan" in variant_lower:
        return "Nissan"
    if "gmc" in variant_lower:
        return "GMC"
    if "ram" in variant_lower or "dodge ram" in variant_lower:
        return "Ram"
    if "kia" in variant_lower:
        return "Kia"
    if "hyundai" in variant_lower:
        return "Hyundai"
    key = normalize_model(model).lower()
    return MODEL_MAKE.get(key, "")


def normalize_model(model: str) -> str:
    model = clean_text(model)
    model = re.sub(r"\s*\((polyether)\)\s*", "", model, flags=re.I).strip()
    model = re.sub(r"\s+", " ", model)
    replacements = {
        "F150": "F-150",
        "RAM 1500": "1500",
        "Ram 1500": "1500",
        "RAM Promaster": "Promaster",
        "Maverick (Hybrid&Gas)": "Maverick",
        "Gladiator JT": "Gladiator",
        "Gladiator JT (Polyether)": "Gladiator",
    }
    return replacements.get(model, model)


def split_vehicle_entries(model: str, years: str, variant: str) -> list[dict]:
    raw_model = clean_text(model)
    if "/" in raw_model and "Gladiator" in raw_model and "Wrangler" in raw_model:
        year_parts = [x.strip() for x in clean_text(years).split("/") if x.strip()]
        gladiator_years = year_parts[0] if year_parts else years
        wrangler_years = year_parts[1] if len(year_parts) > 1 else years
        return [
            {
                "make": "Jeep",
                "model": "Gladiator",
                "raw_model": raw_model,
                "year_text": gladiator_years,
                "year_start": parse_year_range(gladiator_years)[0],
                "year_end": parse_year_range(gladiator_years)[1],
            },
            {
                "make": "Jeep",
                "model": "Wrangler JL",
                "raw_model": raw_model,
                "year_text": wrangler_years,
                "year_start": parse_year_range(wrangler_years)[0],
                "year_end": parse_year_range(wrangler_years)[1],
            },
        ]
    normalized = normalize_model(raw_model)
    make = infer_make(raw_model, variant)
    year_start, year_end = parse_year_range(years or variant)
    return [
        {
            "make": make,
            "model": normalized,
            "raw_model": raw_model,
            "year_text": clean_text(years),
            "year_start": year_start,
            "year_end": year_end,
        }
    ]


def load_rows() -> list[dict]:
    df = pd.read_excel(SOURCE_PATH, dtype=str).fillna("")
    rows = []
    for _, row in df.iterrows():
        source_asin = clean_text(row.iloc[0]).upper()
        product_brand = clean_text(row.iloc[1])
        product = clean_text(row.iloc[2])
        raw_model = clean_text(row.iloc[3])
        year_text = clean_text(row.iloc[4])
        variant = clean_text(row.iloc[5])
        matched_asin = clean_text(row.iloc[6]).upper()
        asins = sorted({x for x in [source_asin, matched_asin] if re.fullmatch(r"B0[A-Z0-9]{8}", x)})
        if not asins or not raw_model:
            continue
        for vehicle in split_vehicle_entries(raw_model, year_text, variant):
            if not vehicle["make"] or not vehicle["model"]:
                rows.append({**vehicle, "asins": asins, "source_asin": source_asin, "matched_asin": matched_asin, "product_brand": product_brand, "product": product, "variant_note": variant, "error": "make_or_model_missing"})
                continue
            rows.append({**vehicle, "asins": asins, "source_asin": source_asin, "matched_asin": matched_asin, "product_brand": product_brand, "product": product, "variant_note": variant})
    return rows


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
            f"Imported from 4-ASIN hood deflector fitment summary. Raw model: {row['raw_model']}. Variant: {row['variant_note']}",
            stamp,
            stamp,
        ),
    )
    return int(conn.execute("select last_insert_rowid()").fetchone()[0]), True


def upsert_fitment(conn: sqlite3.Connection, asin: str, row: dict, vehicle_id: int) -> tuple[int, bool]:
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
        (asin, vehicle_id, row["year_start"], row["year_end"]),
    ).fetchone()
    stamp = now()
    note = f"{row['product_brand']} {row['product']} fitment. Source ASIN: {row['source_asin']}; matched ASIN: {row['matched_asin']}; {row['variant_note']}"
    if existing:
        conn.execute(
            """
            update asin_fitments
            set fitment_note=case
                    when coalesce(fitment_note,'')='' then ?
                    when fitment_note like '%' || ? || '%' then fitment_note
                    else fitment_note || ' | ' || ?
                end,
                fitment_source=coalesce(nullif(fitment_source,''), ?),
                verified_status=coalesce(nullif(verified_status,''), 'Imported'),
                updated_at=?
            where id=?
            """,
            (note, row["source_asin"], note, "4-ASIN fitment summary", stamp, existing["id"]),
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
            asin,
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
            "4-ASIN fitment summary",
            note,
            "Imported",
            stamp,
            stamp,
        ),
    )
    return int(conn.execute("select last_insert_rowid()").fetchone()[0]), True


def upsert_variation_vehicle_link(conn: sqlite3.Connection, row: dict, vehicle_id: int) -> None:
    source_asin = row["source_asin"]
    matched_asin = row["matched_asin"] or source_asin
    if not source_asin or not matched_asin:
        return
    stamp = now()
    note = f"{row['product_brand']} {row['product']} variation match. {row['variant_note']}"
    conn.execute(
        """
        insert into asin_variation_vehicle_links(
            source_asin,matched_asin,vehicle_id,relation_type,relation_status,
            fitment_source,fitment_note,created_at,updated_at
        ) values(?,?,?,?,?,?,?,?,?)
        on conflict(source_asin,matched_asin,vehicle_id) do update set
            relation_type=excluded.relation_type,
            relation_status=excluded.relation_status,
            fitment_source=excluded.fitment_source,
            fitment_note=excluded.fitment_note,
            updated_at=excluded.updated_at
        """,
        (
            source_asin,
            matched_asin,
            vehicle_id,
            "matched_variant_candidate",
            "direct" if source_asin == matched_asin else "candidate",
            "4-ASIN fitment summary",
            note,
            stamp,
            stamp,
        ),
    )


def ensure_aliases(conn: sqlite3.Connection) -> int:
    aliases = [
        ("F150", "Ford", "F-150", "vehicle_alias", 0.95, "Common spelling for Ford F-150."),
        ("Ford F150", "Ford", "F-150", "vehicle_alias", 0.95, "Common listing spelling."),
        ("Ford Super Duty", "Ford", "Super Duty", "vehicle_alias", 0.9, "Fitment listing naming."),
        ("RAM 1500", "Ram", "1500", "vehicle_alias", 0.95, "Normalize RAM capitalization."),
        ("Dodge RAM 1500", "Ram", "1500", "vehicle_alias", 0.9, "Legacy Dodge RAM listing naming."),
        ("RAM Promaster", "Ram", "Promaster", "vehicle_alias", 0.9, "Normalize RAM capitalization."),
        ("Gladiator JT", "Jeep", "Gladiator", "vehicle_alias", 0.9, "Jeep Gladiator JT listing naming."),
        ("Wrangler JL", "Jeep", "Wrangler JL", "vehicle_alias", 0.9, "Jeep Wrangler JL listing naming."),
        ("Chevy Silverado", "Chevrolet", "Silverado", "vehicle_alias", 0.85, "Chevy listing shorthand."),
    ]
    stamp = now()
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
    return len(aliases)


def preview() -> dict:
    rows = load_rows()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    existing_vehicle = 0
    existing_fitment = 0
    missing = [row for row in rows if row.get("error")]
    for row in rows:
        if row.get("error"):
            continue
        vehicle = conn.execute(
            """
            select id from vehicles
            where lower(brand)=lower(?) and lower(model)=lower(?)
              and coalesce(year_start,0)=coalesce(?,0)
              and coalesce(year_end,0)=coalesce(?,0)
            limit 1
            """,
            (row["make"], row["model"], row["year_start"], row["year_end"]),
        ).fetchone()
        if vehicle:
            existing_vehicle += 1
            direct_asin = row["matched_asin"] or row["source_asin"]
            fit = conn.execute(
                "select id from asin_fitments where upper(asin)=? and vehicle_id=? limit 1",
                (direct_asin, vehicle["id"]),
            ).fetchone()
            if fit:
                existing_fitment += 1
    return {
        "source_file": str(SOURCE_PATH),
        "rows_after_vehicle_split": len(rows),
        "source_rows": len(pd.read_excel(SOURCE_PATH, dtype=str).fillna("")),
        "source_asins": sorted({row["source_asin"] for row in rows}),
        "direct_matched_asins": len({row["matched_asin"] or row["source_asin"] for row in rows}),
        "variation_family_sources": len({row["source_asin"] for row in rows}),
        "vehicle_pairs": len({(row.get("make"), row.get("model"), row.get("year_start"), row.get("year_end")) for row in rows if not row.get("error")}),
        "existing_vehicle_row_matches": existing_vehicle,
        "existing_fitment_matches": existing_fitment,
        "missing_make_or_model": missing,
    }


def apply_import() -> dict:
    rows = load_rows()
    errors = [row for row in rows if row.get("error")]
    if errors:
        return {"ok": False, "errors": errors}
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backup = BACKUP_DIR / f"backup_before_4asin_vehicle_fitments_{datetime.now().strftime('%Y%m%d_%H%M%S')}.sqlite"
    source_conn = sqlite3.connect(DB_PATH)
    backup_conn = sqlite3.connect(backup)
    try:
        source_conn.backup(backup_conn)
    finally:
        backup_conn.close()
        source_conn.close()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    result = {
        "backup": str(backup),
        "source_file": str(SOURCE_PATH),
        "source_rows": len(pd.read_excel(SOURCE_PATH, dtype=str).fillna("")),
        "rows_after_vehicle_split": len(rows),
        "created_vehicles": 0,
        "reused_vehicles": 0,
        "created_fitments": 0,
        "updated_fitments": 0,
        "variation_links": 0,
        "alias_upserts": 0,
        "source_asins": sorted({row["source_asin"] for row in rows}),
    }
    try:
        conn.execute("begin immediate")
        conn.execute(
            """
            create table if not exists asin_variation_vehicle_links(
                id integer primary key autoincrement,
                source_asin text not null,
                matched_asin text not null,
                vehicle_id integer not null,
                relation_type text default 'matched_variant_candidate',
                relation_status text default 'candidate',
                fitment_source text,
                fitment_note text,
                created_at text,
                updated_at text,
                unique(source_asin, matched_asin, vehicle_id)
            )
            """
        )
        result["alias_upserts"] = ensure_aliases(conn)
        for row in rows:
            vehicle_id, vehicle_created = find_or_create_vehicle(conn, row)
            result["created_vehicles" if vehicle_created else "reused_vehicles"] += 1
            direct_asin = row["matched_asin"] or row["source_asin"]
            _, fitment_created = upsert_fitment(conn, direct_asin, row, vehicle_id)
            result["created_fitments" if fitment_created else "updated_fitments"] += 1
            upsert_variation_vehicle_link(conn, row, vehicle_id)
            result["variation_links"] += 1
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return result


def main() -> None:
    if "--apply" in sys.argv:
        print(json.dumps(apply_import(), ensure_ascii=True, indent=2))
    else:
        print(json.dumps(preview(), ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
