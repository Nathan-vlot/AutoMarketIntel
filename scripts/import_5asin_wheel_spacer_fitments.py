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
SOURCE_NAME = "5个轮毂垫片适配汇总.xlsx"


def target(asin: str, make: str, model: str, start: int, end: int, spec: str, *, generation: str = "", chassis: str = "", trim: str = "", note: str = "", confidence: str = "High") -> dict:
    return {
        "asin": asin,
        "make": make,
        "model": model,
        "year_start": start,
        "year_end": end,
        "generation": generation or f"{start}-{end}",
        "chassis_code": chassis,
        "trim": trim,
        "spec": spec,
        "note": note,
        "confidence": confidence,
    }


GM_SPEC = '6x5.5" / 78.1mm / M14x1.5 / 1.5in'
TOYOTA_SPEC = '6x5.5" / 106mm / M12x1.5 / 1.5in'
FORD_6_SPEC = "6x135mm / 87.1mm / M14x1.5 / 1.5in"
SUBARU_SPEC = "5x100mm / M12x1.25 / 1in"
FORD_JEEP_SPEC = '5x4.5" / 82.5mm / 1/2-20 / 1in'


TARGETS = [
    target("B083FD7NMY", "Chevrolet", "Silverado 1500", 1999, 2026, GM_SPEC, note="BSR #1 source sample"),
    target("B083FD7NMY", "Chevrolet", "Tahoe", 1995, 2026, GM_SPEC, trim="4WD", note="Source model 'Tahoe 4WD' normalized to model Tahoe; 4WD kept as trim."),
    target("B083FD7NMY", "Chevrolet", "Suburban 1500", 2000, 2014, GM_SPEC),
    target("B083FD7NMY", "Chevrolet", "Avalanche", 2002, 2013, GM_SPEC, note="Source 'Avalanche / Avalanche 1500' normalized to company model family Avalanche."),
    target("B083FD7NMY", "Chevrolet", "Express 1500", 2003, 2014, GM_SPEC),
    target("B083FD7NMY", "GMC", "Sierra 1500", 1999, 2026, GM_SPEC),
    target("B083FD7NMY", "GMC", "Yukon", 2000, 2026, GM_SPEC),
    target("B083FD7NMY", "GMC", "Savana 1500", 2003, 2014, GM_SPEC),
    target("B083FD7NMY", "Cadillac", "Escalade", 1999, 2026, GM_SPEC),

    target("B06VWQHDTD", "Toyota", "Tacoma", 2002, 2023, TOYOTA_SPEC, trim="4WD / PreRunner", note="Not compatible with S-Runner or X-Runner."),
    target("B06VWQHDTD", "Toyota", "4Runner", 1996, 2023, TOYOTA_SPEC, note="Not compatible with 2024+."),
    target("B06VWQHDTD", "Toyota", "FJ Cruiser", 2007, 2022, TOYOTA_SPEC, note="Global production scope; USA sales ended earlier.", confidence="Medium"),
    target("B06VWQHDTD", "Toyota", "Fortuner", 2005, 2019, TOYOTA_SPEC, note="Non-USA model; retain source fitment but no USA parc coverage.", confidence="Medium"),
    target("B06VWQHDTD", "Toyota", "Sequoia", 2001, 2007, TOYOTA_SPEC),
    target("B06VWQHDTD", "Toyota", "Tundra", 2000, 2006, TOYOTA_SPEC),
    target("B06VWQHDTD", "Toyota", "Ventury", 2005, 2019, TOYOTA_SPEC, note="Source began at 2004; normalized to documented Toyota Ventury production beginning 2005.", confidence="Medium"),
    target("B06VWQHDTD", "Lexus", "GX 470", 2003, 2009, TOYOTA_SPEC, chassis="J120", note="Split from source Lexus GX460/GX470/GX400 family."),
    target("B06VWQHDTD", "Lexus", "GX 460", 2010, 2019, TOYOTA_SPEC, chassis="J150", note="Split from source Lexus GX460/GX470/GX400 family."),
    target("B06VWQHDTD", "Lexus", "GX 400", 2012, 2019, TOYOTA_SPEC, chassis="J150", note="Split from source Lexus GX460/GX470/GX400 family; non-USA variant.", confidence="Medium"),

    target("B083FCGNJW", "Ford", "F-150", 2015, 2026, FORD_6_SPEC, note="BSR #2; not compatible with 2014 or earlier M14x2.0 vehicles."),
    target("B083FCGNJW", "Ford", "Expedition", 2015, 2024, FORD_6_SPEC),
    target("B083FCGNJW", "Lincoln", "Navigator", 2015, 2025, FORD_6_SPEC),

    target("B083NYQPC1", "Subaru", "Outback", 2000, 2014, SUBARU_SPEC),
    target("B083NYQPC1", "Subaru", "Forester", 1998, 2018, SUBARU_SPEC),
    target("B083NYQPC1", "Subaru", "Impreza", 1992, 2019, SUBARU_SPEC, note="Includes Outback Sport Wagon/Sport where equipped with 5x100."),
    target("B083NYQPC1", "Subaru", "WRX", 1992, 2014, SUBARU_SPEC, note="Split from source Impreza/WRX/WRX STI family; source limit retained."),
    target("B083NYQPC1", "Subaru", "WRX STI", 1994, 2004, SUBARU_SPEC, note="Source listed 1992-2004; normalized to actual STI production beginning 1994.", confidence="Medium"),
    target("B083NYQPC1", "Subaru", "Crosstrek", 2013, 2019, SUBARU_SPEC),
    target("B083NYQPC1", "Subaru", "XV Crosstrek", 2013, 2016, SUBARU_SPEC, note="Split from source Crosstrek/XV Crosstrek family."),
    target("B083NYQPC1", "Subaru", "Legacy", 1990, 2014, SUBARU_SPEC),
    target("B083NYQPC1", "Subaru", "Baja", 2003, 2006, SUBARU_SPEC, note="Corrected source/vendor typo 2012-2019 using company vehicle parc reference 2003-2006.", confidence="Medium"),
    target("B083NYQPC1", "Scion", "FR-S", 2012, 2016, SUBARU_SPEC),
    target("B083NYQPC1", "Saab", "9-2X", 2005, 2006, SUBARU_SPEC),

    target("B012W6Q7OM", "Ford", "Mustang", 1994, 2014, FORD_JEEP_SPEC, trim="Includes Mach 1 2003-2004"),
    target("B012W6Q7OM", "Ford", "Explorer", 1991, 2018, FORD_JEEP_SPEC, note="Source began at 1990; normalized to Explorer model years beginning 1991.", confidence="Medium"),
    target("B012W6Q7OM", "Ford", "Ranger", 1983, 2011, FORD_JEEP_SPEC, note="Source 1982-2012 normalized to North American Ranger model years and company parc coverage.", confidence="Medium"),
    target("B012W6Q7OM", "Ford", "Edge", 2007, 2014, FORD_JEEP_SPEC, note="Retained from supplied company-AI fitment sheet; verify vehicle stud/thread before purchase.", confidence="Medium"),
    target("B012W6Q7OM", "Ford", "Crown Victoria", 1992, 2011, FORD_JEEP_SPEC, note="Source began at 1991; normalized to Crown Victoria model years beginning 1992.", confidence="Medium"),
    target("B012W6Q7OM", "Ford", "Bronco II", 1984, 1990, FORD_JEEP_SPEC, note="Corrected source 'Bronco 1982-1990': 5x4.5 pattern corresponds to Bronco II, not full-size Bronco.", confidence="Medium"),
    target("B012W6Q7OM", "Jeep", "Wrangler", 1987, 1995, FORD_JEEP_SPEC, generation="YJ", chassis="YJ", note="Split from Wrangler YJ/TJ source family."),
    target("B012W6Q7OM", "Jeep", "Wrangler", 1997, 2006, FORD_JEEP_SPEC, generation="TJ", chassis="TJ", note="Split from Wrangler YJ/TJ source family."),
    target("B012W6Q7OM", "Jeep", "Grand Cherokee", 1993, 1998, FORD_JEEP_SPEC, generation="ZJ", chassis="ZJ"),
    target("B012W6Q7OM", "Jeep", "Cherokee", 1984, 2001, FORD_JEEP_SPEC, generation="XJ", chassis="XJ"),
    target("B012W6Q7OM", "Jeep", "Liberty", 2002, 2012, FORD_JEEP_SPEC, note="Source began at 2001; normalized to Liberty model years beginning 2002.", confidence="Medium"),
    target("B012W6Q7OM", "Jeep", "Comanche", 1986, 1992, FORD_JEEP_SPEC, generation="MJ", chassis="MJ", note="Corrected source 1984-2001 to actual Comanche production/model years.", confidence="Medium"),
]


