import json
import sqlite3


DB_PATH = "data/production/prod.sqlite"


def main() -> None:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    missing = [
        row["asin"]
        for row in conn.execute(
            """
            select asin
            from product_edits
            where coalesce(amazon_title,'')=''
               or coalesce(brand,'')=''
               or coalesce(image_url,'')=''
               or coalesce(category_path,'')=''
            order by asin
            """
        ).fetchall()
    ]
    output = {}
    sources = [
        (
            "text_entries",
            "title,brand,price,monthly_sales,monthly_revenue,small_bsr,large_bsr,rating_avg,rating_count,launch_date",
        ),
        (
            "product_snapshots",
            "title,brand,category_path,price,monthly_sales,monthly_revenue,small_bsr,large_bsr,rating_avg,review_count",
        ),
        (
            "category_related_asin",
            "product_title,brand,image_url,category_path,price,monthly_sales,monthly_revenue,ranking,reviews,rating",
        ),
    ]
    for asin in missing:
        output[asin] = {}
        for table, columns in sources:
            rows = conn.execute(
                f"select {columns} from {table} where upper(asin)=? limit 3",
                (asin,),
            ).fetchall()
            output[asin][table] = [dict(row) for row in rows]
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
