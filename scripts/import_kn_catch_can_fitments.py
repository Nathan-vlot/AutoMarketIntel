from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "production" / "prod.sqlite"
BACKUP_DIR = DB_PATH.parent / "database_backups"
SOURCE_FILE = "B0CDM8H4CD_K&N_Catch_Can适配数据.xlsx"
SOURCE_LABEL = "Company AI workbook + K&N official fitment"

F150_URL = "https://media.knfilters.com/prod/media/instructions/81-0800_inst.pdf"
DODGE_URL = "https://www.knfilters.com/81-0801-catch-can-oil-separator-dodge-challenger-6-4l-na"
MUSTANG_URL = "https://media.knfilters.com/prod/media/instructions/81-0802_inst.pdf"


NEW_VEHICLES = [
    {
        "brand": "Ford",
        "model": "Expedition",
        "year_start": 2018,
        "year_end": 2021,
        "notes": f"K&N 81-0800 fitment: 2018-2021 Expedition 3.5L EcoBoost. Source: {F150_URL}",
        "source_url": F150_URL,
    },
    {
        "brand": "Dodge",
        "model": "Charger",
        "year_start": 2012,
        "year_end": 2023,
        "notes": f"K&N 81-0801 fitment family: 6.4L naturally aspirated, except Shaker Hood. Source: {DODGE_URL}",
        "source_url": DODGE_URL,
    },
    {
        "brand": "Dodge",
        "model": "Challenger",
        "year_start": 2011,
        "year_end": 2023,
        "notes": f"K&N 81-0801 fitment family: 6.4L naturally aspirated, except Shaker Hood. Source: {DODGE_URL}",
        "source_url": DODGE_URL,
    },
    {
        "brand": "Ford",
        "model": "Mustang",
        "year_start": 2018,
        "year_end": 2023,
        "notes": f"K&N 81-0802 fitment: Mustang GT 5.0L; does not fit superchargers. Source: {MUSTANG_URL}",
        "source_url": MUSTANG_URL,
    },
]

ALIASES = [
    ("F150 Raptor", "Ford", "F-150", "trim_alias", 0.98, "Normalize listing trim to Ford F-150; retain Raptor in fitment trim."),
    ("Ford F150 Raptor", "Ford", "F-150", "trim_alias", 0.98, "Normalize listing trim to Ford F-150; retain Raptor in fitment trim."),
    ("Ford F-150 Raptor", "Ford", "F-150", "trim_alias", 1.0, "Normalize listing trim to Ford F-150; retain Raptor in fitment trim."),
    ("Mustang GT", "Ford", "Mustang", "trim_alias", 0.98, "Normalize GT as a Mustang trim."),
    ("Ford Mustang GT", "Ford", "Mustang", "trim_alias", 1.0, "Normalize GT as a Mustang trim."),
    ("Ford Expedition", "Ford", "Expedition", "vehicle_alias", 1.0, "Fully qualified model name."),
    ("Dodge Charger", "Dodge", "Charger", "vehicle_alias", 1.0, "Fully qualified model name."),
    ("Dodge Challenger", "Dodge", "Challenger", "vehicle_alias", 1.0, "Fully qualified model name."),
]

