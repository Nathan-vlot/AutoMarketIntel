from __future__ import annotations

import argparse
import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "production" / "prod.sqlite"
BACKUP_DIR = DB_PATH.parent / "database_backups"
ASIN = "B0FRS4J7MC"
SOURCE_FILE = r"C:\Users\admin\Documents\Zi_Files\B0FRS4J7MC_适配车型.xlsx"
OFFICIAL_SOURCE = "https://parts.chevrolet.com/product/gm-genuine-parts-sparkplug-wire-kit-19431551"
PLATFORM_NAME = "GM V8 Coil-Near-Plug Ignition (LS/LT)"


def fitment(brand, model, years, engine, family, generation="", trim="V8 gasoline only", confidence="Medium"):
    return {
        "brand": brand,
        "model": model,
        "year_start": years[0],
        "year_end": years[1],
        "engine": engine,
        "family": family,
        "generation": generation or family,
        "trim": trim,
        "confidence": confidence,
    }


FITMENTS = [
    fitment("Chevrolet", "Silverado 1500", (1999, 2013), "4.8L / 5.3L / 6.0L / 6.2L V8", "LS/Vortec Gen III-IV"),
    fitment("Chevrolet", "Silverado 1500", (2014, 2024), "5.3L / 6.2L V8", "LT/EcoTec3 Gen V", confidence="High"),
    fitment("Chevrolet", "Silverado 1500 HD", (2001, 2006), "6.0L V8", "LS/Vortec Gen III"),
    fitment("Chevrolet", "Silverado 2500 HD", (2001, 2019), "6.0L gasoline V8", "LS/Vortec Gen III-IV", trim="6.0L gasoline only; excludes diesel and 8.1L"),
    fitment("Chevrolet", "Silverado 3500 HD", (2001, 2019), "6.0L gasoline V8", "LS/Vortec Gen III-IV", trim="6.0L gasoline only; excludes diesel and 8.1L"),
    fitment("Chevrolet", "Suburban 1500", (2000, 2014), "5.3L / 6.0L V8", "LS/Vortec Gen III-IV"),
    fitment("Chevrolet", "Suburban 2500", (2000, 2013), "6.0L V8", "LS/Vortec Gen III-IV", trim="6.0L gasoline only; excludes 8.1L"),
    fitment("Chevrolet", "Suburban", (2015, 2025), "5.3L / 6.2L V8", "LT/EcoTec3 Gen V", confidence="High"),
    fitment("Chevrolet", "Tahoe", (2000, 2014), "4.8L / 5.3L / 6.0L / 6.2L V8", "LS/Vortec Gen III-IV"),
    fitment("Chevrolet", "Tahoe", (2015, 2025), "5.3L / 6.2L V8", "LT/EcoTec3 Gen V", confidence="High"),
    fitment("Chevrolet", "Avalanche 1500", (2002, 2013), "5.3L / 6.0L V8", "LS/Vortec Gen III-IV"),
    fitment("Chevrolet", "Express 1500", (2003, 2014), "4.8L / 5.3L / 6.0L V8", "LS/Vortec Gen III-IV"),
    fitment("Chevrolet", "Express 2500", (2003, 2020), "4.8L / 6.0L gasoline V8", "LS/Vortec Gen III-IV", trim="Gasoline V8 only; excludes diesel and V6"),
    fitment("Chevrolet", "Express 3500", (2003, 2020), "4.8L / 6.0L gasoline V8", "LS/Vortec Gen III-IV", trim="Gasoline V8 only; excludes diesel and V6"),
    fitment("Chevrolet", "Corvette", (1997, 2004), "5.7L LS1 / LS6 V8", "LS Gen III", generation="C5", trim="C5 V8"),
    fitment("Chevrolet", "Corvette", (2005, 2013), "6.0L / 6.2L / 7.0L LS-family V8", "LS Gen IV", generation="C6", trim="C6 V8"),
    fitment("Chevrolet", "Corvette", (2014, 2019), "6.2L LT1 / LT4 / LT5 V8", "LT Gen V", generation="C7", trim="C7 V8", confidence="High"),
    fitment("Chevrolet", "Camaro", (1998, 2002), "5.7L LS1 V8", "LS Gen III", generation="4th Gen", trim="V8 only"),
    fitment("Chevrolet", "Camaro", (2010, 2015), "6.2L / 7.0L LS-family V8", "LS Gen IV", generation="5th Gen", trim="SS / ZL1 / Z/28 V8"),
    fitment("Chevrolet", "Camaro", (2016, 2019), "6.2L LT1 / LT4 V8", "LT Gen V", generation="6th Gen", trim="LT1 / SS / ZL1 V8", confidence="High"),
    fitment("Chevrolet", "Impala", (2006, 2009), "5.3L LS4 V8", "LS4 Gen IV", trim="SS 5.3L V8 only"),
    fitment("Chevrolet", "TrailBlazer", (2006, 2008), "5.3L / 6.0L LS-family V8", "LS/Vortec Gen IV", trim="V8 models / SS only; excludes 4.2L I6"),
    fitment("Chevrolet", "Monte Carlo", (2006, 2007), "5.3L LS4 V8", "LS4 Gen IV", trim="SS 5.3L V8 only"),
    fitment("Chevrolet", "SSR", (2003, 2006), "5.3L / 6.0L LS-family V8", "LS Gen III-IV", trim="Corrected from workbook 2006-2007"),
    fitment("GMC", "Sierra 1500", (1999, 2013), "4.8L / 5.3L / 6.0L / 6.2L V8", "LS/Vortec Gen III-IV"),
    fitment("GMC", "Sierra 1500", (2014, 2024), "5.3L / 6.2L V8", "LT/EcoTec3 Gen V", confidence="High"),
    fitment("GMC", "Sierra 2500 HD", (2001, 2019), "6.0L gasoline V8", "LS/Vortec Gen III-IV", trim="6.0L gasoline only; excludes diesel and 8.1L"),
    fitment("GMC", "Sierra 3500 HD", (2001, 2019), "6.0L gasoline V8", "LS/Vortec Gen III-IV", trim="6.0L gasoline only; excludes diesel and 8.1L"),
    fitment("GMC", "Yukon", (2000, 2014), "4.8L / 5.3L / 6.0L / 6.2L V8", "LS/Vortec Gen III-IV"),
    fitment("GMC", "Yukon", (2015, 2025), "5.3L / 6.2L V8", "LT/EcoTec3 Gen V", confidence="High"),
    fitment("GMC", "Yukon XL", (2000, 2014), "5.3L / 6.0L / 6.2L V8", "LS/Vortec Gen III-IV"),
    fitment("GMC", "Yukon XL", (2015, 2025), "5.3L / 6.2L V8", "LT/EcoTec3 Gen V", confidence="High"),
    fitment("GMC", "Savana 1500", (2003, 2014), "4.8L / 5.3L V8", "LS/Vortec Gen III-IV"),
    fitment("GMC", "Savana 2500", (2003, 2020), "4.8L / 6.0L gasoline V8", "LS/Vortec Gen III-IV", trim="Gasoline V8 only; excludes diesel and V6"),
    fitment("GMC", "Savana 3500", (2003, 2020), "4.8L / 6.0L gasoline V8", "LS/Vortec Gen III-IV", trim="Gasoline V8 only; excludes diesel and V6"),
    fitment("GMC", "Envoy", (2005, 2008), "5.3L LS-family V8", "LS/Vortec Gen IV", trim="5.3L V8 only; excludes 4.2L I6"),
    fitment("Cadillac", "Escalade", (2002, 2014), "5.3L / 6.0L / 6.2L LS-family V8", "LS/Vortec Gen III-IV"),
    fitment("Cadillac", "Escalade", (2015, 2025), "6.2L LT-family V8", "LT/EcoTec3 Gen V", confidence="High"),
    fitment("Cadillac", "Escalade ESV", (2003, 2014), "6.0L / 6.2L LS-family V8", "LS/Vortec Gen III-IV"),
    fitment("Cadillac", "Escalade ESV", (2015, 2019), "6.2L LT-family V8", "LT/EcoTec3 Gen V", confidence="High"),
    fitment("Cadillac", "Escalade EXT", (2002, 2013), "6.0L / 6.2L LS-family V8", "LS/Vortec Gen III-IV"),
    fitment("Buick", "Rainier", (2004, 2007), "5.3L LS-family V8", "LS/Vortec Gen III-IV", trim="5.3L V8 only; excludes 4.2L I6"),
    fitment("Buick", "LaCrosse", (2008, 2009), "5.3L LS4 V8", "LS4 Gen IV", trim="Super 5.3L V8 only"),
    fitment("Hummer", "H2", (2003, 2009), "6.0L / 6.2L LS-family V8", "LS/Vortec Gen III-IV"),
    fitment("Hummer", "H3", (2008, 2009), "5.3L LS-family V8", "LS/Vortec Gen IV", trim="Alpha 5.3L V8 only; excludes I5"),
    fitment("Pontiac", "GTO", (2005, 2006), "6.0L LS2 V8", "LS Gen IV", trim="6.0L V8"),
    fitment("Pontiac", "Grand Prix", (2005, 2008), "5.3L LS4 V8", "LS4 Gen IV", trim="GXP 5.3L V8 only"),
]


