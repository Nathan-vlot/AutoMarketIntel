from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any


DB_PATH = Path("data/test/test.sqlite")
ASIN_RE = re.compile(r"(?<![A-Z0-9])B0[A-Z0-9]{8}(?![A-Z0-9])", re.I)


def clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def is_bad_title(value: Any) -> bool:
    text = clean_text(value)
    lower = text.lower()
    if not text:
        return True
    bad_prefixes = (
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
        "launch date",
        "delivery",
        "prime delivery",
    )
    if lower.startswith(bad_prefixes):
        return True
    metric_hits = sum(
        token in lower
        for token in (
            "sales graph",
            "variation sold",
            "revenue:",
            "fba fees",
            "gross margin",
            "total keywords",
            "organic keywords",
            "keyword distribution",
        )
    )
    return lower.startswith("brand:") and metric_hits >= 3


def first_good(*values: Any) -> Any:
    for value in values:
        if value not in (None, ""):
            return value
    return None


def first_good_title(*values: Any) -> str:
    for value in values:
        text = clean_text(value)
        if text and not is_bad_title(text):
            return text
    return ""


def table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"pragma table_info({table})").fetchall()}


def fetch_by_asin(conn: sqlite3.Connection, table: str) -> dict[str, dict[str, Any]]:
    rows = conn.execute(f"select * from {table}").fetchall()
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        rowd = dict(row)
        asin = str(rowd.get("asin") or "").upper().strip()
        if not asin:
            continue
        current = out.get(asin)
        if not current or str(rowd.get("updated_at") or rowd.get("created_at") or rowd.get("imported_at") or "") >= str(current.get("updated_at") or current.get("created_at") or current.get("imported_at") or ""):
            out[asin] = rowd
    return out


