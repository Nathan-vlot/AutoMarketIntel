from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "production" / "prod.sqlite"
BACKUP_DIR = DB_PATH.parent / "backups"
ASINS = [
    "B0D1KH5YJH", "B07Y9WW183", "B0C88GNSK9", "B0D5429PS9",
    "B08PF9LBB2", "B0FKBNK99S", "B08HCPN78V", "B08HCLJ27K",
    "B08Y6R9JNM", "B0CJXD5WW9", "B0CMZYVX2L", "B09W64GPKB",
]
LS_ASINS = ["B08HCLJ27K", "B0CMZYVX2L", "B0FKBNK99S"]
E2000_ASIN = "B09W64GPKB"


def timestamp() -> str:
    return datetime.now().isoformat(timespec="seconds")


def normalized(value: str) -> str:
    return "".join(ch.lower() for ch in value if ch.isalnum())


def backup_database() -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target = BACKUP_DIR / f"prod_before_high_flow_fuel_pump_fitments_{datetime.now():%Y%m%d_%H%M%S}.sqlite"
    with sqlite3.connect(DB_PATH) as source, sqlite3.connect(target) as backup:
        source.backup(backup)
    return target


def platform_id(conn: sqlite3.Connection, name: str, values: dict[str, object], now: str) -> tuple[int, bool]:
    rows = conn.execute("select id,platform_name from platforms").fetchall()
    match = next((row for row in rows if normalized(row["platform_name"]) == normalized(name)), None)
    if match:
        return int(match["id"]), False
    cursor = conn.execute(
        """
        insert into platforms(
            platform_type,platform_name,manufacturer,platform_family,platform_codes,
            system_type,year_start,year_end,representative_vehicles,notes,
            platform_description,created_at,updated_at
        ) values(?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            values["platform_type"], name, values["manufacturer"], values["platform_family"],
            values["platform_codes"], values["system_type"], values.get("year_start"),
            values.get("year_end"), values["representative_vehicles"], values["notes"],
            values["platform_description"], now, now,
        ),
    )
    return int(cursor.lastrowid), True


def add_platform_fitment(
    conn: sqlite3.Connection,
    asin: str,
    platform: sqlite3.Row | dict[str, object],
    confidence: str,
    note: str,
    now: str,
) -> bool:
    exists = conn.execute(
        "select id from asin_platform_fitments where upper(asin)=? and platform_id=?",
        (asin, platform["id"]),
    ).fetchone()
    if exists:
        conn.execute(
            """
            update asin_platform_fitments
            set platform_name=?,platform_type=?,fitment_confidence=?,fitment_source=?,
                fitment_note=?,verified_status='Suggested',updated_at=?
            where id=?
            """,
            (platform["platform_name"], platform["platform_type"], confidence, "Amazon detail + company AI refresh", note, now, exists["id"]),
        )
        return False
    conn.execute(
        """
        insert into asin_platform_fitments(
            asin,platform_id,platform_name,platform_type,fitment_confidence,
            fitment_source,fitment_note,verified_status,created_at,updated_at
        ) values(?,?,?,?,?,?,?,?,?,?)
        """,
        (asin, platform["id"], platform["platform_name"], platform["platform_type"], confidence,
         "Amazon detail + company AI refresh", note, "Suggested", now, now),
    )
    return True


def add_vehicle_fitment(conn: sqlite3.Connection, asin: str, vehicle_id: int, year_start: int, year_end: int, note: str, now: str) -> bool:
    vehicle = conn.execute("select * from vehicles where id=?", (vehicle_id,)).fetchone()
    if not vehicle:
        raise RuntimeError(f"Vehicle {vehicle_id} not found")
    exists = conn.execute(
        "select id from asin_fitments where upper(asin)=? and vehicle_id=? and year_start=? and year_end=?",
        (asin, vehicle_id, year_start, year_end),
    ).fetchone()
    values = (
        vehicle["brand"], vehicle["model"], vehicle["generation"], vehicle["chassis_code"],
        year_start, year_end, vehicle["engine_code"], "", "Medium",
        "Amazon detail + company vehicle library", note, "Suggested", now,
    )
    if exists:
        conn.execute(
            """
            update asin_fitments set brand=?,model=?,generation=?,chassis_code=?,year_start=?,year_end=?,
                engine_code=?,trim=?,fitment_confidence=?,fitment_source=?,fitment_note=?,verified_status=?,updated_at=?
            where id=?
            """,
            (*values, exists["id"]),
        )
        return False
    conn.execute(
        """
        insert into asin_fitments(
            asin,vehicle_id,brand,model,generation,chassis_code,year_start,year_end,engine_code,trim,
            fitment_confidence,fitment_source,fitment_note,verified_status,created_at,updated_at
        ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (asin, vehicle_id, *values[:-1], now, now),
    )
    return True


def main() -> None:
    backup = backup_database()
    now = timestamp()
    created_platforms: list[str] = []
    new_platform_fitments = 0
    new_vehicle_fitments = 0
    new_vehicle = False
    aliases_added = 0

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("begin immediate")
        tables = {row[0] for row in conn.execute("select name from sqlite_master where type='table'")}
        required = {"vehicles", "vehicle_alias", "vehicle_parc_reference", "asin_fitments", "platforms", "asin_platform_fitments"}
        if not required.issubset(tables):
            raise RuntimeError(f"Missing tables: {sorted(required - tables)}")

        ls = conn.execute("select * from platforms where id=6 and platform_name='LS Engine'").fetchone()
        if not ls:
            raise RuntimeError("Existing LS Engine platform id=6 not found")
        for asin in LS_ASINS:
            new_platform_fitments += int(add_platform_fitment(
                conn, asin, ls, "Medium",
                "Amazon detail explicitly mentions LS/LS1 or LS swap use. Treat as swap/fuel-system compatibility; verify pump dimensions, pressure, fittings and vehicle fuel module.", now,
            ))

        fox = conn.execute(
            """
            select * from vehicles
            where lower(brand)='ford' and lower(model)='mustang'
              and year_start=1983 and year_end=1993
            """
        ).fetchone()
        if not fox:
            cursor = conn.execute(
                """
                insert into vehicles(
                    brand,model,generation,chassis_code,year_start,year_end,engine_code,vehicle_type,
                    notes,fitment_object_type,created_at,updated_at,source_url
                ) values(?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    "Ford", "Mustang", "Fox Body (Generation III)", "Fox", 1983, 1993, "", "Automotive",
                    "Created for B09W64GPKB E2000 candidate fitment. Company parc reference covers Mustang 1983-1996. Ford identifies Generation III/Fox platform as 1979-1993; ASIN evidence starts at 1983.",
                    "Vehicle Specific", now, now,
                    "https://media.ford.com/content/dam/fordmedia/North%20America/US/2013/12/05/Mustang_Milestones.pdf",
                ),
            )
            fox_id = int(cursor.lastrowid)
            new_vehicle = True
        else:
            fox_id = int(fox["id"])

        for alias in ["Ford Mustang Fox Body", "Mustang Fox Body", "Fox Body Mustang"]:
            exists = conn.execute("select id from vehicle_alias where lower(alias_name)=lower(?)", (alias,)).fetchone()
            if not exists:
                conn.execute(
                    """
                    insert into vehicle_alias(alias_name,standard_make,standard_model,alias_type,confidence,note,created_at,updated_at)
                    values(?,?,?,?,?,?,?,?)
                    """,
                    (alias, "Ford", "Mustang", "generation_alias", 0.95, "Direct vehicle-add rule for Ford Mustang Fox Body", now, now),
                )
                aliases_added += 1

        ranger = conn.execute("select id from vehicles where id=134 and brand='Ford' and model='Ranger'").fetchone()
        mustang_94 = conn.execute("select id from vehicles where id=132 and brand='Ford' and model='Mustang'").fetchone()
        if not ranger or not mustang_94:
            raise RuntimeError("Expected company Ford Ranger/Mustang vehicle rows not found")

        vehicle_note = "B09W64GPKB Amazon detail lists this model within a broad 1983-1996 E2000 replacement group. Candidate fitment only; confirm engine, original pump type, pressure, wiring and line connections before use."
        new_vehicle_fitments += int(add_vehicle_fitment(conn, E2000_ASIN, fox_id, 1983, 1993, vehicle_note, now))
        new_vehicle_fitments += int(add_vehicle_fitment(conn, E2000_ASIN, 132, 1994, 1996, vehicle_note, now))
        new_vehicle_fitments += int(add_vehicle_fitment(conn, E2000_ASIN, 134, 1983, 1996, vehicle_note, now))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    verify = sqlite3.connect(DB_PATH)
    verify.row_factory = sqlite3.Row
    final_vehicle = dict(verify.execute("select * from vehicles where id=?", (fox_id,)).fetchone())
    final_fitments = [dict(row) for row in verify.execute("select * from asin_fitments where upper(asin)=? order by year_start,model", (E2000_ASIN,))]
    final_platforms = [dict(row) for row in verify.execute("select * from asin_platform_fitments where upper(asin) in ({}) order by asin,platform_id".format(",".join("?" for _ in ASINS)), ASINS)]
    duplicate_count = verify.execute(
        "select count(*) from vehicles where lower(brand)='ford' and lower(model)='mustang' and year_start=1983 and year_end=1993"
    ).fetchone()[0]
    verify.close()

    print(json.dumps({
        "backup": str(backup),
        "backup_exists": backup.exists(),
        "created_platforms": created_platforms,
        "new_platform_fitments": new_platform_fitments,
        "platform_fitment_total": len(final_platforms),
        "new_vehicle": new_vehicle,
        "vehicle": final_vehicle,
        "new_vehicle_fitments": new_vehicle_fitments,
        "vehicle_fitments": final_fitments,
        "aliases_added": aliases_added,
        "canonical_duplicate_count": duplicate_count,
    }, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