ALIASES = {
    "Silverado 1500": ["Silverado1500"], "Silverado 1500 HD": ["Silverado1500HD"],
    "Silverado 2500 HD": ["Silverado2500HD"], "Silverado 3500 HD": ["Silverado3500HD"],
    "Sierra 1500": ["Sierra1500"], "Sierra 2500 HD": ["Sierra2500HD"], "Sierra 3500 HD": ["Sierra3500HD"],
    "Yukon XL": ["YukonXL"], "Escalade ESV": ["EscaladeESV"], "Escalade EXT": ["EscaladeEXT"],
    "Grand Prix": ["GrandPrix"], "Monte Carlo": ["MonteCarlo"], "TrailBlazer": ["Trailblazer"],
}


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma foreign_keys=on")
    return conn


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


def engine_tokens(value: str) -> set[str]:
    return set(re.findall(r"\d+\.\d+l|ls\d|lt\d|l\d{2}", str(value or "").lower()))


def compatible_vehicle(row: sqlite3.Row, item: dict) -> bool:
    if normalize(row["brand"]) != normalize(item["brand"]) or normalize(row["model"]) != normalize(item["model"]):
        return False
    if row["year_start"] is None or row["year_end"] is None:
        return False
    if int(row["year_start"]) > item["year_start"] or int(row["year_end"]) < item["year_end"]:
        return False
    existing_engine = str(row["engine_code"] or "").strip()
    if not existing_engine:
        return True
    return bool(engine_tokens(existing_engine) & engine_tokens(item["engine"]))


