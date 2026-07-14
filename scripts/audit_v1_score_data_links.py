import json
import sqlite3
import sys


DB_PATH = "data/production/prod.sqlite"


def n(value):
    if value is None or value == "":
        return 0.0
    try:
        return float(str(value).replace(",", "").replace("$", "").strip())
    except ValueError:
        return 0.0


def rows(conn, sql, args=()):
    return [dict(row) for row in conn.execute(sql, args).fetchall()]


def effective(row):
    relation = str(row.get("relation_status") or "").lower()
    if any(word in relation for word in ["remove", "ignore", "exclude", "rejected", "剔除", "错类", "忽略"]):
        return False
    revenue = n(row.get("market_monthly_revenue")) or n(row.get("monthly_revenue")) or n(row.get("latest_monthly_revenue"))
    return bool(str(row.get("asin") or "").strip()) and revenue > 0


def main():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    categories = rows(
        conn,
        """
        select id, category_code, category_name, category_name_en,
               monthly_sales, monthly_revenue, status, updated_at
        from category_market_library
        where coalesce(status,'') <> 'archived_duplicate'
        order by id
        """,
    )
    report = []
    for cat in categories:
        related = rows(conn, "select * from category_related_asin where category_id=?", (cat["id"],))
        eff = [row for row in related if effective(row)]
        market_sales = sum(n(row.get("market_monthly_sales")) for row in related)
        market_revenue = sum(n(row.get("market_monthly_revenue")) for row in related)
        old_sales = sum(n(row.get("monthly_sales")) for row in related)
        old_revenue = sum(n(row.get("monthly_revenue")) for row in related)
        latest_sales = sum(n(row.get("latest_monthly_sales")) for row in related)
        latest_revenue = sum(n(row.get("latest_monthly_revenue")) for row in related)
        effective_sales = sum(
            n(row.get("market_monthly_sales")) or n(row.get("monthly_sales")) or n(row.get("latest_monthly_sales"))
            for row in eff
        )
        effective_revenue = sum(
            n(row.get("market_monthly_revenue")) or n(row.get("monthly_revenue")) or n(row.get("latest_monthly_revenue"))
            for row in eff
        )
        has_main = bool(n(cat.get("monthly_sales")) or n(cat.get("monthly_revenue")))
        has_any_detail = bool(market_sales or market_revenue or old_sales or old_revenue or latest_sales or latest_revenue)
        if has_main and has_any_detail:
            diagnosis = "ok_main_and_detail"
        elif (not has_main) and has_any_detail:
            diagnosis = "link_gap_main_empty_detail_has_data"
        elif has_main and not has_any_detail:
            diagnosis = "summary_only_no_asin_detail"
        else:
            diagnosis = "true_missing_sales_data"
        report.append({
            "id": cat["id"],
            "code": cat.get("category_code"),
            "name": cat.get("category_name"),
            "name_en": cat.get("category_name_en"),
            "status": cat.get("status"),
            "main_sales": n(cat.get("monthly_sales")),
            "main_revenue": n(cat.get("monthly_revenue")),
            "related_count": len(related),
            "effective_count": len(eff),
            "market_sales": round(market_sales, 2),
            "market_revenue": round(market_revenue, 2),
            "old_sales": round(old_sales, 2),
            "old_revenue": round(old_revenue, 2),
            "latest_sales": round(latest_sales, 2),
            "latest_revenue": round(latest_revenue, 2),
            "effective_sales": round(effective_sales, 2),
            "effective_revenue": round(effective_revenue, 2),
            "diagnosis": diagnosis,
        })
    if "--summary" in sys.argv:
        groups = {}
        for item in report:
            groups.setdefault(item["diagnosis"], []).append(item)

        summary = {
            "total_categories": len(report),
            "groups": {key: len(value) for key, value in sorted(groups.items())},
            "needs_attention": [],
        }
        for diagnosis in ("link_gap_main_empty_detail_has_data", "summary_only_no_asin_detail", "true_missing_sales_data"):
            for item in groups.get(diagnosis, []):
                summary["needs_attention"].append({
                    "id": item["id"],
                    "code": item["code"],
                    "name": item["name"],
                    "name_en": item["name_en"],
                    "related_count": item["related_count"],
                    "effective_count": item["effective_count"],
                    "main_sales": item["main_sales"],
                    "main_revenue": item["main_revenue"],
                    "effective_sales": item["effective_sales"],
                    "effective_revenue": item["effective_revenue"],
                    "diagnosis": item["diagnosis"],
                })
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