FITMENTS = [
    # K&N 81-0800: reuse the company's existing F-150 generation rows.
    {"asin": "B0CDM8H4CD", "brand": "Ford", "model": "F-150", "vehicle_year_start": 2009, "vehicle_year_end": 2014, "year_start": 2011, "year_end": 2014, "engine": "3.5L EcoBoost / 5.0L V8", "trim": "", "note": "Workbook F-150 2011-2023; clipped to existing company generation 2009-2014."},
    {"asin": "B0CDM8H4CD", "brand": "Ford", "model": "F-150", "vehicle_year_start": 2015, "vehicle_year_end": 2020, "year_start": 2015, "year_end": 2020, "engine": "2.7L / 3.5L EcoBoost / 5.0L V8", "trim": "", "note": "Workbook F-150 2011-2023; clipped to existing company generation 2015-2020."},
    {"asin": "B0CDM8H4CD", "brand": "Ford", "model": "F-150", "vehicle_year_start": 2021, "vehicle_year_end": 2025, "year_start": 2021, "year_end": 2023, "engine": "2.7L (2021) / 3.5L EcoBoost / 5.0L V8", "trim": "", "note": "Workbook F-150 2011-2023; clipped to existing company generation 2021-2025."},
    {"asin": "B0CDM8H4CD", "brand": "Ford", "model": "F-150", "vehicle_year_start": 2015, "vehicle_year_end": 2020, "year_start": 2017, "year_end": 2020, "engine": "3.5L EcoBoost", "trim": "Raptor", "note": "Workbook F-150 Raptor 2017-2023; stored as F-150 trim to keep the company family taxonomy."},
    {"asin": "B0CDM8H4CD", "brand": "Ford", "model": "F-150", "vehicle_year_start": 2021, "vehicle_year_end": 2025, "year_start": 2021, "year_end": 2023, "engine": "3.5L EcoBoost", "trim": "Raptor", "note": "Workbook F-150 Raptor 2017-2023; stored as F-150 trim to keep the company family taxonomy."},
    {"asin": "B0CDM8H4CD", "brand": "Ford", "model": "Expedition", "vehicle_year_start": 2018, "vehicle_year_end": 2021, "year_start": 2018, "year_end": 2021, "engine": "3.5L EcoBoost", "trim": "", "note": "Workbook Expedition 2018-2021; confirmed by K&N 81-0800 installation sheet."},
    # The workbook calls these universal, but K&N specifies model, engine and exclusions.
    {"asin": "B0CDM85B4W", "brand": "Dodge", "model": "Charger", "vehicle_year_start": 2012, "vehicle_year_end": 2023, "year_start": 2012, "year_end": 2023, "engine": "6.4L V8 NA", "trim": "Except Shaker Hood", "note": "Sibling variation; workbook '通用' narrowed to K&N 81-0801 vehicle applications."},
    {"asin": "B0CDM85B4W", "brand": "Dodge", "model": "Challenger", "vehicle_year_start": 2011, "vehicle_year_end": 2023, "year_start": 2011, "year_end": 2023, "engine": "6.4L V8 NA", "trim": "Except Shaker Hood", "note": "Sibling variation; workbook '通用' narrowed to K&N 81-0801 vehicle applications."},
    {"asin": "B0CDM76TKC", "brand": "Ford", "model": "Mustang", "vehicle_year_start": 2018, "vehicle_year_end": 2023, "year_start": 2018, "year_end": 2023, "engine": "5.0L V8", "trim": "GT; excludes supercharged applications", "note": "Sibling variation; workbook '通用' narrowed to K&N 81-0802 official installation range."},
]


