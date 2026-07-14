import argparse
import sqlite3
from pathlib import Path


TEXT_FIELDS = [
    "brand",
    "product_title",
    "image_url",
    "category_path",
    "sub_category",
    "sub_category_bsr",
    "bullet_points",
    "product_overview",
    "source_url",
    "parent_asin",
    "seller",
    "fulfillment",
    "launch_date",
]

NUMBER_FIELDS = [
    "price",
    "reviews",
    "rating",
    "category_bsr",
]

LATEST_FIELD_MAP = {
    "latest_source_rank": "ranking",
    "latest_monthly_sales": "monthly_sales",
    "latest_monthly_revenue": "monthly_revenue",
    "latest_price": "price",
    "latest_reviews": "reviews",
    "latest_rating": "rating",
    "latest_category_bsr": "category_bsr",
}


def blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--target-category", required=True, type=int)
    parser.add_argument("--source-category", required=True, type=int)
    args = parser.parse_args()

    db_path = Path(args.db)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    source_rows = conn.execute(
        "select * from category_related_asin where category_id=?",
        (args.source_category,),
    ).fetchall()
    source_category = conn.execute(
        "select source_file from category_market_library where id=?",
        (args.source_category,),
    ).fetchone()
    source_file = source_category["source_file"] if source_category else ""
    source_by_asin = {str(row["asin"] or "").upper(): dict(row) for row in source_rows}

    target_rows = conn.execute(
        "select * from category_related_asin where category_id=?",
        (args.target_category,),
    ).fetchall()

    updated = 0
    filled_fields = 0
    for target in target_rows:
        asin = str(target["asin"] or "").upper()
        source = source_by_asin.get(asin)
        if not source:
            continue

        changes = {}
        for field in TEXT_FIELDS:
            if blank(target[field]) and not blank(source[field]):
                changes[field] = source[field]
        for field in NUMBER_FIELDS:
            if target[field] is None and source[field] is not None:
                changes[field] = source[field]
        for target_field, source_field in LATEST_FIELD_MAP.items():
            if source[source_field] is not None:
                changes[target_field] = source[source_field]
        if source.get("imported_at"):
            changes["latest_sales_sample_time"] = source["imported_at"]
        if source_file:
            changes["latest_sales_source_file"] = source_file

        if not changes:
            continue

        assignments = ", ".join(f"{field}=?" for field in changes)
        conn.execute(
            f"update category_related_asin set {assignments} where id=?",
            [*changes.values(), target["id"]],
        )
        updated += 1
        filled_fields += len(changes)

    conn.commit()
    print(f"updated_asins={updated}")
    print(f"filled_fields={filled_fields}")


if __name__ == "__main__":
    main()
