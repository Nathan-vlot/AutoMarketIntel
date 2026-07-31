from __future__ import annotations

import json
import os
import sqlite3
import statistics
import sys
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "production" / "prod.sqlite"

CATEGORY_CONFIG = [
    {"id": 4, "direction": "AFM/DFM禁用器", "role": "走量品", "target_basis": "品类销售额份额", "target_ratio": 0.05},
    {"id": 5, "direction": "高压点火线", "role": "走量品/配套品", "target_basis": "品类销售额份额", "target_ratio": 0.05},
    {"id": 27, "direction": "油冷", "role": "利润品/配套品", "target_basis": "EVIL ENERGY销售额比例", "target_ratio": 0.20},
    {"id": 31, "direction": "AN管接头", "role": "长尾配套", "target_basis": "EVIL ENERGY销售额比例", "target_ratio": 0.20},
    {"id": 30, "direction": "燃油管", "role": "长尾配套", "target_basis": "EVIL ENERGY销售额比例", "target_ratio": 0.20},
    {"id": 19, "direction": "排气头段", "role": "利润品/品牌品", "target_basis": "品类销售额份额", "target_ratio": 0.10},
]


def normalize_period(value: object) -> str:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    if len(digits) >= 6:
        return f"{digits[:4]}-{digits[4:6]}"
    return str(value or "").strip()


def number(value: object) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def is_project_scope(category_id: int, segment: str) -> bool:
    if category_id == 5:
        return any(
            token in segment
            for token in ["GM LS", "GM SBC", "其他GM", "GM Gen II"]
        )
    if category_id == 19:
        return any(
            token in segment
            for token in ["LS Swap", "GM SBC", "原厂LS", "GM LT"]
        )
    return True