def find_vehicle(conn: sqlite3.Connection, item: dict) -> sqlite3.Row | None:
    rows = conn.execute(
        "select * from vehicles where lower(coalesce(brand,''))=lower(?) and lower(coalesce(model,''))=lower(?)",
        (item["brand"], item["model"]),
    ).fetchall()
    candidates = [row for row in rows if compatible_vehicle(row, item)]
    return min(candidates, key=lambda row: (int(row["year_end"]) - int(row["year_start"]), int(row["id"]))) if candidates else None


def snapshot_database() -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    path = BACKUP_DIR / f"prod_before_b0frs4j7mc_fitments_{datetime.now().strftime('%Y%m%d_%H%M%S')}.sqlite"
    with connect() as source, sqlite3.connect(path) as destination:
        source.backup(destination)
    with sqlite3.connect(path) as check:
        if check.execute("pragma integrity_check").fetchone()[0] != "ok":
            raise RuntimeError(f"Backup integrity check failed: {path}")
    return path


def ensure_vehicle(conn: sqlite3.Connection, item: dict, stamp: str) -> tuple[int, bool]:
    existing = find_vehicle(conn, item)
    if existing:
        return int(existing["id"]), False
    note = (
        f"Direct fitment import for {ASIN}; corrected from broad company-AI workbook range. "
        f"Engine family: {item['family']}. Source workbook: {Path(SOURCE_FILE).name}. "
        f"GM OE 19431551 cross-check: {OFFICIAL_SOURCE}"
    )
    cursor = conn.execute(
        """
        insert into vehicles(
            brand,model,generation,chassis_code,year_start,year_end,engine_code,vehicle_type,notes,
            created_at,updated_at,fitment_object_type,platform_name,manufacturer,engine_family,
            ignition_system,fitment_note,source_url
        ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            item["brand"], item["model"], item["generation"], "", item["year_start"], item["year_end"],
            item["engine"], "Automotive", note, stamp, stamp, "Vehicle Specific", PLATFORM_NAME,
            "General Motors", item["family"], "Coil-near-plug with short spark plug leads",
            item["trim"], OFFICIAL_SOURCE,
        ),
    )
    return int(cursor.lastrowid), True


def ensure_alias(conn: sqlite3.Connection, alias: str, make: str, model: str, stamp: str) -> bool:
    existing = conn.execute(
        "select id from vehicle_alias where lower(alias_name)=lower(?) and lower(standard_make)=lower(?) and lower(standard_model)=lower(?) limit 1",
        (alias, make, model),
    ).fetchone()
    note = f"Canonical spelling maintained by direct import for {ASIN}."
    if existing:
        conn.execute("update vehicle_alias set confidence=1.0,note=?,updated_at=? where id=?", (note, stamp, int(existing["id"])))
        return False
    conn.execute(
        "insert into vehicle_alias(alias_name,standard_make,standard_model,alias_type,confidence,note,created_at,updated_at) values(?,?,?,?,?,?,?,?)",
        (alias, make, model, "direct_import", 1.0, note, stamp, stamp),
    )
    return True


def ensure_platform(conn: sqlite3.Connection, stamp: str) -> tuple[int, bool]:
    row = conn.execute("select id from platforms where lower(platform_name)=lower(?) limit 1", (PLATFORM_NAME,)).fetchone()
    if row:
        return int(row["id"]), False
    cursor = conn.execute(
        """
        insert into platforms(
            platform_type,platform_name,manufacturer,platform_family,platform_codes,system_type,
            year_start,year_end,representative_vehicles,notes,platform_description,created_at,updated_at
        ) values(?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            "Ignition System Platform", PLATFORM_NAME, "General Motors",
            "GM Small Block V8 Gen III / IV / V", "LS / Vortec / LS4 / LT / EcoTec3",
            "Coil-near-plug ignition using eight short spark plug leads", 1997, 2025,
            "Silverado/Sierra; Tahoe/Yukon; Corvette; Camaro; Escalade; LS4 transverse applications",
            "This is a cross-generation ignition-interface platform, not an assertion that every vehicle is an LS engine.",
            "Groups compatible short spark-plug-wire applications spanning older LS/Vortec and newer LT/EcoTec3 engines. Exact wire length, boot angle, engine RPO and trim remain product-specific.",
            stamp, stamp,
        ),
    )
    return int(cursor.lastrowid), True


