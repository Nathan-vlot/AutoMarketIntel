from __future__ import annotations

import argparse
import json
import sqlite3
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "production" / "prod.sqlite"
API = "http://172.21.24.25:8000/api/categories"


def period(value: object) -> str:
    text = str(value or "").strip().replace(".0", "")
    digits = "".join(ch for ch in text if ch.isdigit())
    return f"{digits[:4]}-{digits[4:6]}" if len(digits) >= 6 else text


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with urllib.request.urlopen(API, timeout=30) as response:
        categories = json.loads(response.read().decode("utf-8"))["items"]
    ids = [int(row["id"]) for row in categories]
    marks = ",".join("?" for _ in ids)
    fields = [
        "id", "category_code", "category_name", "category_name_en", "monthly_sales",
        "monthly_revenue", "avg_price", "effective_sample_count", "growth_rate",
        "asin_cr3_revenue", "asin_cr4_revenue", "brand_cr3_sales", "seller_cr3_sales",
        "opportunity_score", "status", "source_file", "updated_at",
    ]
    summary = [{key: row.get(key) for key in fields} for row in categories]
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    trends = [dict(row) for row in conn.execute(f"""
        select c.id as category_id,c.category_code,c.category_name,t.period,t.monthly_sales,
               t.monthly_revenue,t.avg_bsr,t.avg_price,t.source_sheet,t.imported_at
          from category_trend t join category_market_library c on c.id=t.category_id
         where t.category_id in ({marks}) order by c.category_code,t.period
    """, ids)]
    for row in trends:
        row["period_normalized"] = period(row.get("period"))
    by_id = {row["id"]: {"trend_points": 0, "first_period": "", "last_period": ""} for row in summary}
    for row in trends:
        item = by_id[row["category_id"]]
        item["trend_points"] += 1
        p = row["period_normalized"]
        item["first_period"] = min(filter(None, [item["first_period"], p])) if item["first_period"] else p
        item["last_period"] = max(filter(None, [item["last_period"], p])) if item["last_period"] else p
    coverage = []
    for row in summary:
        c = by_id[row["id"]]
        coverage.append({
            "category_code": row["category_code"], "category_name": row["category_name"],
            **c, "has_trend": "有" if c["trend_points"] else "无",
            "note": "无趋势源数据，不能根据当前快照反推历史" if not c["trend_points"] else "",
        })
    payload = {
        "metadata": {"exported_at": datetime.now().replace(microsecond=0).isoformat(), "categories": len(summary), "trend_rows": len(trends), "trend_categories": sum(1 for x in coverage if x["trend_points"])},
        "summary": summary, "trends": trends, "coverage": coverage,
    }
    args.output.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(payload["metadata"], ensure_ascii=False))


if __name__ == "__main__":
    main()
