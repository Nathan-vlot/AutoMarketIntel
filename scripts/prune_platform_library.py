from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "production" / "prod.sqlite"
BACKUP_DIR = DB_PATH.parent / "database_backups"

# These records are category-display groupings, dimensional buckets, or universal
# product families. They belong in market_segment_group / market_segment, not in
# the curated platform library.
CATEGORY_GROUP_PLATFORMS = {
    "Universal Performance Air Intake",
    "Universal Automotive Fluid Cooling",
    "Universal 12V High-Flow EFI Fuel System",
    "Vehicle-Specific Oil Catch Can / CCV",
    "Vehicle / Engine-Specific Ignition Wire Fitment",
    "Jeep Wrangler / Gladiator Hood Latch",
    "Vehicle-Specific Window Louver",
    "Wheel Bolt Pattern / Hub Geometry",
    "Hub-Centric Ring Bore Geometry",
    "Vehicle / Engine-Specific Performance Hose",
    "Carburetor Flange / Engine Family",
    "Vehicle-Specific Throttle Body Spacer",
    "Engine / Flywheel Performance Starter",
    "Vehicle-Specific Performance Throttle Body",
    "Vehicle-Specific Auxiliary Switch Panel",
    "Vehicle-Specific Hood Deflector",
    "Vehicle-Specific Fluid Cooling",
    "Ford Engine / Vehicle Header Fitment",
    "Vehicle-Specific Exhaust Header",
}


def sqlite_backup(source: Path, target: Path) -> None:
    source_conn = sqlite3.connect(source)
    target_conn = sqlite3.connect(target)
    try:
        source_conn.backup(target_conn)
    finally:
        target_conn.close()
        source_conn.close()


def main() -> None:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backup = BACKUP_DIR / f"prod-before-platform-library-prune-{datetime.now():%Y%m%d-%H%M%S}.sqlite"
    sqlite_backup(DB_PATH, backup)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            select p.id,p.platform_name,p.platform_type,
                   count(distinct case when ap.platform_id=p.id then upper(ap.asin) end) asin_count
            from platforms p
            left join asin_platform_fitments ap on ap.platform_id=p.id
            group by p.id
            order by p.id
            """
        ).fetchall()
        targets = [
            dict(row) for row in rows
            if row["platform_name"] in CATEGORY_GROUP_PLATFORMS or int(row["asin_count"] or 0) <= 1
        ]
        target_ids = [int(row["id"]) for row in targets]
        target_names = [str(row["platform_name"]) for row in targets]
        before_count = conn.execute("select count(*) from platforms").fetchone()[0]
        removed = {"asin_fitments": 0, "universal_product_links": 0, "vehicle_links": 0, "urls": 0, "platforms": 0}

        conn.execute("begin immediate")
        if target_ids:
            id_marks = ",".join("?" for _ in target_ids)
            name_marks = ",".join("?" for _ in target_names)
            removed["asin_fitments"] = conn.execute(
                f"delete from asin_platform_fitments where platform_id in ({id_marks}) or platform_name in ({name_marks})",
                (*target_ids, *target_names),
            ).rowcount
            removed["vehicle_links"] = conn.execute(
                f"delete from platform_vehicle_links where platform_id in ({id_marks})", target_ids
            ).rowcount
            removed["urls"] = conn.execute(
                f"delete from platform_urls where platform_id in ({id_marks})", target_ids
            ).rowcount
            removed["platforms"] = conn.execute(
                f"delete from platforms where id in ({id_marks})", target_ids
            ).rowcount
        removed["universal_product_links"] = conn.execute(
            """
            delete from asin_platform_fitments
            where (platform_id is null and coalesce(platform_name,'')='通用适配')
               or (
                    exists(
                        select 1 from category_related_asin universal_row
                        where upper(universal_row.asin)=upper(asin_platform_fitments.asin)
                          and universal_row.market_segment_group='通用改装'
                    )
                    and not exists(
                        select 1 from category_related_asin specific_row
                        where upper(specific_row.asin)=upper(asin_platform_fitments.asin)
                          and specific_row.market_segment_group='车型/平台专用改装'
                    )
               )
            """
        ).rowcount
        conn.commit()

        orphan_asin_links = conn.execute(
            """
            select count(*) from asin_platform_fitments ap
            where ap.platform_id is not null and not exists(select 1 from platforms p where p.id=ap.platform_id)
            """
        ).fetchone()[0]
        orphan_vehicle_links = conn.execute(
            """
            select count(*) from platform_vehicle_links pv
            where not exists(select 1 from platforms p where p.id=pv.platform_id)
            """
        ).fetchone()[0]
        after_count = conn.execute("select count(*) from platforms").fetchone()[0]
        result = {
            "backup": str(backup),
            "backup_exists": backup.exists(),
            "integrity": conn.execute("pragma integrity_check").fetchone()[0],
            "platforms_before": before_count,
            "platforms_after": after_count,
            "removed": removed,
            "orphan_asin_links": orphan_asin_links,
            "orphan_vehicle_links": orphan_vehicle_links,
            "deleted_platforms": targets,
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
