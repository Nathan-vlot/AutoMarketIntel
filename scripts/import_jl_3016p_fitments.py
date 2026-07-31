from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "production" / "prod.sqlite"
BACKUP_DIR = DB_PATH.parent / "database_backups"
UPLOAD_DIR = DB_PATH.parent / "uploads"
ASIN = "B09K81J689"
SOURCE_URL = "https://www.jlosc.com/JL-3-0-oil-separator-2011-2021-f-150-2-7l-3-5l-5-0l-18-20-expedition-passenger-side/"
SOURCE = "J&L official 3016P application table"

FITMENTS = [
    {"vehicle_id": 42, "brand": "Ford", "model": "F-150", "year_start": 2011, "year_end": 2014, "engine": "3.5L EcoBoost", "trim": ""},
    {"vehicle_id": 43, "brand": "Ford", "model": "F-150", "year_start": 2015, "year_end": 2020, "engine": "2.7L / 3.5L EcoBoost", "trim": ""},
    {"vehicle_id": 66, "brand": "Ford", "model": "F-150", "year_start": 2021, "year_end": 2026, "engine": "2.7L / 3.5L EcoBoost", "trim": "Excludes 3.5L PowerBoost"},
    {"vehicle_id": 43, "brand": "Ford", "model": "F-150", "year_start": 2017, "year_end": 2020, "engine": "3.5L EcoBoost", "trim": "Raptor"},
    {"vehicle_id": 66, "brand": "Ford", "model": "F-150", "year_start": 2021, "year_end": 2026, "engine": "3.5L EcoBoost", "trim": "Raptor"},
    {"vehicle_id": 95, "brand": "Ford", "model": "Expedition", "year_start": 2018, "year_end": 2021, "engine": "3.5L EcoBoost", "trim": ""},
]

CANCELLED_ATTACHMENT_FILES = [
    UPLOAD_DIR / "B0CDM8H4CD" / "attachments" / "K&N_81-0800_F150_Expedition_Installation.pdf",
    UPLOAD_DIR / "B0CDM85B4W" / "attachments" / "K&N_81-0801_Charger_Challenger_Installation.pdf",
    UPLOAD_DIR / "B0CDM76TKC" / "attachments" / "K&N_81-0802_Mustang_GT_Installation.pdf",
]


