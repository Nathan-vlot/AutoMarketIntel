from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any


PROD_DB = Path("data/production/prod.sqlite")
TEST_DB = Path("data/test/test.sqlite")


def clean(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def bad_title(value: Any) -> bool:
    text = clean(value).lower()
    if not text:
        return True
    return text.startswith(
        (
            "keyword distribution",
            "total keywords",
            "organic keywords",
            "ppc keywords",
            "fba fees",
            "gross margin",
            "fulfillment",
            "seller",
            "sales graph",
            "variation sold",
        )
    )


def rows_by_asin(conn: sqlite3.Connection, table: str) -> dict[str, dict[str, Any]]:
    return {
        str(row["asin"] or "").upper().strip(): dict(row)
        for row in conn.execute(f"select * from {table} where coalesce(asin,'')<>''").fetchall()
    }


def table_cols(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"pragma table_info({table})").fetchall()}


def product_scope_asins(conn: sqlite3.Connection) -> set[str]:
    scope: set[str] = set()
    for table in [
        "product_edits",
        "manual_entries",
        "text_entries",
        "core_data_entries",
        "candidate_asin",
        "asin_platform_fitments",
        "asin_fitments",
    ]:
        if not conn.execute("select 1 from sqlite_master where type='table' and name=?", (table,)).fetchone():
            continue
        for row in conn.execute(f"select distinct asin from {table} where coalesce(asin,'')<>''").fetchall():
            asin = str(row["asin"] or "").upper().strip()
            if asin:
                scope.add(asin)
    return scope


def should_update(current: Any, incoming: Any, *, title: bool = False) -> bool:
    if incoming in (None, ""):
        return False
    if current in (None, ""):
        return True
    return title and bad_title(current) and not bad_title(incoming)


def main() -> None:
    prod = sqlite3.connect(PROD_DB, timeout=30)
    test = sqlite3.connect(TEST_DB, timeout=30)
    prod.row_factory = sqlite3.Row
    test.row_factory = sqlite3.Row
    prod.execute("pragma busy_timeout=30000")
    stats: dict[str, int] = {}

    def inc(key: str, n: int = 1) -> None:
        stats[key] = stats.get(key, 0) + n

    scope = product_scope_asins(prod)
    prod_edits = rows_by_asin(prod, "product_edits")
    edit_cols = table_cols(prod, "product_edits")
    sync_edit_fields = [
        "amazon_title",
        "brand",
        "image_url",
        "category_path",
        "amazon_url",
        "fitment_type",
        "fitment_suggestion_json",
    ]

    for row in test.execute("select * from product_edits where coalesce(asin,'')<>''").fetchall():
        incoming = dict(row)
        asin = str(incoming.get("asin") or "").upper().strip()
        if asin not in scope:
            inc("product_edits.skipped_not_product_scope")
            continue
        current = prod_edits.get(asin)
        if not current:
            cols = ["asin"] + [field for field in sync_edit_fields if field in edit_cols] + (["updated_at"] if "updated_at" in edit_cols else [])
            values = [asin] + [incoming.get(field) for field in cols[1:] if field != "updated_at"]
            if "updated_at" in cols:
                values.append(incoming.get("updated_at"))
            prod.execute(
                f"insert into product_edits({','.join(cols)}) values({','.join(['?'] * len(cols))})",
                values,
            )
            prod_edits[asin] = incoming
            inc("product_edits.inserted_product_scope")
            continue
        for field in sync_edit_fields:
            if field not in edit_cols:
                continue
            if should_update(current.get(field), incoming.get(field), title=(field == "amazon_title")):
                prod.execute("update product_edits set {}=? where upper(asin)=?".format(field), (incoming.get(field), asin))
                current[field] = incoming.get(field)
                inc(f"product_edits.{field}")

    test_related: dict[tuple[int, str], dict[str, Any]] = {}
    for row in test.execute("select * from category_related_asin where coalesce(asin,'')<>''").fetchall():
        rowd = dict(row)
        test_related[(int(rowd["category_id"]), str(rowd["asin"] or "").upper().strip())] = rowd

    related_cols = table_cols(prod, "category_related_asin")
    for row in prod.execute("select * from category_related_asin where coalesce(asin,'')<>''").fetchall():
        current = dict(row)
        key = (int(current["category_id"]), str(current["asin"] or "").upper().strip())
        incoming = test_related.get(key)
        if not incoming:
            continue
        mapping = {
            "product_title": ("product_title", True),
            "brand": ("brand", False),
            "image_url": ("image_url", False),
            "category_path": ("category_path", False),
        }
        for field, (src_field, is_title) in mapping.items():
            if field not in related_cols:
                continue
            if should_update(current.get(field), incoming.get(src_field), title=is_title):
                prod.execute(
                    f"update category_related_asin set {field}=? where id=?",
                    (incoming.get(src_field), current["id"]),
                )
                current[field] = incoming.get(src_field)
                inc(f"category_related_asin.{field}")

    for table, fields in {
        "platforms": ["platform_name", "platform_type", "manufacturer", "image_url"],
        "vehicles": ["brand", "model", "image_url"],
    }.items():
        cols = table_cols(prod, table)
        test_rows = {int(row["id"]): dict(row) for row in test.execute(f"select * from {table}").fetchall()}
        for row in prod.execute(f"select * from {table}").fetchall():
            current = dict(row)
            incoming = test_rows.get(int(current["id"]))
            if not incoming:
                continue
            for field in fields:
                if field not in cols:
                    continue
                if should_update(current.get(field), incoming.get(field)):
                    prod.execute(f"update {table} set {field}=? where id=?", (incoming.get(field), current["id"]))
                    inc(f"{table}.{field}")

    prod.commit()

    audit = {
        "prod_product_edits": prod.execute("select count(*) n from product_edits").fetchone()["n"],
        "prod_product_edits_with_image": prod.execute("select count(*) n from product_edits where coalesce(image_url,'')<>''").fetchone()["n"],
        "prod_category_missing_title": prod.execute("select count(*) n from category_related_asin where coalesce(product_title,'')=''").fetchone()["n"],
        "prod_category_missing_image": prod.execute("select count(*) n from category_related_asin where coalesce(image_url,'')=''").fetchone()["n"],
        "prod_category_related_asin": prod.execute("select count(*) n from category_related_asin").fetchone()["n"],
    }
    print(json.dumps({"updated": stats, "audit": audit}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
