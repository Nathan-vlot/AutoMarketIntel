from __future__ import annotations

import json
import sqlite3
from pathlib import Path


DB_PATH = Path("data/test/test.sqlite")


def scalar(conn: sqlite3.Connection, sql: str, args: tuple = ()) -> int:
    return int(conn.execute(sql, args).fetchone()[0] or 0)


def main() -> None:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    report = {
        "category_count": scalar(conn, "select count(*) from category_market_library where coalesce(status,'') <> 'archived_duplicate'"),
        "empty_categories": [
            dict(row)
            for row in conn.execute(
                """
                select c.id, c.category_code, c.category_name, c.category_name_en
                from category_market_library c
                where coalesce(c.status,'') <> 'archived_duplicate'
                  and not exists(select 1 from category_related_asin r where r.category_id=c.id)
                order by c.id
                """
            ).fetchall()
        ],
        "category_related_missing": {
            "title": scalar(conn, "select count(*) from category_related_asin where coalesce(product_title,'')=''"),
            "brand": scalar(conn, "select count(*) from category_related_asin where coalesce(brand,'')=''"),
            "image": scalar(conn, "select count(*) from category_related_asin where coalesce(image_url,'')=''"),
            "sales": scalar(conn, "select count(*) from category_related_asin where monthly_sales is null"),
            "revenue": scalar(conn, "select count(*) from category_related_asin where monthly_revenue is null"),
            "category_path": scalar(conn, "select count(*) from category_related_asin where coalesce(category_path,'')=''"),
        },
        "product_edits_missing": {
            "amazon_title": scalar(conn, "select count(*) from product_edits where coalesce(amazon_title,'')=''"),
            "brand": scalar(conn, "select count(*) from product_edits where coalesce(brand,'')=''"),
            "image": scalar(conn, "select count(*) from product_edits where coalesce(image_url,'')=''"),
        },
        "platforms": {
            "count": scalar(conn, "select count(*) from platforms"),
            "missing_name": scalar(conn, "select count(*) from platforms where coalesce(platform_name,'')=''"),
            "missing_image": scalar(conn, "select count(*) from platforms where coalesce(image_url,'')=''"),
            "fitments": scalar(conn, "select count(*) from asin_platform_fitments"),
        },
        "vehicles": {
            "count": scalar(conn, "select count(*) from vehicles"),
            "missing_model": scalar(conn, "select count(*) from vehicles where coalesce(model,'')=''"),
            "missing_image": scalar(conn, "select count(*) from vehicles where coalesce(image_url,'')=''"),
            "fitments": scalar(conn, "select count(*) from asin_fitments"),
        },
        "sample_missing_title": [
            dict(row)
            for row in conn.execute(
                """
                select r.asin, r.category_id, c.category_code, c.category_name, r.brand, r.monthly_sales, r.monthly_revenue
                from category_related_asin r
                left join category_market_library c on c.id=r.category_id
                where coalesce(r.product_title,'')=''
                order by r.monthly_revenue desc
                limit 20
                """
            ).fetchall()
        ],
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
