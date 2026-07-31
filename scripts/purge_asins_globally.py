from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
DEFAULT_DB = ROOT / "data" / "production" / "prod.sqlite"
BACKUP_DIR = ROOT / "data" / "production" / "database_backups"
ASIN_PATTERN = re.compile(r"^B0[A-Z0-9]{8}$")
REFERENCE_COLUMNS = {"competitor_asin", "source_asin", "matched_asin"}
JSON_COLUMNS = {
    "summary_json",
    "raw_json",
    "decision_json",
    "evidence_json",
    "fitment_suggestion_json",
    "suggestion_json",
}


def quote_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def table_columns(conn: sqlite3.Connection, table: str) -> dict[str, sqlite3.Row]:
    return {str(row["name"]): row for row in conn.execute(f"pragma table_info({quote_identifier(table)})")}


def placeholders(values: set[str]) -> str:
    return ",".join("?" for _ in values)


def normalize_asins(values: list[str]) -> set[str]:
    result = {str(value or "").strip().upper() for value in values}
    invalid = sorted(value for value in result if not ASIN_PATTERN.fullmatch(value))
    if invalid:
        raise SystemExit(f"Invalid ASIN(s): {', '.join(invalid)}")
    return result


def table_names(conn: sqlite3.Connection) -> list[str]:
    return [
        str(row[0])
        for row in conn.execute(
            "select name from sqlite_master where type='table' and name not like 'sqlite_%' order by name"
        )
    ]


def exact_match_count(
    conn: sqlite3.Connection,
    table: str,
    column: str,
    asins: set[str],
) -> int:
    marks = placeholders(asins)
    sql = (
        f"select count(*) from {quote_identifier(table)} "
        f"where upper(trim(coalesce({quote_identifier(column)},''))) in ({marks})"
    )
    return int(conn.execute(sql, tuple(sorted(asins))).fetchone()[0])


def audit(conn: sqlite3.Connection, asins: set[str]) -> dict[str, Any]:
    tables = table_names(conn)
    exact_hits: dict[str, dict[str, int]] = {}
    json_hits: dict[str, dict[str, int]] = {}
    text_mentions: dict[str, dict[str, int]] = {}
    for table in tables:
        columns = table_columns(conn, table)
        for column, metadata in columns.items():
            lowered = column.casefold()
            if lowered == "asin" or lowered in REFERENCE_COLUMNS or lowered == "parent_asin" or lowered == "sample_ref":
                count = exact_match_count(conn, table, column, asins)
                if count:
                    exact_hits.setdefault(table, {})[column] = count
            if lowered in JSON_COLUMNS or lowered in {"asins", "full_text"}:
                conditions = " or ".join(
                    f"instr(upper(coalesce({quote_identifier(column)},'')),?)>0" for _ in asins
                )
                count = int(
                    conn.execute(
                        f"select count(*) from {quote_identifier(table)} where {conditions}",
                        tuple(sorted(asins)),
                    ).fetchone()[0]
                )
                if count:
                    json_hits.setdefault(table, {})[column] = count
            declared_type = str(metadata["type"] or "").upper()
            already_checked = (
                lowered == "asin"
                or lowered in REFERENCE_COLUMNS
                or lowered == "parent_asin"
                or lowered == "sample_ref"
                or lowered in JSON_COLUMNS
                or lowered in {"asins", "full_text"}
            )
            if not already_checked and any(token in declared_type for token in ("TEXT", "CHAR", "CLOB")):
                conditions = " or ".join(
                    f"instr(upper(coalesce({quote_identifier(column)},'')),?)>0" for _ in asins
                )
                count = int(
                    conn.execute(
                        f"select count(*) from {quote_identifier(table)} where {conditions}",
                        tuple(sorted(asins)),
                    ).fetchone()[0]
                )
                if count:
                    text_mentions.setdefault(table, {})[column] = count

    marks = placeholders(asins)
    affected_categories = [
        int(row[0])
        for row in conn.execute(
            f"""
            select distinct category_id
            from category_related_asin
            where category_id is not null
              and (
                upper(trim(coalesce(asin,''))) in ({marks})
                or upper(trim(coalesce(parent_asin,''))) in ({marks})
              )
            order by category_id
            """,
            tuple(sorted(asins)) * 2,
        )
    ]
    categories = [
        dict(row)
        for row in conn.execute(
            f"""
            select id,category_code,category_name,monthly_sales,monthly_revenue,product_count
            from category_market_library
            where id in ({placeholders(set(map(str, affected_categories)))})
            order by id
            """,
            tuple(affected_categories),
        )
    ] if affected_categories else []
    return {
        "asins": sorted(asins),
        "exact_hits": exact_hits,
        "json_or_text_hits": json_hits,
        "other_text_mentions": text_mentions,
        "affected_category_ids": affected_categories,
        "affected_categories_before": categories,
    }


