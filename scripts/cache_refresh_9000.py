from __future__ import annotations

import json
import sqlite3
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


DB_PATH = Path("data/test/test.sqlite")
BASE_URL = "http://127.0.0.1:9000"
MAX_PRODUCT_FETCH = 120
MAX_CATEGORY_IMAGE_FETCH = 120


def post_json(path: str, payload: dict[str, Any] | None = None, timeout: int = 35) -> dict[str, Any]:
    body = json.dumps(payload or {}).encode("utf-8")
    req = urllib.request.Request(
        f"{BASE_URL}{path}",
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="ignore") or "{}")


def table_exists(conn: sqlite3.Connection, table: str) -> bool:
    return bool(conn.execute("select 1 from sqlite_master where type='table' and name=?", (table,)).fetchone())


def distinct_asins(conn: sqlite3.Connection, table: str) -> set[str]:
    if not table_exists(conn, table):
        return set()
    return {
        str(row["asin"] or "").upper().strip()
        for row in conn.execute(f"select distinct asin from {table} where coalesce(asin,'')<>''").fetchall()
        if str(row["asin"] or "").strip()
    }


def product_scope_asins(conn: sqlite3.Connection) -> set[str]:
    # Product scope only: explicit product records and manual platform/vehicle fitments.
    # Deliberately excludes category_related_asin so Market/category samples do not enter product_edits.
    asins: set[str] = set()
    for table in [
        "product_edits",
        "manual_entries",
        "text_entries",
        "core_data_entries",
        "candidate_asin",
        "asin_platform_fitments",
        "asin_fitments",
    ]:
        asins |= distinct_asins(conn, table)
    return {asin for asin in asins if len(asin) == 10 and asin.startswith("B0")}


def product_fetch_targets(conn: sqlite3.Connection) -> list[str]:
    scoped = product_scope_asins(conn)
    rows = conn.execute("select asin, amazon_title, image_url from product_edits").fetchall() if table_exists(conn, "product_edits") else []
    edits = {str(row["asin"] or "").upper().strip(): dict(row) for row in rows}
    targets = []
    for asin in sorted(scoped):
        edit = edits.get(asin, {})
        if not str(edit.get("amazon_title") or "").strip() or not str(edit.get("image_url") or "").strip():
            targets.append(asin)
    return targets


def sync_category_rows_from_product_cache(conn: sqlite3.Connection) -> int:
    if not table_exists(conn, "category_related_asin") or not table_exists(conn, "product_edits"):
        return 0
    cur = conn.cursor()
    cur.execute(
        """
        update category_related_asin
        set
          product_title=coalesce(nullif(product_title,''), (
            select amazon_title from product_edits p
            where upper(p.asin)=upper(category_related_asin.asin)
              and coalesce(p.amazon_title,'')<>''
            limit 1
          )),
          brand=coalesce(nullif(brand,''), (
            select brand from product_edits p
            where upper(p.asin)=upper(category_related_asin.asin)
              and coalesce(p.brand,'')<>''
            limit 1
          )),
          image_url=coalesce(nullif(image_url,''), (
            select image_url from product_edits p
            where upper(p.asin)=upper(category_related_asin.asin)
              and coalesce(p.image_url,'')<>''
            limit 1
          ))
        where exists (
          select 1 from product_edits p
          where upper(p.asin)=upper(category_related_asin.asin)
        )
        """
    )
    conn.commit()
    return cur.rowcount


def category_ids(conn: sqlite3.Connection) -> list[int]:
    if not table_exists(conn, "category_market_library"):
        return []
    return [
        int(row["id"])
        for row in conn.execute(
            "select id from category_market_library where coalesce(status,'') <> 'archived_duplicate' order by id"
        ).fetchall()
    ]


def category_missing_image_count(conn: sqlite3.Connection, category_id: int) -> int:
    return int(
        conn.execute(
            "select count(*) n from category_related_asin where category_id=? and coalesce(image_url,'')=''",
            (category_id,),
        ).fetchone()["n"]
        or 0
    )


def audit(conn: sqlite3.Connection) -> dict[str, Any]:
    def count(sql: str, args: tuple[Any, ...] = ()) -> int:
        return int(conn.execute(sql, args).fetchone()[0] or 0)

    return {
        "product_scope_asins": len(product_scope_asins(conn)),
        "product_edits": count("select count(*) from product_edits") if table_exists(conn, "product_edits") else 0,
        "product_edits_missing_title": count("select count(*) from product_edits where coalesce(amazon_title,'')=''") if table_exists(conn, "product_edits") else 0,
        "product_edits_missing_image": count("select count(*) from product_edits where coalesce(image_url,'')=''") if table_exists(conn, "product_edits") else 0,
        "category_related_asin": count("select count(*) from category_related_asin") if table_exists(conn, "category_related_asin") else 0,
        "category_missing_title": count("select count(*) from category_related_asin where coalesce(product_title,'')=''") if table_exists(conn, "category_related_asin") else 0,
        "category_missing_image": count("select count(*) from category_related_asin where coalesce(image_url,'')=''") if table_exists(conn, "category_related_asin") else 0,
    }


def main() -> None:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    before = audit(conn)
    product_targets = product_fetch_targets(conn)
    product_results: list[dict[str, Any]] = []

    for asin in product_targets[:MAX_PRODUCT_FETCH]:
        try:
            result = post_json("/api/amazon-url", {"asin": asin})
            saved = result.get("saved") or {}
            product_results.append(
                {
                    "asin": asin,
                    "ok": bool(result.get("ok")),
                    "title": bool(saved.get("amazon_title")),
                    "image": bool(saved.get("image_url")),
                    "warning": result.get("warning") or "",
                }
            )
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError) as exc:
            product_results.append({"asin": asin, "ok": False, "warning": str(exc)})
        time.sleep(0.25)

    conn.close()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    synced_from_product = sync_category_rows_from_product_cache(conn)

    category_results: list[dict[str, Any]] = []
    category_image_budget = MAX_CATEGORY_IMAGE_FETCH
    for category_id in category_ids(conn):
        if category_image_budget <= 0:
            break
        attempts = 0
        updated_total = 0
        while attempts < 8 and category_missing_image_count(conn, category_id) > 0 and category_image_budget > 0:
            attempts += 1
            try:
                limit = min(20, category_image_budget)
                result = post_json(f"/api/categories/{category_id}/related-images", {"limit": limit}, timeout=80)
                updated = int(result.get("updated") or 0)
                checked = int(result.get("checked") or 0)
                category_image_budget -= checked
                updated_total += updated
                if not checked or not updated:
                    break
            except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError) as exc:
                category_results.append({"category_id": category_id, "ok": False, "warning": str(exc)})
                break
            time.sleep(0.25)
        if updated_total or attempts:
            category_results.append(
                {
                    "category_id": category_id,
                    "attempts": attempts,
                    "updated_images": updated_total,
                    "remaining_missing_images": category_missing_image_count(conn, category_id),
                }
            )

    after = audit(conn)
    print(
        json.dumps(
            {
                "before": before,
                "product_fetch_targets": len(product_targets),
                "product_fetch_ok": sum(1 for row in product_results if row.get("ok")),
                "product_fetch_with_title": sum(1 for row in product_results if row.get("title")),
                "product_fetch_with_image": sum(1 for row in product_results if row.get("image")),
                "product_fetch_warnings": [row for row in product_results if row.get("warning")][:20],
                "synced_category_rows_from_product_cache": synced_from_product,
                "category_image_jobs": category_results,
                "after": after,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
