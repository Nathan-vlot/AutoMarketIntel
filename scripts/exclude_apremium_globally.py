from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "production" / "prod.sqlite"
BACKUP_DIR = ROOT / "data" / "production" / "database_backups"
NOW = datetime.now().replace(microsecond=0).isoformat()

KNOWN_APREMIUM_ASINS_BY_CATEGORY = {
    5: {"B0CNH4LLK1"},
    21: {
        "B08VRXTBRK", "B08VS3SFCC", "B092J8FCX5", "B092J9SR5Y", "B092J9VP31",
        "B097JW2JYG", "B097JW5X43", "B097JW93NH", "B097JX7XKK", "B098JWWWW1",
        "B09JK8ZVN2", "B09K5BTHZY", "B09K5C2RLF", "B09K5CB46Z", "B09K5DC6SQ",
        "B0B4ZZ8NCT", "B0FNWMD2CM",
    },
    25: {"B0CRHQCNMB", "B0DTT4RYXW"},
    27: {"B08834T85N", "B0BJZGWPHD", "B0BS42JG2L", "B0BVBHVDTZ"},
    28: {"B09PH1Q3Z5", "B0B7X8X8LP", "B0BW3VTHJR", "B0BXDJK6JM", "B0BXFFP8DL", "B0CJY5L8Q7", "B0D6WBD9P2", "B0D8BGQWVT"},
}


def table_columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [str(row[1]) for row in conn.execute(f"pragma table_info('{table}')")]


def main() -> None:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backup = BACKUP_DIR / f"prod-before-apremium-global-exclusion-{datetime.now():%Y%m%d-%H%M%S}.sqlite"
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
        conn.executescript(
            """
            create table if not exists global_excluded_brand (
                brand_key text primary key,
                brand_name text not null,
                reason text,
                created_at text,
                updated_at text
            );
            create table if not exists global_excluded_asin (
                asin text primary key,
                brand_key text,
                reason text,
                created_at text,
                updated_at text
            );
            """
        )
        conn.execute(
            """
            insert into global_excluded_brand(brand_key,brand_name,reason,created_at,updated_at)
            values('apremium','A-Premium','User-requested global sample exclusion',?,?)
            on conflict(brand_key) do update set
                brand_name=excluded.brand_name,reason=excluded.reason,updated_at=excluded.updated_at
            """,
            (NOW, NOW),
        )

        tables = [str(row[0]) for row in conn.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'")]
        brand_sources: list[tuple[str, str, list[str]]] = []
        for table in tables:
            cols = table_columns(conn, table)
            asin_col = next((col for col in cols if col.casefold() == "asin"), None)
            brand_cols = [col for col in cols if "brand" in col.casefold() and col.casefold() != "brand_count"]
            if asin_col and brand_cols:
                brand_sources.append((table, asin_col, brand_cols))

        asins: set[str] = set().union(*KNOWN_APREMIUM_ASINS_BY_CATEGORY.values())
        for table, asin_col, brand_cols in brand_sources:
            condition = " or ".join(
                f"lower(replace(replace(replace(coalesce(\"{col}\",''),'-',''),' ',''),'_',''))='apremium'"
                for col in brand_cols
            )
            for row in conn.execute(
                f"select distinct upper(trim(\"{asin_col}\")) as asin from \"{table}\" where ({condition}) and coalesce(trim(\"{asin_col}\"),'')<>''"
            ):
                asins.add(str(row["asin"]))
        marks = ",".join("?" for _ in asins)
        asin_args = tuple(sorted(asins))
        affected_categories = sorted(set(KNOWN_APREMIUM_ASINS_BY_CATEGORY) | {
            int(row[0])
            for row in conn.execute(
                f"select distinct category_id from category_related_asin where upper(asin) in ({marks}) and category_id is not null",
                asin_args,
            )
        })
        category_asins = {
            (int(row["category_id"]), str(row["asin"]).upper())
            for row in conn.execute(
                f"select distinct category_id,asin from category_related_asin where upper(asin) in ({marks}) and category_id is not null",
                asin_args,
            )
        }
        category_asins.update(
            (category_id, asin)
            for category_id, known_asins in KNOWN_APREMIUM_ASINS_BY_CATEGORY.items()
            for asin in known_asins
        )
        conn.executemany(
            """
            insert into category_excluded_asin(category_id,asin,reason,created_at)
            values(?,?,'global_brand_exclusion:A-Premium',?)
            on conflict(category_id,asin) do update set reason=excluded.reason,created_at=excluded.created_at
            """,
            [(category_id, asin, NOW) for category_id, asin in sorted(category_asins)],
        )
        conn.executemany(
            """
            insert into global_excluded_asin(asin,brand_key,reason,created_at,updated_at)
            values(?,'apremium','A-Premium global exclusion',?,?)
            on conflict(asin) do update set brand_key='apremium',reason=excluded.reason,updated_at=excluded.updated_at
            """,
            [(asin, NOW, NOW) for asin in sorted(asins)],
        )

        purge_counts: dict[str, int] = {}
        protected = {"global_excluded_asin", "global_excluded_brand", "category_excluded_asin"}
        asin_like_names = {"asin", "competitor_asin", "parent_asin", "source_asin", "matched_asin"}
        for table in tables:
            if table in protected:
                continue
            cols = table_columns(conn, table)
            asin_cols = [col for col in cols if col.casefold() in asin_like_names]
            if not asin_cols:
                continue
            condition = " or ".join(f"upper(trim(coalesce(\"{col}\",''))) in ({marks})" for col in asin_cols)
            params = asin_args * len(asin_cols)
            before = conn.execute(f"select count(*) from \"{table}\" where {condition}", params).fetchone()[0]
            if before:
                conn.execute(f"delete from \"{table}\" where {condition}", params)
                purge_counts[table] = int(before)

        conn.execute(
            "delete from category_brand_concentration where lower(replace(replace(replace(coalesce(brand,''),'-',''),' ',''),'_',''))='apremium'"
        )
        if affected_categories:
            category_marks = ",".join("?" for _ in affected_categories)
            conn.execute(f"delete from category_trend where category_id in ({category_marks})", tuple(affected_categories))
            conn.execute(f"delete from category_decision_cache where category_id in ({category_marks})", tuple(affected_categories))
            conn.execute(f"delete from category_price_band where category_id in ({category_marks})", tuple(affected_categories))
            conn.execute(f"delete from category_brand_concentration where category_id in ({category_marks})", tuple(affected_categories))
            conn.execute(f"delete from category_seller_concentration where category_id in ({category_marks})", tuple(affected_categories))
        conn.commit()

        print(json.dumps({
            "backup": str(backup),
            "excluded_brand": "A-Premium",
            "excluded_asins": sorted(asins),
            "affected_categories": affected_categories,
            "purge_counts": purge_counts,
            "integrity": conn.execute("pragma integrity_check").fetchone()[0],
        }, ensure_ascii=False, indent=2))
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