def create_backup(db_path: Path, asin_count: int) -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backup = BACKUP_DIR / f"prod-before-purge-{asin_count}-asins-{datetime.now():%Y%m%d-%H%M%S}.sqlite"
    source = sqlite3.connect(db_path)
    destination = sqlite3.connect(backup)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()
    return backup


def scrub_json_value(value: Any, asins: set[str]) -> Any:
    if isinstance(value, dict):
        return {
            key: scrub_json_value(item, asins)
            for key, item in value.items()
            if str(item or "").strip().upper() not in asins
        }
    if isinstance(value, list):
        return [
            scrub_json_value(item, asins)
            for item in value
            if str(item or "").strip().upper() not in asins
        ]
    if isinstance(value, str):
        scrubbed = value
        for asin in asins:
            scrubbed = re.sub(re.escape(asin), "[deleted ASIN]", scrubbed, flags=re.IGNORECASE)
        return scrubbed
    return value


def scrub_json_columns(
    conn: sqlite3.Connection,
    table: str,
    columns: dict[str, sqlite3.Row],
    asins: set[str],
) -> int:
    json_columns = [column for column in columns if column.casefold() in JSON_COLUMNS]
    if not json_columns:
        return 0
    primary_keys = [column for column, meta in columns.items() if int(meta["pk"] or 0) > 0]
    if len(primary_keys) != 1:
        return 0
    primary_key = primary_keys[0]
    changed = 0
    for column in json_columns:
        conditions = " or ".join(
            f"instr(upper(coalesce({quote_identifier(column)},'')),?)>0" for _ in asins
        )
        rows = conn.execute(
            f"""
            select {quote_identifier(primary_key)} as row_key,{quote_identifier(column)} as payload
            from {quote_identifier(table)}
            where {conditions}
            """,
            tuple(sorted(asins)),
        ).fetchall()
        for row in rows:
            payload = str(row["payload"] or "")
            try:
                scrubbed = json.dumps(
                    scrub_json_value(json.loads(payload), asins),
                    ensure_ascii=False,
                    default=str,
                )
            except (TypeError, ValueError, json.JSONDecodeError):
                scrubbed = scrub_json_value(payload, asins)
            conn.execute(
                f"""
                update {quote_identifier(table)}
                set {quote_identifier(column)}=?
                where {quote_identifier(primary_key)}=?
                """,
                (scrubbed, row["row_key"]),
            )
            changed += 1
    return changed