def main(output_path: str) -> None:
    os.environ.setdefault("ENV_FILE", ".env.production")
    sys.path.insert(0, str(ROOT))
    import app as automarket_app

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    excluded = {
        str(row["asin"] or "").upper()
        for row in conn.execute("select asin from global_excluded_asin")
    }

    vehicle_map: dict[str, list[str]] = defaultdict(list)
    for row in conn.execute(
        """
        select asin,brand,model,year_start,year_end,engine_code
        from asin_fitments
        order by asin,brand,model,year_start
        """
    ):
        years = ""
        if row["year_start"] or row["year_end"]:
            years = f" {row['year_start'] or ''}-{row['year_end'] or ''}".strip()
        text = " ".join(
            item for item in [row["brand"], row["model"], years, row["engine_code"]] if item
        ).strip()
        if text and text not in vehicle_map[str(row["asin"] or "").upper()]:
            vehicle_map[str(row["asin"] or "").upper()].append(text)

    platform_map: dict[str, list[str]] = defaultdict(list)
    for row in conn.execute(
        """
        select f.asin,coalesce(p.platform_name,f.platform_name) as platform_name
        from asin_platform_fitments f
        left join platforms p on p.id=f.platform_id
        order by f.asin,platform_name
        """
    ):
        text = str(row["platform_name"] or "").strip()
        if text and text not in platform_map[str(row["asin"] or "").upper()]:
            platform_map[str(row["asin"] or "").upper()].append(text)

    categories = []
    samples = []
    brands = []
    price_bands = []
    trends = []

    for config in CATEGORY_CONFIG:
        category = dict(
            conn.execute(
                "select * from category_market_library where id=?", (config["id"],)
            ).fetchone()
        )
        raw_rows = [
            dict(row)
            for row in conn.execute(
                "select * from category_related_asin where category_id=?",
                (config["id"],),
            )
            if str(row["asin"] or "").upper() not in excluded
        ]
        annotated = automarket_app.annotate_related_asin_quality(category, raw_rows)
        effective = automarket_app.effective_category_rows(annotated)
        effective.sort(
            key=lambda row: (
                automarket_app.category_sample_revenue(row),
                automarket_app.category_sample_sales(row),
            ),
            reverse=True,
        )

        total_revenue = sum(
            automarket_app.category_sample_revenue(row) for row in effective
        )
        total_sales = sum(
            automarket_app.category_sample_sales(row) for row in effective
        )
        prices = [
            number(row.get("market_price"))
            or number(row.get("price"))
            or number(row.get("latest_price"))
            for row in effective
        ]
        prices = [price for price in prices if price is not None and price > 0]
        median_price = statistics.median(prices) if prices else None

        cumulative = 0.0
        crossed_70 = False
        project_scope_sales = 0.0
        project_scope_revenue = 0.0
        for rank, row in enumerate(effective, start=1):
            revenue = automarket_app.category_sample_revenue(row)
            sales = automarket_app.category_sample_sales(row)
            price = (
                number(row.get("market_price"))
                or number(row.get("price"))
                or number(row.get("latest_price"))
            )
            before = cumulative
            share = revenue / total_revenue if total_revenue else 0
            cumulative += share
            coverage_70 = not crossed_70
            if cumulative >= 0.70:
                crossed_70 = True
            asin = str(row.get("asin") or "").upper()
            segment = str(row.get("market_segment") or "").strip()
            in_scope = is_project_scope(config["id"], segment)
            if in_scope:
                project_scope_sales += sales
                project_scope_revenue += revenue
            samples.append(
                {
                    "category_id": config["id"],
                    "category_code": category.get("category_code"),
                    "category_name": category.get("category_name"),
                    "direction": config["direction"],
                    "rank_by_revenue": rank,
                    "asin": asin,
                    "parent_asin": row.get("parent_asin"),
                    "brand": row.get("market_brand") or row.get("brand"),
                    "seller": row.get("market_seller") or row.get("seller"),
                    "title": row.get("product_title"),
                    "monthly_sales": sales,
                    "monthly_revenue": revenue,
                    "revenue_share": share,
                    "cumulative_revenue_share": cumulative,
                    "coverage_70": coverage_70,
                    "price": price,
                    "weighted_avg_price": revenue / sales if sales else None,
                    "rating": number(row.get("market_rating")) or number(row.get("rating")),
                    "reviews": number(row.get("market_reviews")) or number(row.get("reviews")),
                    "image_url": row.get("image_url"),
                    "amazon_url": f"https://www.amazon.com/dp/{asin}",
                    "sample_source": row.get("sample_source"),
                    "sample_status": row.get("sample_status"),
                    "market_segment_group": row.get("market_segment_group"),
                    "market_segment": segment,
                    "in_project_scope": in_scope,
                    "quality_score": row.get("sample_quality_score"),
                    "quality_status": row.get("sample_quality_status"),
                    "vehicle_fitments": "；".join(vehicle_map.get(asin, [])[:8]),
                    "platform_fitments": "；".join(platform_map.get(asin, [])[:6]),
                    "fitment_count": len(vehicle_map.get(asin, []))
                    + len(platform_map.get(asin, [])),
                    "source_file": row.get("market_source_file")
                    or row.get("latest_sales_source_file")
                    or category.get("source_file"),
                }
            )

        brand_rows = automarket_app.sample_group_concentration_rows(annotated, "brand")
        benchmark_revenue = None
        for brand_row in brand_rows:
            brand_name = str(brand_row.get("brand") or "")
            if brand_name.casefold() == "evil energy".casefold():
                benchmark_revenue = number(brand_row.get("monthly_revenue"))
            brands.append(
                {
                    "category_id": config["id"],
                    "category_code": category.get("category_code"),
                    "category_name": category.get("category_name"),
                    "direction": config["direction"],
                    "rank": brand_row.get("ranking"),
                    "brand": brand_name,
                    "products": brand_row.get("products"),
                    "monthly_sales": brand_row.get("monthly_sales"),
                    "monthly_revenue": brand_row.get("monthly_revenue"),
                    "sales_share": brand_row.get("sales_proportion"),
                    "revenue_share": brand_row.get("revenue_proportion"),
                    "avg_price": brand_row.get("avg_price"),
                }
            )

        band_rows = automarket_app.category_price_bands_from_related(annotated)
        main_band = ""
        if band_rows:
            main_band = max(
                band_rows,
                key=lambda item: number(item.get("monthly_revenue")) or 0,
            ).get("price_band", "")
        for band in band_rows:
            price_bands.append(
                {
                    "category_id": config["id"],
                    "category_code": category.get("category_code"),
                    "category_name": category.get("category_name"),
                    "direction": config["direction"],
                    **band,
                }
            )

        competition = automarket_app.category_competition_metrics(annotated)
        original_base_revenue = (
            benchmark_revenue
            if config["target_basis"].startswith("EVIL")
            else total_revenue
        )
        base_revenue = (
            benchmark_revenue
            if config["target_basis"].startswith("EVIL")
            else project_scope_revenue
        )
        categories.append(
            {
                "category_id": config["id"],
                "category_code": category.get("category_code"),
                "category_name": category.get("category_name"),
                "category_name_en": category.get("category_name_en"),
                "direction": config["direction"],
                "role": config["role"],
                "analysis_period": category.get("analysis_period"),
                "effective_sample_count": len(effective),
                "monthly_sales": total_sales,
                "monthly_revenue": total_revenue,
                "project_scope_monthly_sales": project_scope_sales,
                "project_scope_monthly_revenue": project_scope_revenue,
                "project_scope_revenue_share": project_scope_revenue / total_revenue
                if total_revenue
                else None,
                "weighted_avg_price": total_revenue / total_sales if total_sales else None,
                "median_listing_price": median_price,
                "main_price_band": main_band,
                "asin_cr4_revenue": competition.get("asin_cr4_revenue_ratio"),
                "brand_cr3_sales": competition.get("brand_cr3_sales_ratio"),
                "brand_cr3_revenue": sum(
                    (number(row.get("revenue_proportion")) or 0)
                    for row in brand_rows[:3]
                ),
                "top_brand": brand_rows[0].get("brand") if brand_rows else "",
                "top_brand_revenue_share": brand_rows[0].get("revenue_proportion")
                if brand_rows
                else None,
                "target_basis": config["target_basis"],
                "target_ratio": config["target_ratio"],
                "target_base_monthly_revenue": base_revenue,
                "v24_target_base_monthly_revenue": original_base_revenue,
                "benchmark_brand_monthly_revenue": benchmark_revenue,
                "data_source": category.get("source_file"),
                "updated_at": category.get("updated_at"),
            }
        )

        for trend in conn.execute(
            """
            select period,monthly_sales,monthly_revenue,avg_price,source_sheet,imported_at
            from category_trend where category_id=? order by period
            """,
            (config["id"],),
        ):
            trends.append(
                {
                    "category_id": config["id"],
                    "category_code": category.get("category_code"),
                    "category_name": category.get("category_name"),
                    "direction": config["direction"],
                    "period": normalize_period(trend["period"]),
                    "monthly_sales": trend["monthly_sales"],
                    "monthly_revenue": trend["monthly_revenue"],
                    "avg_price": trend["avg_price"],
                    "source_sheet": trend["source_sheet"],
                    "imported_at": trend["imported_at"],
                }
            )

    payload = {
        "generated_at": "2026-07-31",
        "database": str(DB_PATH),
        "categories": categories,
        "samples": samples,
        "brands": brands,
        "price_bands": price_bands,
        "trends": trends,
    }
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: build_project_approval_pack_data.py OUTPUT_JSON")
    main(sys.argv[1])