def ensure_fitment(conn: sqlite3.Connection, vehicle_id: int, item: dict, stamp: str) -> tuple[int, bool]:
    existing = conn.execute(
        """
        select id from asin_fitments
        where upper(asin)=? and vehicle_id=? and year_start=? and year_end=?
          and lower(coalesce(engine_code,''))=lower(?) and lower(coalesce(trim,''))=lower(?)
        limit 1
        """,
        (ASIN, vehicle_id, item["year_start"], item["year_end"], item["engine"], item["trim"]),
    ).fetchone()
    note = (
        f"{item['family']} application. Workbook range was split at the LS-to-LT boundary and corrected to V8-only scope. "
        "ASIN claims both 9748HH and 19431551 replacement scopes; confirm engine RPO, lead length and boot angle before final sale. "
        f"Official GM 19431551 reference: {OFFICIAL_SOURCE}"
    )
    values = (
        item["brand"], item["model"], item["generation"], "", item["year_start"], item["year_end"],
        item["engine"], item["trim"], item["confidence"],
        f"Company AI workbook {Path(SOURCE_FILE).name} + GM OE cross-check", note, "Imported", stamp,
    )
    if existing:
        conn.execute(
            """
            update asin_fitments set brand=?,model=?,generation=?,chassis_code=?,year_start=?,year_end=?,engine_code=?,trim=?,
                fitment_confidence=?,fitment_source=?,fitment_note=?,verified_status=?,updated_at=? where id=?
            """,
            (*values, int(existing["id"])),
        )
        return int(existing["id"]), False
    cursor = conn.execute(
        """
        insert into asin_fitments(
            asin,vehicle_id,brand,model,generation,chassis_code,year_start,year_end,engine_code,trim,
            fitment_confidence,fitment_source,fitment_note,verified_status,created_at,updated_at
        ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (ASIN, vehicle_id, *values[:-1], stamp, stamp),
    )
    return int(cursor.lastrowid), True


def preview() -> dict:
    with connect() as conn:
        matched = sum(1 for item in FITMENTS if find_vehicle(conn, item))
        parc_models = 0
        for item in FITMENTS:
            if conn.execute(
                "select 1 from vehicle_parc_reference where lower(make)=lower(?) and lower(model) like lower(?) limit 1",
                (item["brand"], f"%{item['model']}%"),
            ).fetchone():
                parc_models += 1
        return {
            "database": str(DB_PATH), "asin": ASIN, "planned_fitments": len(FITMENTS),
            "existing_vehicle_matches": matched, "new_vehicle_rows_needed": len(FITMENTS) - matched,
            "company_parc_matches": parc_models,
            "existing_asin_fitments": conn.execute("select count(*) from asin_fitments where upper(asin)=?", (ASIN,)).fetchone()[0],
            "existing_platform_fitments": conn.execute("select count(*) from asin_platform_fitments where upper(asin)=?", (ASIN,)).fetchone()[0],
        }


def apply_import() -> dict:
    backup = snapshot_database()
    stamp = now()
    created_vehicles = 0
    created_fitments = 0
    created_aliases = 0
    linked_vehicle_ids: set[int] = set()
    fitment_ids: list[int] = []
    with connect() as conn:
        conn.execute("begin immediate")
        try:
            platform_id, platform_created = ensure_platform(conn, stamp)
            for item in FITMENTS:
                vehicle_id, vehicle_created = ensure_vehicle(conn, item, stamp)
                linked_vehicle_ids.add(vehicle_id)
                created_vehicles += int(vehicle_created)
                fitment_id, fitment_created = ensure_fitment(conn, vehicle_id, item, stamp)
                fitment_ids.append(fitment_id)
                created_fitments += int(fitment_created)
                for alias in {f"{item['brand']} {item['model']}", f"{item['brand']}{item['model']}", *ALIASES.get(item["model"], [])}:
                    created_aliases += int(ensure_alias(conn, alias, item["brand"], item["model"], stamp))
                if not conn.execute("select id from platform_vehicle_links where platform_id=? and vehicle_id=? limit 1", (platform_id, vehicle_id)).fetchone():
                    conn.execute(
                        "insert into platform_vehicle_links(platform_id,vehicle_id,raw_vehicle_text,link_note,created_at,updated_at) values(?,?,?,?,?,?)",
                        (platform_id, vehicle_id, "", f"{ASIN}: {item['family']}; {item['trim']}", stamp, stamp),
                    )
            if not conn.execute("select id from asin_platform_fitments where upper(asin)=? and platform_id=? limit 1", (ASIN, platform_id)).fetchone():
                conn.execute(
                    """
                    insert into asin_platform_fitments(
                        asin,platform_id,platform_name,platform_type,fitment_confidence,fitment_source,
                        fitment_note,verified_status,created_at,updated_at
                    ) values(?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        ASIN, platform_id, PLATFORM_NAME, "Ignition System Platform", "Medium",
                        f"Company AI workbook {Path(SOURCE_FILE).name} + GM OE cross-check",
                        "Cross-generation short ignition-wire interface spanning LS/Vortec Gen III-IV and LT/EcoTec3 Gen V; not LS-only. Confirm engine RPO and lead geometry.",
                        "Imported", stamp, stamp,
                    ),
                )
            conn.execute(
                """
                insert into product_edits(
                    asin,custom_name,amazon_title,brand,modification_lane,vehicle_fitment,fitment_years,
                    fitment_models,replace_part_numbers,connector_type,notes,fitment_type,updated_at
                ) values(?,?,?,?,?,?,?,?,?,?,?,?,?)
                on conflict(asin) do update set
                    custom_name=excluded.custom_name,amazon_title=excluded.amazon_title,brand=excluded.brand,
                    modification_lane=excluded.modification_lane,vehicle_fitment=excluded.vehicle_fitment,
                    fitment_years=excluded.fitment_years,fitment_models=excluded.fitment_models,
                    replace_part_numbers=excluded.replace_part_numbers,connector_type=excluded.connector_type,
                    notes=excluded.notes,fitment_type=excluded.fitment_type,updated_at=excluded.updated_at
                """,
                (
                    ASIN, "Ozikutech GM V8 Spark Plug Ignition Wire Set (LS/LT)",
                    "High Performance Spark Plug Ignition Wires Set for GM V8 4.8L/5.3L/6.0L/6.2L",
                    "Ozikutech", "Ignition / Spark Plug Wire Sets",
                    "GM V8 coil-near-plug applications; LS/Vortec Gen III-IV and LT/EcoTec3 Gen V",
                    "1997-2025 by exact engine/trim", "Chevrolet / GMC / Cadillac / Buick / Hummer / Pontiac V8 applications",
                    "9748HH / 19431551", "Coil-near-plug short lead with snap-lock terminals",
                    "Not an LS-only product. The source workbook mixed older 9748HH LS/Vortec applications with newer 19431551 LT/EcoTec3 applications; ranges were split and V6/I4/diesel applications excluded.",
                    "vehicle_specific", stamp,
                ),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    with connect() as conn:
        saved = conn.execute(
            "select count(*) from asin_fitments where upper(asin)=?", (ASIN,)
        ).fetchone()[0]
        duplicate_fitments = [dict(row) for row in conn.execute(
            """
            select vehicle_id,year_start,year_end,lower(coalesce(engine_code,'')) engine_key,
                   lower(coalesce(trim,'')) trim_key,count(*) n
            from asin_fitments where upper(asin)=?
            group by vehicle_id,year_start,year_end,engine_key,trim_key having count(*)>1
            """,
            (ASIN,),
        )]
        duplicate_vehicles = [dict(row) for row in conn.execute(
            """
            select lower(brand) brand_key,lower(model) model_key,coalesce(year_start,-1) ys,coalesce(year_end,-1) ye,
                   lower(coalesce(engine_code,'')) engine_key,count(*) n
            from vehicles
            group by brand_key,model_key,ys,ye,engine_key having count(*)>1
            """
        )]
        platform = dict(conn.execute("select * from platforms where platform_name=?", (PLATFORM_NAME,)).fetchone())
        integrity = conn.execute("pragma integrity_check").fetchone()[0]
    return {
        "database": str(DB_PATH), "backup": str(backup), "asin": ASIN,
        "created_vehicle_rows": created_vehicles, "created_fitment_rows": created_fitments,
        "created_alias_rows": created_aliases, "total_fitments": saved,
        "linked_vehicle_ids": len(linked_vehicle_ids), "platform_created": platform_created,
        "platform": {"id": platform["id"], "name": platform["platform_name"], "family": platform["platform_family"]},
        "duplicate_asin_fitments": duplicate_fitments,
        "duplicate_vehicle_identity_count": len(duplicate_vehicles),
        "integrity_check": integrity,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    print(json.dumps(apply_import() if args.apply else preview(), ensure_ascii=False, indent=2))