def connect(path: Path = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma foreign_keys=on")
    return conn


def stamp() -> str:
    return datetime.now().isoformat(timespec="seconds")


def snapshot_database() -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target = BACKUP_DIR / f"prod_before_kn_catch_can_fitments_{datetime.now().strftime('%Y%m%d_%H%M%S')}.sqlite"
    with connect() as source, sqlite3.connect(target) as destination:
        source.backup(destination)
    with sqlite3.connect(target) as check:
        if check.execute("pragma integrity_check").fetchone()[0] != "ok":
            raise RuntimeError(f"Backup integrity check failed: {target}")
    return target


def find_vehicle(conn: sqlite3.Connection, brand: str, model: str, year_start: int, year_end: int) -> sqlite3.Row | None:
    return conn.execute(
        """
        select * from vehicles
        where lower(trim(brand))=lower(trim(?)) and lower(trim(model))=lower(trim(?))
          and year_start=? and year_end=?
        order by id limit 1
        """,
        (brand, model, year_start, year_end),
    ).fetchone()


def ensure_vehicle(conn: sqlite3.Connection, item: dict, created_at: str) -> tuple[int, bool]:
    existing = find_vehicle(conn, item["brand"], item["model"], item["year_start"], item["year_end"])
    if existing:
        return int(existing["id"]), False
    cur = conn.execute(
        """
        insert into vehicles(
            brand,model,generation,chassis_code,year_start,year_end,engine_code,
            vehicle_type,notes,created_at,updated_at,image_url,fitment_object_type,source_url
        ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            item["brand"], item["model"], f"{item['year_start']}-{item['year_end']}", "",
            item["year_start"], item["year_end"], "", "Automotive", item["notes"],
            created_at, created_at, "", "Vehicle Specific", item["source_url"],
        ),
    )
    return int(cur.lastrowid), True


def ensure_alias(conn: sqlite3.Connection, alias: tuple, created_at: str) -> None:
    conn.execute(
        """
        insert into vehicle_alias(
            alias_name,standard_make,standard_model,alias_type,confidence,note,created_at,updated_at
        ) values(?,?,?,?,?,?,?,?)
        on conflict(alias_name,alias_type) do update set
            standard_make=excluded.standard_make,
            standard_model=excluded.standard_model,
            confidence=excluded.confidence,
            note=excluded.note,
            updated_at=excluded.updated_at
        """,
        (*alias, created_at, created_at),
    )


def ensure_fitment(conn: sqlite3.Connection, item: dict, vehicle_id: int, created_at: str) -> tuple[int, bool]:
    existing = conn.execute(
        """
        select id from asin_fitments
        where upper(asin)=? and vehicle_id=? and year_start=? and year_end=?
          and lower(trim(coalesce(trim,'')))=lower(trim(?))
        order by id limit 1
        """,
        (item["asin"], vehicle_id, item["year_start"], item["year_end"], item["trim"]),
    ).fetchone()
    note = f"{item['note']} Source workbook: {SOURCE_FILE}"
    values = (
        item["brand"], item["model"], f"{item['year_start']}-{item['year_end']}", "",
        item["year_start"], item["year_end"], item["engine"], item["trim"], "High",
        SOURCE_LABEL, note, "Imported", created_at,
    )
    if existing:
        conn.execute(
            """
            update asin_fitments
            set brand=?,model=?,generation=?,chassis_code=?,year_start=?,year_end=?,
                engine_code=?,trim=?,fitment_confidence=?,fitment_source=?,fitment_note=?,
                verified_status=?,updated_at=?
            where id=?
            """,
            (*values, int(existing["id"])),
        )
        return int(existing["id"]), False
    cur = conn.execute(
        """
        insert into asin_fitments(
            asin,vehicle_id,brand,model,generation,chassis_code,year_start,year_end,
            engine_code,trim,fitment_confidence,fitment_source,fitment_note,
            verified_status,created_at,updated_at
        ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (item["asin"], vehicle_id, *values[:-1], created_at, created_at),
    )
    return int(cur.lastrowid), True


def preview() -> dict:
    with connect() as conn:
        return {
            "database": str(DB_PATH),
            "source_file": SOURCE_FILE,
            "planned_vehicle_additions": [
                item for item in NEW_VEHICLES
                if not find_vehicle(conn, item["brand"], item["model"], item["year_start"], item["year_end"])
            ],
            "planned_fitments": FITMENTS,
            "existing_fitments_for_asins": [
                dict(row) for row in conn.execute(
                    "select * from asin_fitments where upper(asin) in ('B0CDM8H4CD','B0CDM85B4W','B0CDM76TKC') order by asin,id"
                )
            ],
        }


def apply_import() -> dict:
    backup = snapshot_database()
    created_at = stamp()
    created_vehicle_ids: list[int] = []
    created_fitment_ids: list[int] = []
    fitment_ids: list[int] = []
    with connect() as conn:
        conn.execute("begin immediate")
        for vehicle in NEW_VEHICLES:
            vehicle_id, created = ensure_vehicle(conn, vehicle, created_at)
            if created:
                created_vehicle_ids.append(vehicle_id)
        for alias in ALIASES:
            ensure_alias(conn, alias, created_at)
        for item in FITMENTS:
            vehicle = find_vehicle(
                conn, item["brand"], item["model"], item["vehicle_year_start"], item["vehicle_year_end"]
            )
            if not vehicle:
                raise RuntimeError(
                    f"Canonical vehicle missing: {item['brand']} {item['model']} "
                    f"{item['vehicle_year_start']}-{item['vehicle_year_end']}"
                )
            fitment_id, created = ensure_fitment(conn, item, int(vehicle["id"]), created_at)
            fitment_ids.append(fitment_id)
            if created:
                created_fitment_ids.append(fitment_id)
        conn.commit()

    with connect() as conn:
        marks = ",".join("?" for _ in fitment_ids)
        saved_fitments = [
            dict(row) for row in conn.execute(
                f"""
                select af.id,af.asin,af.vehicle_id,v.brand as vehicle_brand,v.model as vehicle_model,
                       v.year_start as vehicle_year_start,v.year_end as vehicle_year_end,
                       af.year_start,af.year_end,af.engine_code,af.trim,af.fitment_source,af.verified_status
                from asin_fitments af join vehicles v on v.id=af.vehicle_id
                where af.id in ({marks}) order by af.asin,v.brand,v.model,af.year_start,af.trim
                """,
                tuple(fitment_ids),
            )
        ]
        duplicate_groups = [
            dict(row) for row in conn.execute(
                """
                select upper(asin) as asin,vehicle_id,year_start,year_end,lower(trim(coalesce(trim,''))) as trim_key,count(*) as n
                from asin_fitments
                where upper(asin) in ('B0CDM8H4CD','B0CDM85B4W','B0CDM76TKC')
                group by upper(asin),vehicle_id,year_start,year_end,lower(trim(coalesce(trim,'')))
                having count(*)>1
                """
            )
        ]
        integrity = conn.execute("pragma integrity_check").fetchone()[0]
    return {
        "database": str(DB_PATH),
        "backup": str(backup),
        "backup_size": backup.stat().st_size,
        "created_vehicle_ids": created_vehicle_ids,
        "created_fitment_ids": created_fitment_ids,
        "saved_fitments": saved_fitments,
        "duplicate_groups": duplicate_groups,
        "integrity_check": integrity,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    result = apply_import() if args.apply else preview()
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