def connect(path: Path = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma foreign_keys=on")
    return conn


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def snapshot_database() -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target = BACKUP_DIR / f"prod_before_jl_3016p_fitments_{datetime.now().strftime('%Y%m%d_%H%M%S')}.sqlite"
    with connect() as source, sqlite3.connect(target) as destination:
        source.backup(destination)
    with sqlite3.connect(target) as check:
        if check.execute("pragma integrity_check").fetchone()[0] != "ok":
            raise RuntimeError(f"Backup integrity check failed: {target}")
    return target


def ensure_fitment(conn: sqlite3.Connection, item: dict, updated_at: str) -> int:
    vehicle = conn.execute("select * from vehicles where id=?", (item["vehicle_id"],)).fetchone()
    if not vehicle or vehicle["brand"] != item["brand"] or vehicle["model"] != item["model"]:
        raise RuntimeError(f"Canonical vehicle mismatch for vehicle_id={item['vehicle_id']}")
    if item["year_start"] < int(vehicle["year_start"]) or item["year_end"] > int(vehicle["year_end"]):
        raise RuntimeError(f"Fitment range exceeds canonical vehicle row {item['vehicle_id']}")
    existing = conn.execute(
        """
        select id from asin_fitments
        where upper(asin)=? and vehicle_id=? and year_start=? and year_end=?
          and lower(trim(coalesce(trim,'')))=lower(trim(?))
        order by id limit 1
        """,
        (ASIN, item["vehicle_id"], item["year_start"], item["year_end"], item["trim"]),
    ).fetchone()
    note = (
        "J&L 3016P EcoBoost-specific fitment. Black/silver variations share the same vehicle fitment. "
        "Do not apply this ASIN to 5.0L V8. 2021-2026 F-150 3.5L PowerBoost uses J&L 3028P. "
        f"Official source: {SOURCE_URL}"
    )
    values = (
        item["brand"], item["model"], f"{item['year_start']}-{item['year_end']}", "",
        item["year_start"], item["year_end"], item["engine"], item["trim"], "High", SOURCE,
        note, "Imported", updated_at,
    )
    if existing:
        conn.execute(
            """
            update asin_fitments
            set brand=?,model=?,generation=?,chassis_code=?,year_start=?,year_end=?,engine_code=?,trim=?,
                fitment_confidence=?,fitment_source=?,fitment_note=?,verified_status=?,updated_at=?
            where id=?
            """,
            (*values, int(existing["id"])),
        )
        return int(existing["id"])
    cur = conn.execute(
        """
        insert into asin_fitments(
            asin,vehicle_id,brand,model,generation,chassis_code,year_start,year_end,engine_code,trim,
            fitment_confidence,fitment_source,fitment_note,verified_status,created_at,updated_at
        ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (ASIN, item["vehicle_id"], *values[:-1], updated_at, updated_at),
    )
    return int(cur.lastrowid)


def apply_import() -> dict:
    backup = snapshot_database()
    updated_at = now()
    with connect() as conn:
        conn.execute("begin immediate")
        fitment_ids = [ensure_fitment(conn, item, updated_at) for item in FITMENTS]
        note = (
            "J&L 3016P EcoBoost专用：F-150 2.7L 2015-2026；F-150 3.5L 2011-2026（不含PowerBoost）；"
            "F-150 Raptor 3.5L 2017-2026；Expedition 3.5L 2018-2021。"
            "黑色/银色变体仅颜色不同，适配一致；5.0L V8需使用其他J&L型号。容量3oz，美国制造。"
        )
        conn.execute(
            """
            update product_edits
            set custom_name=?,amazon_title=?,brand=?,vehicle_fitment=?,fitment_years=?,fitment_models=?,
                material=?,connector_type=?,notes=?,fitment_type='vehicle_specific',updated_at=?
            where upper(asin)=?
            """,
            (
                "J&L 3016P Oil Separator 3.0 EcoBoost (Black)",
                "J&L Oil Separator 3.0 Passenger Side for Ford F-150 EcoBoost / Raptor / Expedition (Black)",
                "J&L Oil Separator Co.",
                "Ford F-150 2011-2026; F-150 Raptor 2017-2026; Ford Expedition 2018-2021",
                "2011-2026（按发动机区分）",
                "F-150 2.7L/3.5L EcoBoost; Raptor 3.5L EcoBoost; Expedition 3.5L EcoBoost",
                "Solid 6061 billet aluminum",
                "OEM-style quick-connect PCV fittings",
                note,
                updated_at,
                ASIN,
            ),
        )
        table_exists = conn.execute(
            "select 1 from sqlite_master where type='table' and name='asin_attachments'"
        ).fetchone()
        cancelled_attachment_rows = 0
        if table_exists:
            cancelled_attachment_rows = conn.execute(
                "delete from asin_attachments where upper(asin) in ('B0CDM8H4CD','B0CDM85B4W','B0CDM76TKC')"
            ).rowcount
            if conn.execute("select count(*) from asin_attachments").fetchone()[0] == 0:
                conn.execute("drop table asin_attachments")
        conn.commit()

    removed_files: list[str] = []
    for path in CANCELLED_ATTACHMENT_FILES:
        resolved = path.resolve()
        if UPLOAD_DIR.resolve() not in resolved.parents:
            raise RuntimeError(f"Refusing to remove attachment outside upload root: {resolved}")
        if resolved.is_file():
            resolved.unlink()
            removed_files.append(str(resolved))
        parent = resolved.parent
        if parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()

    with connect() as conn:
        marks = ",".join("?" for _ in fitment_ids)
        saved = [
            dict(row) for row in conn.execute(
                f"""
                select af.id,af.asin,v.brand as vehicle_brand,v.model as vehicle_model,
                       af.year_start,af.year_end,af.engine_code,af.trim,af.fitment_source
                from asin_fitments af join vehicles v on v.id=af.vehicle_id
                where af.id in ({marks}) order by af.year_start,af.trim
                """,
                tuple(fitment_ids),
            )
        ]
        duplicates = [
            dict(row) for row in conn.execute(
                """
                select vehicle_id,year_start,year_end,lower(trim(coalesce(trim,''))) trim_key,count(*) n
                from asin_fitments where upper(asin)=?
                group by vehicle_id,year_start,year_end,lower(trim(coalesce(trim,''))) having count(*)>1
                """,
                (ASIN,),
            )
        ]
        edit = dict(conn.execute(
            "select asin,custom_name,vehicle_fitment,fitment_years,fitment_models,material,connector_type,notes from product_edits where upper(asin)=?",
            (ASIN,),
        ).fetchone())
        integrity = conn.execute("pragma integrity_check").fetchone()[0]
    return {
        "database": str(DB_PATH),
        "backup": str(backup),
        "fitments": saved,
        "product_edit": edit,
        "duplicate_groups": duplicates,
        "cancelled_attachment_rows_removed": cancelled_attachment_rows,
        "cancelled_attachment_files_removed": removed_files,
        "integrity_check": integrity,
    }


if __name__ == "__main__":
    print(json.dumps(apply_import(), ensure_ascii=False, indent=2))