ALIASES = [
    ("Tahoe 4WD", "Chevrolet", "Tahoe", "trim_alias", 0.98, "Wheel-spacer source trim normalized to model Tahoe."),
    ("Avalanche 1500", "Chevrolet", "Avalanche", "model_alias", 0.95, "Normalize listing variant to company Avalanche family."),
    ("Tacoma 4WD", "Toyota", "Tacoma", "trim_alias", 0.98, "Wheel-spacer source trim normalized to model Tacoma."),
    ("Tacoma Pre-Runner", "Toyota", "Tacoma", "trim_alias", 0.98, "Wheel-spacer source trim normalized to model Tacoma."),
    ("Toyota 4 Runner", "Toyota", "4Runner", "model_alias", 0.98, "Common spaced spelling."),
    ("GX460", "Lexus", "GX 460", "model_alias", 0.98, "Normalize compact Lexus model spelling."),
    ("GX470", "Lexus", "GX 470", "model_alias", 0.98, "Normalize compact Lexus model spelling."),
    ("GX400", "Lexus", "GX 400", "model_alias", 0.95, "Normalize compact Lexus model spelling."),
    ("XV", "Subaru", "XV Crosstrek", "model_alias", 0.85, "Source shorthand for the XV family."),
    ("Wrangler YJ", "Jeep", "Wrangler", "generation_alias", 0.99, "YJ is a Wrangler generation/chassis."),
    ("Wrangler TJ", "Jeep", "Wrangler", "generation_alias", 0.99, "TJ is a Wrangler generation/chassis."),
]


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma foreign_keys=on")
    return conn


