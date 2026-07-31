import argparse
import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parents[1]
DB_PATH = BASE_DIR / "data" / "production" / "prod.sqlite"
BACKUP_DIR = BASE_DIR / "data" / "production" / "database_backups"
SOURCE_RE = re.compile(r"Source ASIN: ([A-Z0-9]{10})", re.I)
MATCHED_RE = re.compile(r"matched ASIN: ([A-Z0-9]{10})", re.I)


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def snapshot_database() -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    path = BACKUP_DIR / f"prod_before_4asin_variation_cleanup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.sqlite"
    source = sqlite3.connect(DB_PATH)
    target = sqlite3.connect(path)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()
    return path


def parse_relation(row: sqlite3.Row) -> dict | None:
    note = str(row["fitment_note"] or "")
    source_match = SOURCE_RE.search(note)
    matched_match = MATCHED_RE.search(note)
    if not source_match or not matched_match:
        return None
    return {
        "row": row,
        "source_asin": source_match.group(1).upper(),
        "matched_asin": matched_match.group(1).upper(),
    }


def audit(conn: sqlite3.Connection) -> dict:
    required = {"vehicles", "vehicle_alias", "vehicle_parc_reference", "asin_fitments"}
    tables = {row[0] for row in conn.execute("select name from sqlite_master where type='table'").fetchall()}
    missing = sorted(required - tables)
    if missing:
        raise RuntimeError(f"Missing required tables: {missing}")
    rows = conn.execute(
        """
        select af.*, v.brand as vehicle_brand, v.model as vehicle_model
        from asin_fitments af
        join vehicles v on v.id=af.vehicle_id
        where instr(coalesce(af.fitment_note,''), 'Source ASIN:')>0
          and instr(coalesce(af.fitment_note,''), 'matched ASIN:')>0
        order by af.id
        """
    ).fetchall()
    relations = [relation for row in rows if (relation := parse_relation(row))]
    unique_links = {
        (relation["source_asin"], relation["matched_asin"], int(relation["row"]["vehicle_id"]))
        for relation in relations
    }
    wrong_source_ids = sorted(
        {
            int(relation["row"]["id"])
            for relation in relations
            if str(relation["row"]["asin"] or "").upper() == relation["source_asin"]
            and relation["source_asin"] != relation["matched_asin"]
            and str(relation["row"]["fitment_source"] or "") == "4-ASIN fitment summary"
        }
    )
    missing_direct = []
    for source_asin, matched_asin, vehicle_id in sorted(unique_links):
        exists = conn.execute(
            "select 1 from asin_fitments where upper(asin)=? and vehicle_id=? limit 1",
            (matched_asin, vehicle_id),
        ).fetchone()
        if not exists:
            missing_direct.append((source_asin, matched_asin, vehicle_id))
    return {
        "relations": relations,
        "unique_links": unique_links,
        "wrong_source_ids": wrong_source_ids,
        "missing_direct": missing_direct,
        "summary": {
            "parsed_rows": len(relations),
            "variation_links": len(unique_links),
            "wrong_source_fitments": len(wrong_source_ids),
            "missing_matched_fitments": len(missing_direct),
            "source_asins": sorted({item[0] for item in unique_links}),
            "matched_asins": len({item[1] for item in unique_links}),
            "vehicle_ids": len({item[2] for item in unique_links}),
        },
    }