def purge_database(conn: sqlite3.Connection, asins: set[str], affected_categories: list[int]) -> dict[str, Any]:
    marks = placeholders(asins)
    args = tuple(sorted(asins))
    deleted: dict[str, int] = {}
    references_deleted: dict[str, int] = {}
    references_cleared: dict[str, int] = {}
    json_scrubbed: dict[str, int] = {}
    attachment_paths: list[str] = []

    if "asin_attachments" in table_names(conn):
        attachment_columns = table_columns(conn, "asin_attachments")
        path_column = next(
            (column for column in attachment_columns if column.casefold() in {"file_path", "stored_path", "path"}),
            None,
        )
        if path_column:
            attachment_paths = [
                str(row[0])
                for row in conn.execute(
                    f"""
                    select {quote_identifier(path_column)}
                    from asin_attachments
                    where upper(trim(coalesce(asin,''))) in ({marks})
                    """,
                    args,
                )
                if row[0]
            ]

    for table in table_names(conn):
        columns = table_columns(conn, table)
        lowered = {column.casefold(): column for column in columns}
        asin_column = lowered.get("asin")
        if asin_column:
            cursor = conn.execute(
                f"""
                delete from {quote_identifier(table)}
                where upper(trim(coalesce({quote_identifier(asin_column)},''))) in ({marks})
                """,
                args,
            )
            if cursor.rowcount:
                deleted[table] = int(cursor.rowcount)

        if table == "category_related_asin" and "parent_asin" in lowered:
            cursor = conn.execute(
                f"""
                update category_related_asin
                set parent_asin=null
                where upper(trim(coalesce(parent_asin,''))) in ({marks})
                """,
                args,
            )
            if cursor.rowcount:
                references_cleared["category_related_asin.parent_asin"] = int(cursor.rowcount)

        for reference in REFERENCE_COLUMNS:
            reference_column = lowered.get(reference)
            if not reference_column:
                continue
            if table == "core_data_entries" and reference == "competitor_asin":
                cursor = conn.execute(
                    f"""
                    delete from core_data_entries
                    where upper(trim(coalesce(competitor_asin,''))) in ({marks})
                    """,
                    args,
                )
            elif table == "asin_variation_vehicle_links":
                cursor = conn.execute(
                    f"""
                    delete from asin_variation_vehicle_links
                    where upper(trim(coalesce({quote_identifier(reference_column)},''))) in ({marks})
                    """,
                    args,
                )
            else:
                nullable = int(columns[reference_column]["notnull"] or 0) == 0
                if nullable:
                    cursor = conn.execute(
                        f"""
                        update {quote_identifier(table)}
                        set {quote_identifier(reference_column)}=null
                        where upper(trim(coalesce({quote_identifier(reference_column)},''))) in ({marks})
                        """,
                        args,
                    )
                    if cursor.rowcount:
                        references_cleared[f"{table}.{reference_column}"] = int(cursor.rowcount)
                    continue
                cursor = conn.execute(
                    f"""
                    delete from {quote_identifier(table)}
                    where upper(trim(coalesce({quote_identifier(reference_column)},''))) in ({marks})
                    """,
                    args,
                )
            if cursor.rowcount:
                references_deleted[f"{table}.{reference_column}"] = int(cursor.rowcount)

        sample_ref = lowered.get("sample_ref")
        if sample_ref:
            cursor = conn.execute(
                f"""
                delete from {quote_identifier(table)}
                where upper(trim(coalesce({quote_identifier(sample_ref)},''))) in ({marks})
                """,
                args,
            )
            if cursor.rowcount:
                references_deleted[f"{table}.{sample_ref}"] = int(cursor.rowcount)

        scrubbed_count = scrub_json_columns(conn, table, columns, asins)
        if scrubbed_count:
            json_scrubbed[table] = scrubbed_count

    if "ocr_summary" in table_names(conn):
        conditions = " or ".join(
            "(instr(upper(coalesce(asins,'')),?)>0 or instr(upper(coalesce(full_text,'')),?)>0)"
            for _ in asins
        )
        params: list[str] = []
        for asin in sorted(asins):
            params.extend([asin, asin])
        cursor = conn.execute(f"delete from ocr_summary where {conditions}", tuple(params))
        if cursor.rowcount:
            deleted["ocr_summary"] = deleted.get("ocr_summary", 0) + int(cursor.rowcount)
        cursor = conn.execute("delete from ocr_detail where file_name not in (select file_name from ocr_summary)")
        if cursor.rowcount:
            deleted["ocr_detail_orphans"] = int(cursor.rowcount)

    if affected_categories:
        category_marks = ",".join("?" for _ in affected_categories)
        conn.execute(
            f"delete from category_decision_cache where category_id in ({category_marks})",
            tuple(affected_categories),
        )
        conn.execute(
            f"delete from category_brand_concentration where category_id in ({category_marks})",
            tuple(affected_categories),
        )
        conn.execute(
            f"delete from category_seller_concentration where category_id in ({category_marks})",
            tuple(affected_categories),
        )
        conn.execute(
            f"delete from category_price_band where category_id in ({category_marks})",
            tuple(affected_categories),
        )

    return {
        "deleted": deleted,
        "reference_rows_deleted": references_deleted,
        "reference_values_cleared": references_cleared,
        "json_rows_scrubbed": json_scrubbed,
        "attachment_paths": attachment_paths,
    }


