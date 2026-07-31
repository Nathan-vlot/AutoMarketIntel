from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "production" / "prod.sqlite"
BACKUP_DIR = DB_PATH.parent / "database_backups"
PYTHON = "split_corvette_c6_c7_fitments.py"


def connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma foreign_keys=on")
    conn.execute("pragma busy_timeout=30000")
    return conn


def rows(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[dict]:
    return [dict(row) for row in conn.execute(sql, params)]


def append_note(existing: str | None, addition: str) -> str:
    existing = (existing or "").rstrip()
    if addition in existing:
        return existing
    return f"{existing}\n{addition}".lstrip()


def create_backup() -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = BACKUP_DIR / f"prod_before_corvette_c6_c7_split_{timestamp}.sqlite"
    with connect(DB_PATH) as source, sqlite3.connect(backup_path) as destination:
        source.backup(destination)
    with sqlite3.connect(backup_path) as check:
        result = check.execute("pragma integrity_check").fetchone()[0]
        if result != "ok":
            raise RuntimeError(f"Backup integrity check failed: {result}")
    return backup_path


def require_preconditions(conn: sqlite3.Connection) -> tuple[sqlite3.Row, sqlite3.Row]:
    required = {"vehicles", "vehicle_alias", "vehicle_parc_reference", "asin_fitments"}
    present = {row[0] for row in conn.execute("select name from sqlite_master where type='table'")}
    missing = sorted(required - present)
    if missing:
        raise RuntimeError(f"Required tables missing: {missing}")

    c7_source = conn.execute("select * from vehicles where id=152").fetchone()
    c6 = conn.execute("select * from vehicles where id=177").fetchone()
    if not c7_source or (c7_source["brand"], c7_source["model"], c7_source["year_start"], c7_source["year_end"]) != (
        "Chevrolet", "Corvette", 2012, 2019
    ):
        raise RuntimeError("Vehicle 152 is no longer the expected mixed 2012-2019 Corvette record.")
    if not c6 or (c6["brand"], c6["model"], c6["generation"], c6["year_start"], c6["year_end"]) != (
        "Chevrolet", "Corvette", "C6", 2005, 2013
    ):
        raise RuntimeError("Vehicle 177 is no longer the expected canonical C6 Corvette record.")

    expected = {263: "B0CTJNM7XQ", 275: "B0D1T1FMJK", 300: "B0FRS4J7MC"}
    actual = {
        row["id"]: row["asin"]
        for row in conn.execute("select id,asin from asin_fitments where id in (263,275,300)")
    }
    if actual != expected:
        raise RuntimeError(f"Expected Corvette fitment rows changed: {actual}")
    return c7_source, c6


def upsert_alias(conn: sqlite3.Connection, alias: str, now: str) -> None:
    note = "Generation-aware Corvette alias maintained by direct vehicle-library correction."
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
        (alias, "Chevrolet", "Corvette", "generation_alias", 1.0, note, now, now),
    )


