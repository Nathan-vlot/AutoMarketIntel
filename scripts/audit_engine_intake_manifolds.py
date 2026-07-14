import json
import sqlite3


DB_PATH = "data/production/prod.sqlite"


def rows(conn, sql, args=()):
    return [dict(row) for row in conn.execute(sql, args).fetchall()]


def main():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cats = rows(
        conn,
        """
        select id, category_code, category_name, category_name_en,
               monthly_sales, monthly_revenue, product_count, brand_count, seller_count,
               status, source_file, updated_at
        from category_market_library
        where lower(coalesce(category_name,'')) like '%intake manifold%'
           or lower(coalesce(category_name_en,'')) like '%intake manifold%'
           or lower(coalesce(category_name,'')) like '%engine intake%'
           or lower(coalesce(category_name_en,'')) like '%engine intake%'
        order by id
        """,
    )
    output = {"categories": []}
    for cat in cats:
        cid = cat["id"]
        detail = {
            "category": cat,
            "related_counts": rows(
                conn,
                """
                select
                  count(*) as total,
                  sum(case when coalesce(relation_status,'') like '%剔除%' or lower(coalesce(relation_status,'')) like '%exclude%' then 1 else 0 end) as excluded_like,
                  sum(case when coalesce(monthly_sales,0)>0 or coalesce(market_monthly_sales,0)>0 or coalesce(latest_monthly_sales,0)>0 then 1 else 0 end) as rows_with_sales,
                  sum(coalesce(monthly_sales,0)) as monthly_sales_sum,
                  sum(coalesce(monthly_revenue,0)) as monthly_revenue_sum,
                  sum(coalesce(market_monthly_sales,0)) as market_monthly_sales_sum,
                  sum(coalesce(market_monthly_revenue,0)) as market_monthly_revenue_sum,
                  sum(coalesce(latest_monthly_sales,0)) as latest_monthly_sales_sum,
                  sum(coalesce(latest_monthly_revenue,0)) as latest_monthly_revenue_sum
                from category_related_asin
                where category_id=?
                """,
                (cid,),
            )[0],
            "top_related": rows(
                conn,
                """
                select asin, product_title, relation_status, monthly_sales, monthly_revenue,
                       market_monthly_sales, market_monthly_revenue,
                       latest_monthly_sales, latest_monthly_revenue,
                       price, reviews, rating
                from category_related_asin
                where category_id=?
                order by coalesce(market_monthly_revenue, monthly_revenue, latest_monthly_revenue, 0) desc
                limit 12
                """,
                (cid,),
            ),
            "snapshots": rows(
                conn,
                """
                select id, import_type, source_file, row_count, matched_existing_count,
                       updated_included_count, updated_excluded_count, unmatched_count, created_at
                from category_update_snapshot
                where category_id=?
                order by created_at desc
                limit 5
                """,
                (cid,),
            ),
        }
        output["categories"].append(detail)
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