def product_source_map(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    edits = fetch_by_asin(conn, "product_edits") if "product_edits" in table_names(conn) else {}
    texts = fetch_by_asin(conn, "text_entries") if "text_entries" in table_names(conn) else {}
    related = fetch_by_asin(conn, "category_related_asin") if "category_related_asin" in table_names(conn) else {}
    snapshots = {}
    if "product_snapshots" in table_names(conn):
        for row in conn.execute("select * from product_snapshots").fetchall():
            asin = str(row["asin"] or "").upper().strip()
            if not asin:
                continue
            cur = snapshots.setdefault(asin, {})
            rowd = dict(row)
            cur["title"] = first_good_title(cur.get("title"), rowd.get("title")) or cur.get("title") or ""
            for key in ["brand", "category_path", "price", "monthly_sales", "monthly_revenue", "small_bsr", "large_bsr", "rating_avg", "review_count", "seller_count"]:
                cur[key] = first_good(cur.get(key), rowd.get(key))
    all_asins = set(edits) | set(texts) | set(related) | set(snapshots)
    if "asin_platform_fitments" in table_names(conn):
        all_asins |= {
            str(row["asin"] or "").upper().strip()
            for row in conn.execute("select distinct asin from asin_platform_fitments").fetchall()
            if str(row["asin"] or "").strip()
        }
    if "asin_fitments" in table_names(conn):
        all_asins |= {
            str(row["asin"] or "").upper().strip()
            for row in conn.execute("select distinct asin from asin_fitments").fetchall()
            if str(row["asin"] or "").strip()
        }
    out: dict[str, dict[str, Any]] = {}
    for asin in all_asins:
        edit = edits.get(asin, {})
        text = texts.get(asin, {})
        rel = related.get(asin, {})
        snap = snapshots.get(asin, {})
        out[asin] = {
            "asin": asin,
            "title": first_good_title(edit.get("amazon_title"), snap.get("title"), rel.get("product_title"), text.get("title")),
            "brand": first_good(edit.get("brand"), snap.get("brand"), rel.get("brand"), text.get("brand")),
            "image_url": first_good(edit.get("image_url"), rel.get("image_url")),
            "category_path": first_good(edit.get("category_path"), snap.get("category_path"), rel.get("category_path")),
            "price": first_good(edit.get("price"), snap.get("price"), rel.get("price"), text.get("price")),
            "monthly_sales": first_good(edit.get("monthly_sales"), snap.get("monthly_sales"), rel.get("monthly_sales"), text.get("monthly_sales")),
            "monthly_revenue": first_good(edit.get("monthly_revenue"), snap.get("monthly_revenue"), rel.get("monthly_revenue"), text.get("monthly_revenue")),
            "rating": first_good(edit.get("rating_avg"), snap.get("rating_avg"), rel.get("rating"), text.get("rating_avg")),
            "reviews": first_good(edit.get("review_count"), snap.get("review_count"), rel.get("reviews"), rel.get("ratings"), text.get("rating_count")),
            "launch_date": first_good(rel.get("launch_date"), text.get("launch_date")),
        }
    return out


def table_names(conn: sqlite3.Connection) -> set[str]:
    return {row["name"] for row in conn.execute("select name from sqlite_master where type='table'").fetchall()}


def update_if_blank_or_bad(conn: sqlite3.Connection, table: str, row_id: int, col: str, value: Any, bad_title_col: bool = False) -> bool:
    if value in (None, ""):
        return False
    current = conn.execute(f"select {col} from {table} where id=?", (row_id,)).fetchone()[col]
    should_update = current in (None, "")
    if bad_title_col and is_bad_title(current):
        should_update = True
    if should_update:
        conn.execute(f"update {table} set {col}=? where id=?", (value, row_id))
        return True
    return False


def main() -> None:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    names = table_names(conn)
    source = product_source_map(conn)
    stats: dict[str, int] = {}

    def inc(key: str, n: int = 1) -> None:
        stats[key] = stats.get(key, 0) + n

    if "category_related_asin" in names:
        cols = table_columns(conn, "category_related_asin")
        for row in conn.execute("select * from category_related_asin").fetchall():
            asin = str(row["asin"] or "").upper().strip()
            src = source.get(asin, {})
            if not src:
                continue
            mapping = {
                "product_title": ("title", True),
                "brand": ("brand", False),
                "image_url": ("image_url", False),
                "category_path": ("category_path", False),
                "monthly_sales": ("monthly_sales", False),
                "monthly_revenue": ("monthly_revenue", False),
                "price": ("price", False),
                "rating": ("rating", False),
                "reviews": ("reviews", False),
                "launch_date": ("launch_date", False),
            }
            for col, (src_key, bad_title_col) in mapping.items():
                if col in cols and update_if_blank_or_bad(conn, "category_related_asin", row["id"], col, src.get(src_key), bad_title_col):
                    inc(f"category_related_asin.{col}")

    if "asin_platform_fitments" in names:
        cols = table_columns(conn, "asin_platform_fitments")
        if "fitment_confidence" in cols:
            changed = conn.execute(
                "update asin_platform_fitments set fitment_confidence='Manual' where coalesce(fitment_confidence,'')=''"
            ).rowcount
            inc("asin_platform_fitments.fitment_confidence", changed)
        if "verified_status" in cols:
            changed = conn.execute(
                "update asin_platform_fitments set verified_status='Checked' where coalesce(verified_status,'')=''"
            ).rowcount
            inc("asin_platform_fitments.verified_status", changed)

    if "asin_fitments" in names:
        cols = table_columns(conn, "asin_fitments")
        if "fitment_confidence" in cols:
            changed = conn.execute(
                "update asin_fitments set fitment_confidence='Manual' where coalesce(fitment_confidence,'')=''"
            ).rowcount
            inc("asin_fitments.fitment_confidence", changed)
        if "verified_status" in cols:
            changed = conn.execute(
                "update asin_fitments set verified_status='Checked' where coalesce(verified_status,'')=''"
            ).rowcount
            inc("asin_fitments.verified_status", changed)

    conn.commit()

    audit = {
        "categories": conn.execute("select count(*) n from category_market_library where coalesce(status,'') <> 'archived_duplicate'").fetchone()["n"] if "category_market_library" in names else 0,
        "category_empty": conn.execute("select count(*) n from category_market_library c where coalesce(c.status,'') <> 'archived_duplicate' and not exists(select 1 from category_related_asin r where r.category_id=c.id)").fetchone()["n"] if {"category_market_library", "category_related_asin"} <= names else 0,
        "category_related_missing_title": conn.execute("select count(*) n from category_related_asin where coalesce(product_title,'')=''").fetchone()["n"] if "category_related_asin" in names else 0,
        "category_related_missing_image": conn.execute("select count(*) n from category_related_asin where coalesce(image_url,'')=''").fetchone()["n"] if "category_related_asin" in names else 0,
        "platforms": conn.execute("select count(*) n from platforms").fetchone()["n"] if "platforms" in names else 0,
        "platform_missing_image": conn.execute("select count(*) n from platforms where coalesce(image_url,'')=''").fetchone()["n"] if "platforms" in names else 0,
        "platform_fitments": conn.execute("select count(*) n from asin_platform_fitments").fetchone()["n"] if "asin_platform_fitments" in names else 0,
        "vehicle_fitments": conn.execute("select count(*) n from asin_fitments").fetchone()["n"] if "asin_fitments" in names else 0,
    }
    print(json.dumps({"updated": stats, "audit": audit}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