def delete_attachment_files(paths: list[str]) -> list[str]:
    deleted: list[str] = []
    root = ROOT.resolve()
    for raw_path in paths:
        path = Path(raw_path)
        if not path.is_absolute():
            path = ROOT / path
        try:
            resolved = path.resolve()
        except OSError:
            continue
        if root not in resolved.parents or not resolved.is_file():
            continue
        resolved.unlink()
        deleted.append(str(resolved))
    return deleted


def matching_named_files(asins: set[str]) -> list[str]:
    matches: list[str] = []
    data_root = ROOT / "data"
    if not data_root.exists():
        return matches
    for path in data_root.rglob("*"):
        if not path.is_file():
            continue
        if "database_backups" in path.parts:
            continue
        upper_name = path.name.upper()
        if any(asin in upper_name for asin in asins):
            matches.append(str(path))
    return matches


def recalculate_categories(category_ids: list[int]) -> dict[str, Any]:
    if not category_ids:
        return {}
    import app

    results: dict[str, Any] = {}
    for category_id in category_ids:
        with app.db() as conn:
            concentration = app.rebuild_category_concentration_from_samples(conn, category_id, app.now())
        metrics = app.recalc_category_market_metrics(category_id)
        results[str(category_id)] = {**concentration, **metrics}
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit or fully purge ASINs from the production database.")
    parser.add_argument("asins", nargs="+")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    asins = normalize_asins(args.asins)
    db_path = args.db.resolve()

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        before = audit(conn, asins)
    finally:
        conn.close()

    named_files = matching_named_files(asins)
    if not args.apply:
        print(json.dumps({**before, "matching_named_files": named_files, "mode": "dry-run"}, ensure_ascii=False, indent=2))
        return

    backup = create_backup(db_path, len(asins))
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("begin immediate")
        purge_result = purge_database(conn, asins, before["affected_category_ids"])
        conn.commit()
        integrity = str(conn.execute("pragma integrity_check").fetchone()[0])
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    deleted_files = delete_attachment_files(purge_result.pop("attachment_paths"))
    for raw_path in named_files:
        path = Path(raw_path).resolve()
        if "database_backups" in path.parts or not path.is_file():
            continue
        if ROOT.resolve() not in path.parents:
            continue
        path.unlink()
        deleted_files.append(str(path))

    recalculated = recalculate_categories(before["affected_category_ids"])
    verify_conn = sqlite3.connect(db_path)
    verify_conn.row_factory = sqlite3.Row
    try:
        after = audit(verify_conn, asins)
    finally:
        verify_conn.close()

    print(json.dumps({
        "mode": "applied",
        "backup": str(backup),
        "before": before,
        "purge": purge_result,
        "deleted_files": sorted(set(deleted_files)),
        "recalculated_categories": recalculated,
        "after": after,
        "integrity_check": integrity,
    }, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
