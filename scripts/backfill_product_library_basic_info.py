import json
import sqlite3
from datetime import datetime


DB_PATH = "data/production/prod.sqlite"

TEXT_BAD_TITLES = {"", "hide", "my list"}
NUMERIC_FIELDS = {
    "price",
    "monthly_sales",
    "monthly_revenue",
    "small_bsr",
    "large_bsr",
    "rating_avg",
    "review_count",
}


def clean_text(value):
    text = str(value or "").strip()
    return text


def usable_title(value):
    title = clean_text(value)
    if title.lower() in TEXT_BAD_TITLES:
        return ""
    if len(title) > 180 and title.count("�") > 10:
        return ""
    return title


def first_value(*values):
    for value in values:
        if value not in (None, ""):
            return value
    return None


def main() -> None:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    updated = 0
    changes = []
    rows = conn.execute("select * from product_edits order by asin").fetchall()
    for row in rows:
        asin = str(row["asin"] or "").upper().strip()
        if not asin:
            continue
        text = conn.execute(
            "select * from text_entries where upper(asin)=? order by created_at desc limit 1",
            (asin,),
        ).fetchone()
        snapshot = conn.execute(
            "select * from product_snapshots where upper(asin)=? order by imported_at desc limit 1",
            (asin,),
        ).fetchone()
        category = conn.execute(
            """
            select * from category_related_asin
            where upper(asin)=?
            order by
              case when coalesce(image_url,'')<>'' then 0 else 1 end,
              imported_at desc
            limit 1
            """,
            (asin,),
        ).fetchone()
        text = dict(text) if text else {}
        snapshot = dict(snapshot) if snapshot else {}
        category = dict(category) if category else {}

        values = {}
        title = first_value(
            usable_title(category.get("product_title")),
            usable_title(text.get("title")),
            usable_title(snapshot.get("title")),
        )
        if not row["amazon_title"] and title:
            values["amazon_title"] = title
        for field, source_values in {
            "brand": [category.get("brand"), text.get("brand"), snapshot.get("brand")],
            "image_url": [category.get("image_url")],
            "category_path": [category.get("category_path"), snapshot.get("category_path")],
            "price": [category.get("price"), text.get("price"), snapshot.get("price")],
            "monthly_sales": [category.get("monthly_sales"), text.get("monthly_sales"), snapshot.get("monthly_sales")],
            "monthly_revenue": [category.get("monthly_revenue"), text.get("monthly_revenue"), snapshot.get("monthly_revenue")],
            "small_bsr": [text.get("small_bsr"), snapshot.get("small_bsr")],
            "large_bsr": [text.get("large_bsr"), snapshot.get("large_bsr")],
            "rating_avg": [category.get("rating"), text.get("rating_avg"), snapshot.get("rating_avg")],
            "review_count": [category.get("reviews"), text.get("rating_count"), snapshot.get("review_count")],
            "first_available_date": [text.get("launch_date")],
        }.items():
            if row[field] in (None, ""):
                value = first_value(*source_values)
                if value not in (None, ""):
                    values[field] = value
        if not row["amazon_url"]:
            values["amazon_url"] = f"https://www.amazon.com/dp/{asin}"
        if not values:
            continue
        values["updated_at"] = datetime.now().isoformat(timespec="seconds")
        assignments = ",".join(f"{key}=?" for key in values)
        conn.execute(
            f"update product_edits set {assignments} where upper(asin)=?",
            [values[key] for key in values] + [asin],
        )
        updated += 1
        changes.append({"asin": asin, "fields": sorted(values)})
    conn.commit()
    print(json.dumps({"updated": updated, "changes": changes}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