def apply() -> dict:
    preview_conn = sqlite3.connect(DB_PATH)
    preview_conn.row_factory = sqlite3.Row
    try:
        preview = audit(preview_conn)
    finally:
        preview_conn.close()
    backup = snapshot_database()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    created_direct = 0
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
                foreign key(vehicle_id) references vehicles(id),
                unique(source_asin, matched_asin, vehicle_id)
            )
            """
        )
        stamp = now()
        relation_lookup = {
            (relation["source_asin"], relation["matched_asin"], int(relation["row"]["vehicle_id"])): relation
            for relation in preview["relations"]
        }
        for source_asin, matched_asin, vehicle_id in sorted(preview["unique_links"]):
            relation = relation_lookup[(source_asin, matched_asin, vehicle_id)]
            row = relation["row"]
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
                    "Company AI 4-ASIN matched variation",
                    row["fitment_note"] or "",
                    stamp,
                    stamp,
                ),
            )
        for source_asin, matched_asin, vehicle_id in preview["missing_direct"]:
            relation = relation_lookup[(source_asin, matched_asin, vehicle_id)]
            row = relation["row"]
            conn.execute(
                """
                insert into asin_fitments(
                    asin,vehicle_id,brand,model,generation,chassis_code,year_start,year_end,
                    engine_code,trim,fitment_confidence,fitment_source,fitment_note,
                    verified_status,created_at,updated_at
                ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    matched_asin,
                    vehicle_id,
                    row["brand"],
                    row["model"],
                    row["generation"],
                    row["chassis_code"],
                    row["year_start"],
                    row["year_end"],
                    row["engine_code"],
                    row["trim"],
                    row["fitment_confidence"],
                    "Company AI matched variation",
                    row["fitment_note"],
                    "Imported",
                    stamp,
                    stamp,
                ),
            )
            created_direct += 1
        if preview["wrong_source_ids"]:
            placeholders = ",".join("?" for _ in preview["wrong_source_ids"])
            conn.execute(f"delete from asin_fitments where id in ({placeholders})", tuple(preview["wrong_source_ids"]))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    verify_conn = sqlite3.connect(DB_PATH)
    verify_conn.row_factory = sqlite3.Row
    try:
        remaining_wrong = audit(verify_conn)["summary"]["wrong_source_fitments"]
        link_count = verify_conn.execute("select count(*) from asin_variation_vehicle_links").fetchone()[0]
        duplicate_count = verify_conn.execute(
            """
            select count(*) from (
                select source_asin,matched_asin,vehicle_id,count(*) n
                from asin_variation_vehicle_links
                group by source_asin,matched_asin,vehicle_id
                having count(*)>1
            )
            """
        ).fetchone()[0]
    finally:
        verify_conn.close()
    return {
        **preview["summary"],
        "backup": str(backup),
        "created_missing_matched_fitments": created_direct,
        "deleted_wrong_source_fitments": len(preview["wrong_source_ids"]),
        "remaining_wrong_source_fitments": remaining_wrong,
        "saved_variation_links": link_count,
        "duplicate_variation_links": duplicate_count,
    }


def verify() -> dict:
    backups = sorted(BACKUP_DIR.glob("prod_before_4asin_variation_cleanup_*.sqlite"), key=lambda path: path.stat().st_mtime, reverse=True)
    if not backups:
        raise RuntimeError("No variation-cleanup backup found")
    backup = backups[0]
    conn = sqlite3.connect(DB_PATH)
    backup_conn = sqlite3.connect(backup)
    try:
        duplicate_vehicles = conn.execute(
            """
            select count(*) from (
                select lower(v.brand),lower(v.model),coalesce(v.year_start,0),coalesce(v.year_end,0),count(*) n
                from vehicles v
                where v.id in (select vehicle_id from asin_variation_vehicle_links)
                group by 1,2,3,4
                having count(*)>1
            )
            """
        ).fetchone()[0]
        aliases = conn.execute(
            "select count(*) from vehicle_alias where alias_name in (?,?,?,?)",
            ("F150", "Ford F150", "RAM 1500", "Wrangler JL"),
        ).fetchone()[0]
        conn.row_factory = sqlite3.Row
        wrong_rows = audit(conn)["summary"]["wrong_source_fitments"]
        return {
            "backup": str(backup),
            "backup_size": backup.stat().st_size,
            "backup_integrity": backup_conn.execute("pragma integrity_check").fetchone()[0],
            "variation_links": conn.execute("select count(*) from asin_variation_vehicle_links").fetchone()[0],
            "relevant_vehicle_duplicates": duplicate_vehicles,
            "relevant_aliases": aliases,
            "wrong_source_rows": wrong_rows,
        }
    finally:
        backup_conn.close()
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.apply:
        result = apply()
    elif args.verify:
        result = verify()
    else:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        try:
            result = audit(conn)["summary"]
        finally:
            conn.close()
    print(json.dumps(result, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
