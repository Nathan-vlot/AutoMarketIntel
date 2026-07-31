from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "production" / "prod.sqlite"
BACKUP_DIR = ROOT / "data" / "backups"
NOW = datetime.now().replace(microsecond=0).isoformat()


def main() -> None:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backup = BACKUP_DIR / f"prod-before-gm-platform-normalization-{datetime.now():%Y%m%d-%H%M%S}.sqlite"
    source = sqlite3.connect(DB)
    destination = sqlite3.connect(backup)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()

    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("begin immediate")
        rows = {row["platform_name"]: int(row["id"]) for row in conn.execute("select id,platform_name from platforms")}
        sbc_id = rows.get("GM Small Block Chevy (SBC)") or rows.get("GM SBC Engine")
        lt_id = rows.get("GM LT Gen V Engine") or rows.get("GM LT Engine")
        optispark_id = rows.get("GM LT1/LT4 Gen II OptiSpark Ignition")
        ls_id = rows.get("LS Engine")
        if not all((sbc_id, lt_id, ls_id)):
            raise RuntimeError(f"Required platform missing: SBC={sbc_id}, LT={lt_id}, LS={ls_id}")

        ls_before = conn.execute("select count(*) from asin_platform_fitments where platform_id=?", (ls_id,)).fetchone()[0]
        conn.execute(
            """
            update platforms set
                platform_name='GM SBC Engine',
                platform_type='Engine Platform',
                manufacturer='General Motors / Chevrolet',
                platform_family='Chevrolet Small Block V8 Gen I',
                platform_codes='262 / 265 / 267 / 283 / 302 / 305 / 307 / 327 / 350 / 400; conventional and Vortec head variants',
                system_type='SBC engine-family grouping; exact head and intake interface remains product-specific',
                notes='GM three-family taxonomy: SBC / LT / LS. Conventional pre-1987 and 1996+ Vortec 8-bolt intake interfaces remain distinguished in each ASIN note.',
                platform_description='Traditional Chevrolet Gen I small-block V8 umbrella platform. It includes conventional and Vortec-head product groups but does not imply cross-compatibility between their intake-manifold bolt patterns.',
                updated_at=?
            where id=?
            """,
            (NOW, sbc_id),
        )
        conn.execute(
            "update asin_platform_fitments set platform_name='GM SBC Engine',platform_type='Engine Platform',updated_at=? where platform_id=?",
            (NOW, sbc_id),
        )
        conn.execute(
            "update vehicles set platform_name='GM SBC Engine',updated_at=? where platform_name='GM Small Block Chevy (SBC)'",
            (NOW,),
        )

        conn.execute(
            """
            update platforms set
                platform_name='GM LT Engine',
                platform_type='Engine Platform',
                manufacturer='General Motors',
                platform_family='GM LT Small Block V8 (Gen II / Gen V)',
                platform_codes='Gen II LT1 / LT4 / L99; Gen V LT1 / LT4 / L83 / L86 / L8B',
                system_type='LT engine-family grouping; exact generation remains product-specific',
                year_start=1992,
                representative_vehicles='Gen II: 1992-1997 LT1/LT4 applications; Gen V: Corvette C7, Camaro Gen 6 and 2014+ GM truck/SUV applications; exact product scope required',
                notes='GM three-family taxonomy: SBC / LT / LS. Gen II OptiSpark and Gen V direct-injection products are not cross-compatible; generation is mandatory in each ASIN fitment note.',
                platform_description='Umbrella GM LT engine-family platform. It reduces top-level fragmentation while preserving Gen II versus Gen V compatibility boundaries at ASIN fitment level.',
                updated_at=?
            where id=?
            """,
            (NOW, lt_id),
        )
        conn.execute(
            "update asin_platform_fitments set platform_name='GM LT Engine',platform_type='Engine Platform',updated_at=? where platform_id=?",
            (NOW, lt_id),
        )
        conn.execute(
            "update vehicles set platform_name='GM LT Engine',updated_at=? where platform_name in ('GM LT Gen V Engine','GM LT1/LT4 Gen II OptiSpark Ignition')",
            (NOW,),
        )

        moved = 0
        if optispark_id and optispark_id != lt_id:
            conn.execute(
                """
                delete from asin_platform_fitments
                where platform_id=? and exists(
                    select 1 from asin_platform_fitments target
                    where target.platform_id=? and upper(target.asin)=upper(asin_platform_fitments.asin)
                )
                """,
                (optispark_id, lt_id),
            )
            moved = conn.execute("select count(*) from asin_platform_fitments where platform_id=?", (optispark_id,)).fetchone()[0]
            conn.execute(
                """
                update asin_platform_fitments set
                    platform_id=?,platform_name='GM LT Engine',platform_type='Engine Platform',
                    fitment_note='[LT Gen II / OptiSpark] ' || coalesce(fitment_note,''),updated_at=?
                where platform_id=?
                """,
                (lt_id, NOW, optispark_id),
            )
            conn.execute("update platform_urls set platform_id=?,updated_at=? where platform_id=?", (lt_id, NOW, optispark_id))
            conn.execute("delete from platforms where id=?", (optispark_id,))

        conn.execute(
            "delete from vehicle_alias where lower(trim(alias_name))='sbc' and lower(coalesce(standard_model,''))='small block chevrolet'"
        )
        affected_asins = [row[0] for row in conn.execute("select asin from asin_platform_fitments where platform_id in (?,?)", (sbc_id, lt_id))]
        if affected_asins:
            marks = ",".join("?" for _ in affected_asins)
            conn.execute(
                f"delete from category_decision_cache where category_id in (select distinct category_id from category_related_asin where upper(asin) in ({marks}))",
                tuple(str(asin).upper() for asin in affected_asins),
            )
        conn.commit()

        final = [dict(row) for row in conn.execute(
            "select id,platform_name,platform_type,platform_family,platform_codes from platforms where id in (?,?,?) order by id",
            (sbc_id, lt_id, ls_id),
        )]
        result = {
            "backup": str(backup),
            "integrity": conn.execute("pragma integrity_check").fetchone()[0],
            "platforms": final,
            "sbc_fitments": conn.execute("select count(*) from asin_platform_fitments where platform_id=?", (sbc_id,)).fetchone()[0],
            "lt_fitments": conn.execute("select count(*) from asin_platform_fitments where platform_id=?", (lt_id,)).fetchone()[0],
            "lt_gen2_fitments_moved": moved,
            "ls_fitments_before": ls_before,
            "ls_fitments_after": conn.execute("select count(*) from asin_platform_fitments where platform_id=?", (ls_id,)).fetchone()[0],
            "legacy_platforms_remaining": conn.execute("select count(*) from platforms where platform_name in ('GM Small Block Chevy (SBC)','GM LT Gen V Engine','GM LT1/LT4 Gen II OptiSpark Ignition')").fetchone()[0],
            "invalid_sbc_vehicle_aliases": conn.execute("select count(*) from vehicle_alias where lower(trim(alias_name))='sbc' and lower(coalesce(standard_model,''))='small block chevrolet'").fetchone()[0],
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