def main() -> None:
    if not DB_PATH.exists():
        raise FileNotFoundError(DB_PATH)

    backup_path = create_backup()
    now = datetime.now().isoformat(timespec="seconds")
    inserted_fitments: list[int] = []

    with connect(DB_PATH) as conn:
        conn.execute("begin immediate")
        try:
            mixed, _ = require_preconditions(conn)

            split_note = (
                "Canonical generation split performed 2026-07-16: the former 2012-2019 mixed record "
                "was narrowed to Corvette C7 (2014-2019). C6 remains vehicle 177. "
                "C6 LS and C7 LT fitment evidence must not inherit across generations."
            )
            conn.execute(
                """
                update vehicles set
                    generation='C7', chassis_code='C7', year_start=2014, year_end=2019,
                    engine_code='6.2L LT1 / LT4 / LT5 V8',
                    manufacturer='General Motors', engine_family='LT Gen V',
                    engine_codes='LT1 / LT4 / LT5',
                    ignition_system='Coil-near-plug with eight short spark plug leads',
                    fitment_note='C7; exact engine RPO, trim and product scope remain product-specific.',
                    notes=?, image_url=null,
                    source_url='https://media.chevrolet.com/content/dam/Media/documents/INTL/chevrolet/2019/vehicles/corvette-stingray/Tech-Data-Chevrolet-Corvette-Stingray.pdf',
                    updated_at=?
                where id=152
                """,
                (append_note(mixed["notes"], split_note), now),
            )

            fitment_updates = {
                263: (
                    "Medium",
                    "Imported",
                    "Split to C7 from a mixed C6/C7 company-workbook range. C7 LT-series product scope; "
                    "exact engine RPO and transmission remain product-specific.",
                ),
                275: (
                    "High",
                    "Verified",
                    "Split to C7 from a mixed C6/C7 range. BOOST official fitment explicitly lists "
                    "Corvette 2012-2019 6.2L; this C7 portion is retained as verified product fitment.",
                ),
            }
            for fitment_id, (confidence, status, addition) in fitment_updates.items():
                current_note = conn.execute(
                    "select fitment_note from asin_fitments where id=?", (fitment_id,)
                ).fetchone()[0]
                conn.execute(
                    """
                    update asin_fitments set
                        vehicle_id=152, brand='Chevrolet', model='Corvette', generation='C7',
                        chassis_code='C7', year_start=2014, year_end=2019,
                        engine_code='6.2L LT-series V8', trim='C7 6.2L V8',
                        fitment_confidence=?, verified_status=?, fitment_note=?, updated_at=?
                    where id=?
                    """,
                    (confidence, status, append_note(current_note, addition), now, fitment_id),
                )

            c6_specs = [
                (
                    "B0CTJNM7XQ", "Low", "Unverified",
                    "Company workbook claimed Corvette 2012-2019 6.2L. This row preserves only the "
                    "C6 2012-2013 portion as unverified product evidence; do not infer AFM-platform "
                    "membership because C6 LS architecture differs from C7 LT.",
                ),
                (
                    "B0D1T1FMJK", "Medium", "Imported",
                    "BOOST official page claims Corvette 2012-2019 6.2L. This row preserves the "
                    "C6 2012-2013 seller/manufacturer claim, but requires functional confirmation before "
                    "catalog use; it does not create a generic C6 AFM-platform link.",
                ),
            ]
            source_by_asin = {
                row["asin"]: row
                for row in conn.execute("select * from asin_fitments where id in (263,275)")
            }
            for asin, confidence, status, note in c6_specs:
                if conn.execute(
                    "select 1 from asin_fitments where upper(asin)=? and vehicle_id=177", (asin,)
                ).fetchone():
                    raise RuntimeError(f"Unexpected existing C6 fitment for {asin}")
                source = source_by_asin[asin]
                cur = conn.execute(
                    """
                    insert into asin_fitments(
                        asin,vehicle_id,brand,model,generation,chassis_code,year_start,year_end,
                        engine_code,trim,fitment_confidence,fitment_source,fitment_note,
                        verified_status,created_at,updated_at
                    ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        asin, 177, "Chevrolet", "Corvette", "C6", "C6", 2012, 2013,
                        "6.2L LS3 / LS9 V8", "C6 6.2L V8", confidence,
                        source["fitment_source"], note, status, now, now,
                    ),
                )
                inserted_fitments.append(cur.lastrowid)

            conn.execute(
                """
                update platform_vehicle_links set
                    link_note='Corvette C7 representative only; AFM/DFM fitment remains engine-, trim-, transmission- and product-specific.',
                    updated_at=?
                where id=151 and platform_id=5 and vehicle_id=152
                """,
                (now,),
            )
            if not conn.execute(
                "select 1 from platform_vehicle_links where platform_id=10 and vehicle_id=152"
            ).fetchone():
                conn.execute(
                    """
                    insert into platform_vehicle_links(
                        platform_id,vehicle_id,raw_vehicle_text,link_note,created_at,updated_at
                    ) values(10,152,'Chevrolet Corvette C7 2014-2019',
                        'Corvette C7 uses GM LT Gen V engines; exact RPO and product scope remain product-specific.',?,?)
                    """,
                    (now, now),
                )

            conn.execute(
                """
                update platforms set
                    representative_vehicles=replace(
                        representative_vehicles,'Camaro; Corvette; Colorado','Camaro; Corvette C7 (product-specific); Colorado'
                    ), updated_at=?
                where id=5
                """,
                (now,),
            )

            conn.execute(
                """
                update asin_platform_fitments set
                    platform_name='GM AFM/DFM Cylinder Deactivation', updated_at=?
                where platform_id=5 and platform_name='GM V6 & V8'
                """,
                (now,),
            )

            for alias in (
                "Corvette C6", "Chevrolet Corvette C6", "C6 Corvette",
                "Corvette C7", "Chevrolet Corvette C7", "C7 Corvette",
            ):
                upsert_alias(conn, alias, now)

            conn.commit()
        except Exception:
            conn.rollback()
            raise

    with connect(DB_PATH) as conn:
        integrity = conn.execute("pragma integrity_check").fetchone()[0]
        final_vehicles = rows(
            conn,
            """
            select id,brand,model,generation,chassis_code,year_start,year_end,engine_code,
                   engine_family,image_url,updated_at
            from vehicles where id in (152,176,177) order by year_start
            """,
        )
        final_fitments = rows(
            conn,
            """
            select id,asin,vehicle_id,generation,year_start,year_end,engine_code,
                   fitment_confidence,verified_status
            from asin_fitments
            where asin in ('B0CTJNM7XQ','B0D1T1FMJK','B0FRS4J7MC')
              and vehicle_id in (152,176,177)
            order by asin,year_start,id
            """,
        )
        aliases = rows(
            conn,
            """
            select alias_name,standard_make,standard_model,alias_type,confidence
            from vehicle_alias where alias_type='generation_alias' and alias_name like '%Corvette%'
            order by alias_name
            """,
        )
        duplicate_count = conn.execute(
            """
            select count(*) from (
                select brand,model,generation,year_start,year_end,count(*) n
                from vehicles
                where brand='Chevrolet' and model='Corvette' and generation in ('C6','C7')
                group by brand,model,generation,year_start,year_end having n>1
            )
            """
        ).fetchone()[0]
        legacy_name_count = conn.execute(
            "select count(*) from asin_platform_fitments where platform_id=5 and platform_name='GM V6 & V8'"
        ).fetchone()[0]
        c6_afm_platform_links = conn.execute(
            "select count(*) from platform_vehicle_links where platform_id=5 and vehicle_id=177"
        ).fetchone()[0]

    result = {
        "database": str(DB_PATH),
        "backup": str(backup_path),
        "backup_readable": backup_path.exists() and backup_path.stat().st_size > 0,
        "integrity_check": integrity,
        "vehicle_rows_changed": 1,
        "fitment_rows_updated": 2,
        "fitment_rows_inserted": len(inserted_fitments),
        "inserted_fitment_ids": inserted_fitments,
        "aliases_maintained": len(aliases),
        "duplicate_c6_c7_identities": duplicate_count,
        "legacy_gm_v8_platform_names": legacy_name_count,
        "c6_generic_afm_platform_links": c6_afm_platform_links,
        "vehicles": final_vehicles,
        "fitments": final_fitments,
        "aliases": aliases,
        "script": PYTHON,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