def normalized(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def validate_schema(conn: sqlite3.Connection) -> None:
    required = {"vehicles", "vehicle_alias", "vehicle_parc_reference", "asin_fitments"}
    tables = {row[0] for row in conn.execute("select name from sqlite_master where type='table'")}
    missing = sorted(required - tables)
    if missing:
        raise RuntimeError(f"Missing required tables: {missing}")


def exact_vehicle(conn: sqlite3.Connection, item: dict) -> sqlite3.Row | None:
    return conn.execute(
        """
        select * from vehicles
        where lower(trim(brand))=lower(trim(?))
          and lower(trim(model))=lower(trim(?))
          and coalesce(generation,'')=coalesce(?, '')
          and coalesce(chassis_code,'')=coalesce(?, '')
          and coalesce(year_start,0)=coalesce(?,0)
          and coalesce(year_end,0)=coalesce(?,0)
          and coalesce(engine_code,'')=''
        order by id limit 1
        """,
        (item["make"], item["model"], item["generation"], item["chassis_code"], item["year_start"], item["year_end"]),
    ).fetchone()


def preview() -> dict:
    with connect(DB_PATH) as conn:
        validate_schema(conn)
        asins = sorted({item["asin"] for item in TARGETS})
        marks = ",".join("?" for _ in asins)
        existing_fitments = [dict(row) for row in conn.execute(
            f"select * from asin_fitments where upper(asin) in ({marks}) order by asin,id", tuple(asins)
        )]
        vehicle_matches = []
        for item in TARGETS:
            exact = exact_vehicle(conn, item)
            parc = conn.execute(
                """
                select min(year) as year_min,max(year) as year_max,sum(coalesce(vio,0)) as vio
                from vehicle_parc_reference
                where lower(normalized_make)=lower(?)
                  and (lower(normalized_model)=lower(?) or lower(model)=lower(?))
                """,
                (item["make"], item["model"], item["model"]),
            ).fetchone()
            vehicle_matches.append({
                "asin": item["asin"], "make": item["make"], "model": item["model"],
                "generation": item["generation"], "years": f"{item['year_start']}-{item['year_end']}",
                "exact_vehicle_id": exact["id"] if exact else None,
                "parc_year_min": parc["year_min"] if parc else None,
                "parc_year_max": parc["year_max"] if parc else None,
                "parc_vio": parc["vio"] if parc else None,
                "confidence": item["confidence"], "note": item["note"],
            })
        return {
            "database": str(DB_PATH),
            "source": SOURCE_NAME,
            "target_count": len(TARGETS),
            "asin_count": len(asins),
            "existing_fitment_count": len(existing_fitments),
            "exact_vehicle_reuse_count": sum(bool(x["exact_vehicle_id"]) for x in vehicle_matches),
            "new_vehicle_count": sum(not x["exact_vehicle_id"] for x in vehicle_matches),
            "vehicle_matches": vehicle_matches,
        }


def snapshot_database() -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target_path = BACKUP_DIR / f"prod_before_5asin_wheel_spacer_fitments_{datetime.now().strftime('%Y%m%d_%H%M%S')}.sqlite"
    with connect(DB_PATH) as source, sqlite3.connect(target_path) as destination:
        source.backup(destination)
    return target_path


def ensure_vehicle(conn: sqlite3.Connection, item: dict, stamp: str) -> tuple[int, bool]:
    existing = exact_vehicle(conn, item)
    if existing:
        return int(existing["id"]), False
    cur = conn.execute(
        """
        insert into vehicles(
            brand,model,generation,chassis_code,year_start,year_end,engine_code,
            vehicle_type,image_url,notes,created_at,updated_at
        ) values(?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            item["make"], item["model"], item["generation"], item["chassis_code"],
            item["year_start"], item["year_end"], "", "Automotive", "",
            f"Direct import from {SOURCE_NAME}. {item['note']}".strip(), stamp, stamp,
        ),
    )
    return int(cur.lastrowid), True


def upsert_fitment(conn: sqlite3.Connection, item: dict, vehicle_id: int, stamp: str) -> tuple[int, bool]:
    existing = conn.execute(
        "select id from asin_fitments where upper(asin)=? and vehicle_id=? order by id limit 1",
        (item["asin"], vehicle_id),
    ).fetchone()
    fitment_note = f"{item['spec']}. Source: {SOURCE_NAME}. {item['note']}".strip()
    values = (
        item["make"], item["model"], item["generation"], item["chassis_code"],
        item["year_start"], item["year_end"], "", item["trim"], item["confidence"],
        "Company AI wheel-spacer fitment summary + company vehicle library validation",
        fitment_note, "Imported", stamp,
    )
    if existing:
        conn.execute(
            """
            update asin_fitments set
                brand=?,model=?,generation=?,chassis_code=?,year_start=?,year_end=?,engine_code=?,trim=?,
                fitment_confidence=?,fitment_source=?,fitment_note=?,verified_status=?,updated_at=?
            where id=?
            """,
            (*values, existing["id"]),
        )
        return int(existing["id"]), False
    cur = conn.execute(
        """
        insert into asin_fitments(
            asin,vehicle_id,brand,model,generation,chassis_code,year_start,year_end,engine_code,trim,
            fitment_confidence,fitment_source,fitment_note,verified_status,created_at,updated_at
        ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (item["asin"], vehicle_id, *values[:-1], stamp, stamp),
    )
    return int(cur.lastrowid), True


def apply_import() -> dict:
    backup = snapshot_database()
    stamp = now()
    counts = {"created_vehicles": 0, "reused_vehicles": 0, "created_fitments": 0, "updated_fitments": 0, "alias_upserts": 0}
    with connect(DB_PATH) as conn:
        validate_schema(conn)
        conn.execute("begin immediate")
        try:
            for item in TARGETS:
                vehicle_id, created = ensure_vehicle(conn, item, stamp)
                counts["created_vehicles" if created else "reused_vehicles"] += 1
                _fitment_id, fitment_created = upsert_fitment(conn, item, vehicle_id, stamp)
                counts["created_fitments" if fitment_created else "updated_fitments"] += 1

            for alias_name, make, model, alias_type, confidence, note in ALIASES:
                conn.execute(
                    """
                    insert into vehicle_alias(alias_name,standard_make,standard_model,alias_type,confidence,note,created_at,updated_at)
                    values(?,?,?,?,?,?,?,?)
                    on conflict(alias_name,alias_type) do update set
                        standard_make=excluded.standard_make,standard_model=excluded.standard_model,
                        confidence=excluded.confidence,note=excluded.note,updated_at=excluded.updated_at
                    """,
                    (alias_name, make, model, alias_type, confidence, note, stamp, stamp),
                )
                counts["alias_upserts"] += 1

            for asin in sorted({item["asin"] for item in TARGETS}):
                items = [item for item in TARGETS if item["asin"] == asin]
                summary = "; ".join(f"{x['make']} {x['model']} {x['year_start']}-{x['year_end']}" for x in items)
                conn.execute(
                    """
                    insert into product_edits(asin,vehicle_fitment,fitment_models,fitment_type,notes,updated_at)
                    values(?,?,?,?,?,?)
                    on conflict(asin) do update set
                        vehicle_fitment=excluded.vehicle_fitment,
                        fitment_models=excluded.fitment_models,
                        fitment_type='vehicle_specific',
                        notes=case
                            when instr(coalesce(product_edits.notes,''), ?) > 0 then product_edits.notes
                            when trim(coalesce(product_edits.notes,''))='' then excluded.notes
                            else product_edits.notes || char(10) || excluded.notes
                        end,
                        updated_at=excluded.updated_at
                    """,
                    (asin, summary, summary, "vehicle_specific", f"适配来源：{SOURCE_NAME}", stamp, SOURCE_NAME),
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    with connect(DB_PATH) as conn:
        asins = sorted({item["asin"] for item in TARGETS})
        marks = ",".join("?" for _ in asins)
        verified = [dict(row) for row in conn.execute(
            f"""
            select af.id,af.asin,af.vehicle_id,af.brand,af.model,af.generation,af.chassis_code,
                   af.year_start,af.year_end,af.trim,af.fitment_confidence,af.verified_status
            from asin_fitments af where upper(af.asin) in ({marks}) order by af.asin,af.brand,af.model,af.year_start
            """,
            tuple(asins),
        )]
        duplicate_rows = [dict(row) for row in conn.execute(
            """
            select lower(brand) brand_key,lower(model) model_key,coalesce(generation,'') generation_key,
                   coalesce(chassis_code,'') chassis_key,coalesce(year_start,0) year_start_key,
                   coalesce(year_end,0) year_end_key,count(*) as duplicate_count
            from vehicles
            group by brand_key,model_key,generation_key,chassis_key,year_start_key,year_end_key
            having count(*)>1
            """
        )]
    if len(verified) != len(TARGETS):
        raise RuntimeError(f"Verification failed: expected {len(TARGETS)} fitments, found {len(verified)}")
    with sqlite3.connect(backup) as backup_conn:
        backup_integrity = backup_conn.execute("pragma integrity_check").fetchone()[0]
    return {
        "ok": True,
        "database": str(DB_PATH),
        "backup": str(backup),
        "backup_integrity": backup_integrity,
        "target_count": len(TARGETS),
        **counts,
        "verified_fitment_count": len(verified),
        "duplicate_identity_groups": len(duplicate_rows),
        "fitments": verified,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    result = apply_import() if args.apply else preview()
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
