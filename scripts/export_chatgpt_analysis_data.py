from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import urllib.request
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "production" / "prod.sqlite"
API_URL = "http://172.21.24.25:8000/api/categories"


def normalize_period(value: object) -> str:
    text = str(value or "").strip().replace(".0", "")
    digits = "".join(char for char in text if char.isdigit())
    if len(digits) >= 6:
        return f"{digits[:4]}-{digits[4:6]}"
    if len(digits) == 4:
        return digits
    return text


def load_current_scores() -> tuple[list[dict], list[dict], list[dict], dict]:
    os.environ.setdefault("ENV_FILE", ".env.production")
    sys.path.insert(0, str(ROOT))
    import app as automarket_app

    return (
        automarket_app.amazon_opportunity_ranking_v1(),
        automarket_app.hill_category_ranking(),
        automarket_app.calc_scores(),
        automarket_app.current_score_weights(),
    )


def fetch_categories() -> list[dict]:
    with urllib.request.urlopen(API_URL, timeout=30) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return payload.get("items", payload if isinstance(payload, list) else [])


def rows(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[dict]:
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    categories_raw = fetch_categories()
    active_ids = sorted({int(item["id"]) for item in categories_raw})
    placeholders = ",".join("?" for _ in active_ids)

    category_fields = [
        "id", "category_code", "category_name", "category_name_en", "marketplace", "analysis_period",
        "monthly_sales", "monthly_revenue", "avg_price", "effective_sample_count", "brand_count",
        "seller_count", "growth_rate", "opportunity_score", "status", "asin_cr3_revenue",
        "asin_cr4_revenue", "brand_cr3_sales", "seller_cr3_sales", "brand_listing_cr3",
        "seller_listing_cr3", "top5_asin_sales", "brand_identity_coverage", "seller_identity_coverage",
        "market_match_rate", "product_library_overlap_rate", "review_sample_count", "suspect_sample_count",
        "market_star_rating", "market_evaluation", "opportunity_notes", "source_file", "updated_at",
    ]
    categories = [{field: item.get(field) for field in category_fields} for item in categories_raw]

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        samples = rows(conn, f"""
            select c.id as category_id,c.category_code,c.category_name,
                   r.asin,r.parent_asin,r.ranking,r.market_rank,r.bsr_rank,r.brand,r.seller,
                   r.product_title,r.price,r.monthly_sales,r.monthly_revenue,r.rating,r.reviews,
                   r.launch_date,r.fulfillment,r.category_path,r.sub_category,r.category_bsr,
                   r.market_segment,r.market_segment_group,r.classification_confidence,
                   r.classification_reason,r.sample_source,r.sample_status,r.is_core_sample,
                   r.relation_status,r.source_url,r.product_overview
              from category_related_asin r
              join category_market_library c on c.id=r.category_id
             where r.category_id in ({placeholders})
               and not exists(select 1 from global_excluded_asin e where upper(e.asin)=upper(r.asin))
             order by c.category_code,coalesce(r.market_rank,r.ranking,999999),r.asin
        """, tuple(active_ids))

        segments = rows(conn, f"""
            select c.id as category_id,c.category_code,c.category_name,
                   coalesce(nullif(r.market_segment_group,''),'未分组') as segment_group,
                   coalesce(nullif(r.market_segment,''),'未分类') as market_segment,
                   count(*) as asin_count,
                   count(distinct nullif(trim(r.brand),'')) as brand_count,
                   sum(coalesce(r.monthly_sales,0)) as monthly_sales,
                   sum(coalesce(r.monthly_revenue,0)) as monthly_revenue,
                   avg(case when r.price>0 then r.price end) as avg_price,
                   sum(case when coalesce(r.classification_confidence,'') in ('High','Verified') then 1 else 0 end) as high_confidence_count,
                   sum(case when coalesce(r.classification_confidence,'') in ('Pending','Low','') then 1 else 0 end) as pending_count
              from category_related_asin r join category_market_library c on c.id=r.category_id
             where r.category_id in ({placeholders})
               and not exists(select 1 from global_excluded_asin e where upper(e.asin)=upper(r.asin))
             group by c.id,c.category_code,c.category_name,segment_group,market_segment
             order by c.category_code,monthly_revenue desc,asin_count desc
        """, tuple(active_ids))

        brands = rows(conn, f"""
            with base as (
                select r.category_id,c.category_code,c.category_name,
                       coalesce(nullif(trim(r.brand),''),'未知品牌') as identity,
                       coalesce(r.monthly_sales,0) as sales,coalesce(r.monthly_revenue,0) as revenue,
                       case when r.price>0 then r.price end as price
                  from category_related_asin r join category_market_library c on c.id=r.category_id
                 where r.category_id in ({placeholders})
                   and not exists(select 1 from global_excluded_asin e where upper(e.asin)=upper(r.asin))
            ), agg as (
                select category_id,category_code,category_name,identity,count(*) as products,
                       sum(sales) as monthly_sales,sum(revenue) as monthly_revenue,avg(price) as avg_price
                  from base group by category_id,category_code,category_name,identity
            ), totals as (
                select category_id,sum(products) as products,sum(monthly_sales) as sales,sum(monthly_revenue) as revenue
                  from agg group by category_id
            )
            select a.category_code,a.category_name,
                   row_number() over(partition by a.category_id order by a.monthly_sales desc,a.monthly_revenue desc) as ranking,
                   a.identity as brand,a.products,a.monthly_sales,
                   case when t.sales>0 then a.monthly_sales/t.sales end as sales_share,
                   a.monthly_revenue,case when t.revenue>0 then a.monthly_revenue/t.revenue end as revenue_share,
                   case when t.products>0 then 1.0*a.products/t.products end as listing_share,a.avg_price
              from agg a join totals t on t.category_id=a.category_id
             order by a.category_code,ranking
        """, tuple(active_ids))
        sellers = rows(conn, f"""
            with base as (
                select r.category_id,c.category_code,c.category_name,
                       coalesce(nullif(trim(r.seller),''),'未知卖家') as identity,
                       coalesce(r.monthly_sales,0) as sales,coalesce(r.monthly_revenue,0) as revenue
                  from category_related_asin r join category_market_library c on c.id=r.category_id
                 where r.category_id in ({placeholders})
                   and not exists(select 1 from global_excluded_asin e where upper(e.asin)=upper(r.asin))
            ), agg as (
                select category_id,category_code,category_name,identity,count(*) as products,
                       sum(sales) as monthly_sales,sum(revenue) as monthly_revenue
                  from base group by category_id,category_code,category_name,identity
            ), totals as (
                select category_id,sum(products) as products,sum(monthly_sales) as sales,sum(monthly_revenue) as revenue
                  from agg group by category_id
            )
            select a.category_code,a.category_name,
                   row_number() over(partition by a.category_id order by a.monthly_sales desc,a.monthly_revenue desc) as ranking,
                   a.identity as seller_name,a.products,a.monthly_sales,
                   case when t.sales>0 then a.monthly_sales/t.sales end as sales_share,
                   a.monthly_revenue,case when t.revenue>0 then a.monthly_revenue/t.revenue end as revenue_share,
                   case when t.products>0 then 1.0*a.products/t.products end as listing_share
              from agg a join totals t on t.category_id=a.category_id
             order by a.category_code,ranking
        """, tuple(active_ids))
        price_bands = rows(conn, f"""
            select c.category_code,c.category_name,p.price_band,p.products,p.sales,p.sales_proportion,
                   p.monthly_revenue,p.revenue_proportion
              from category_price_band p join category_market_library c on c.id=p.category_id
             where p.category_id in ({placeholders}) order by c.category_code,p.id
        """, tuple(active_ids))

        vehicles = rows(conn, """
            select v.id,v.brand,v.model,v.generation,v.chassis_code,v.year_start,v.year_end,
                   v.engine_code,v.vehicle_type,v.fitment_object_type,v.platform_name,v.manufacturer,
                   v.engine_family,v.engine_codes,v.ignition_system,v.representative_vehicles,
                   v.fitment_note,v.notes,v.source_url,
                   count(distinct f.asin) as linked_asin_count,
                   coalesce((select sum(coalesce(p.vio,0)) from vehicle_parc_reference p
                             where lower(coalesce(p.normalized_make,p.make,''))=lower(coalesce(v.brand,''))
                               and lower(coalesce(p.normalized_model,p.model,''))=lower(coalesce(v.model,''))
                               and p.year between coalesce(v.year_start,p.year) and coalesce(v.year_end,p.year)),0) as company_vio
              from vehicles v left join asin_fitments f on f.vehicle_id=v.id
             group by v.id order by linked_asin_count desc,v.brand,v.model,v.year_start
        """)
        platforms = rows(conn, """
            select p.id,p.platform_type,p.platform_name,p.manufacturer,p.platform_family,p.platform_codes,
                   p.system_type,p.year_start,p.year_end,p.representative_vehicles,p.platform_description,
                   p.notes,count(distinct f.asin) as linked_asin_count,
                   count(distinct l.vehicle_id) as linked_vehicle_count
              from platforms p
              left join asin_platform_fitments f on f.platform_id=p.id
              left join platform_vehicle_links l on l.platform_id=p.id
             group by p.id order by linked_asin_count desc,p.platform_name
        """)
        vehicle_fitments = rows(conn, f"""
            select f.asin,c.category_code,c.category_name,f.vehicle_id,f.brand,f.model,f.generation,
                   f.chassis_code,f.year_start,f.year_end,f.engine_code,f.trim,f.fitment_confidence,
                   f.verified_status,f.fitment_source,f.fitment_note
              from asin_fitments f
              left join category_related_asin r on upper(r.asin)=upper(f.asin) and r.category_id in ({placeholders})
              left join category_market_library c on c.id=r.category_id
             where r.id is not null
             group by f.id,c.id order by c.category_code,f.asin,f.brand,f.model,f.year_start
        """, tuple(active_ids))
        platform_fitments = rows(conn, f"""
            select f.asin,c.category_code,c.category_name,f.platform_id,
                   coalesce(p.platform_name,f.platform_name) as platform_name,
                   coalesce(p.platform_type,f.platform_type) as platform_type,
                   f.fitment_confidence,f.verified_status,f.fitment_source,f.fitment_note
              from asin_platform_fitments f
              left join platforms p on p.id=f.platform_id
              left join category_related_asin r on upper(r.asin)=upper(f.asin) and r.category_id in ({placeholders})
              left join category_market_library c on c.id=r.category_id
             where r.id is not null
             group by f.id,c.id order by c.category_code,f.asin,platform_name
        """, tuple(active_ids))

        seller_origins = rows(conn, f"""
            select o.asin,c.category_code,c.category_name,o.seller_name,o.merchant_id,o.business_name,
                   o.business_address,o.country_code,o.country_name,o.source,o.status,o.attempts,
                   o.last_checked_at,o.last_error,o.product_url,o.seller_url
              from asin_seller_origin o
              join category_related_asin r on upper(r.asin)=upper(o.asin)
              join category_market_library c on c.id=r.category_id
             where r.category_id in ({placeholders})
             group by o.asin,c.id order by c.category_code,o.asin
        """, tuple(active_ids))
        exclusions = rows(conn, f"""
            select c.category_code,c.category_name,e.asin,e.reason,e.created_at
              from category_excluded_asin e join category_market_library c on c.id=e.category_id
             where e.category_id in ({placeholders}) order by c.category_code,e.created_at desc
        """, tuple(active_ids))

        category_trends = rows(conn, f"""
            select c.id as category_id,c.category_code,c.category_name,t.period,t.monthly_sales,
                   t.monthly_revenue,t.avg_bsr,t.avg_price,t.source_sheet,t.imported_at
              from category_trend t join category_market_library c on c.id=t.category_id
             where t.category_id in ({placeholders})
             order by c.category_code,t.period
        """, tuple(active_ids))
        for row in category_trends:
            row["period_normalized"] = normalize_period(row.get("period"))

        asin_sales_trends = rows(conn, f"""
            select h.id,h.asin,group_concat(distinct c.category_code) as category_codes,
                   group_concat(distinct c.category_name) as category_names,
                   h.period,h.units,h.revenue,h.granularity,h.source_file,h.source_sheet,h.imported_at
              from sales_history h
              left join category_related_asin r on upper(r.asin)=upper(h.asin) and r.category_id in ({placeholders})
              left join category_market_library c on c.id=r.category_id
             group by h.id
             order by h.asin,h.period
        """, tuple(active_ids))
        for row in asin_sales_trends:
            row["period_normalized"] = normalize_period(row.get("period"))

        bsr_monthly_trends = rows(conn, f"""
            select c.id as category_id,c.category_code,c.category_name,
                   substr(h.observed_at,1,7) as period,
                   count(*) as observation_count,count(distinct h.asin) as asin_count,
                   avg(case when h.bsr_subcategory>0 then h.bsr_subcategory end) as avg_subcategory_bsr,
                   avg(case when h.bsr_automotive>0 then h.bsr_automotive end) as avg_automotive_bsr,
                   min(case when h.bsr_subcategory>0 then h.bsr_subcategory end) as best_subcategory_bsr,
                   max(case when h.bsr_subcategory>0 then h.bsr_subcategory end) as worst_subcategory_bsr
              from bsr_history h
              join category_related_asin r on upper(r.asin)=upper(h.asin)
              join category_market_library c on c.id=r.category_id
             where r.category_id in ({placeholders})
               and not exists(select 1 from global_excluded_asin e where upper(e.asin)=upper(h.asin))
             group by c.id,substr(h.observed_at,1,7)
             order by c.category_code,period
        """, tuple(active_ids))

        decision_rows = rows(conn, f"""
            select c.id as category_id,c.category_code,c.category_name,d.decision_json,d.updated_at
              from category_decision_cache d join category_market_library c on c.id=d.category_id
             where d.category_id in ({placeholders}) order by c.category_code
        """, tuple(active_ids))
        decisions = []
        for row in decision_rows:
            try:
                item = json.loads(row.get("decision_json") or "{}")
            except json.JSONDecodeError:
                item = {}
            conclusion = item.get("market_conclusion") or {}
            inputs = item.get("decision_inputs") or {}
            difficulty = item.get("entry_difficulty") or {}
            decisions.append({
                "category_id": row["category_id"], "category_code": row["category_code"],
                "category_name": row["category_name"], "dynamic": item.get("dynamic"),
                "next_action": item.get("next_action"),
                "dynamic_opportunity_score": item.get("dynamic_opportunity_score"),
                "market_size": conclusion.get("market_size"), "growth_trend": conclusion.get("growth_trend"),
                "competition_degree": conclusion.get("competition_degree"), "main_price_band": conclusion.get("main_price_band"),
                "monthly_sales": inputs.get("monthly_sales"), "monthly_revenue": inputs.get("monthly_revenue"),
                "growth_rate": inputs.get("growth_rate"), "growth_source": inputs.get("growth_source"),
                "competition_composite": inputs.get("competition_composite"),
                "effective_sample_count": inputs.get("effective_sample_count"),
                "product_library_overlap_count": inputs.get("product_library_overlap_count"),
                "entry_difficulty": difficulty.get("overall"), "difficulty_level": difficulty.get("level"),
                "supply_chain_barrier": difficulty.get("supply_chain_barrier"),
                "brand_barrier": difficulty.get("brand_barrier"),
                "content_operation_barrier": difficulty.get("content_operation_barrier"),
                "traffic_barrier": difficulty.get("traffic_barrier"),
                "summary": conclusion.get("summary"), "why_we_can_win": "；".join(item.get("why_we_can_win") or []),
                "key_risks": "；".join(item.get("key_risks") or []), "decision_note": item.get("decision_note"),
                "updated_at": row.get("updated_at"),
            })

        standard_rows = rows(conn, """
            select score_system,version,title,status,total_points,standard_json,notes,created_at,updated_at
              from score_standard_versions order by id
        """)
        score_standard_details = []
        for row in standard_rows:
            try:
                standard = json.loads(row.get("standard_json") or "{}")
            except json.JSONDecodeError:
                standard = {}
            for dimension in standard.get("dimensions") or []:
                score_standard_details.append({
                    "version": row.get("version"), "level": "dimension", "parent_key": "",
                    "key": dimension.get("key"), "name": dimension.get("name"),
                    "points": dimension.get("points") or dimension.get("legacy_weight"),
                    "source_field": dimension.get("source_field") or dimension.get("basis"),
                    "rules_or_bands": json.dumps(dimension.get("rules") or dimension.get("bands") or [], ensure_ascii=False),
                    "note": dimension.get("note") or dimension.get("missing_data_note") or "",
                })
                for sub in dimension.get("subdimensions") or []:
                    score_standard_details.append({
                        "version": row.get("version"), "level": "subdimension", "parent_key": dimension.get("key"),
                        "key": sub.get("key"), "name": sub.get("name"), "points": sub.get("points"),
                        "source_field": sub.get("source_field") or sub.get("basis") or sub.get("formula"),
                        "rules_or_bands": json.dumps(sub.get("rules") or sub.get("bands") or [], ensure_ascii=False),
                        "note": sub.get("note") or sub.get("warning") or "",
                    })

        update_snapshots = rows(conn, f"""
            select c.category_code,c.category_name,s.import_type,s.source_file,s.source_range,s.sample_time,
                   s.row_count,s.matched_existing_count,s.updated_included_count,s.updated_excluded_count,
                   s.unmatched_count,s.duplicate_count,s.error_count,s.created_at
              from category_update_snapshot s join category_market_library c on c.id=s.category_id
             where s.category_id in ({placeholders}) order by s.created_at desc
        """, tuple(active_ids))

        v1_scores, hill_scores, legacy_scores, score_weights = load_current_scores()
        v1_by_id = {row.get("category_id"): row for row in v1_scores}
        hill_by_id = {row.get("category_id"): row for row in hill_scores}
        decision_by_id = {row.get("category_id"): row for row in decisions}
        score_comparison = []
        for category in categories:
            category_id = category.get("id")
            v1 = v1_by_id.get(category_id, {})
            hill = hill_by_id.get(category_id, {})
            decision = decision_by_id.get(category_id, {})
            score_comparison.append({
                "category_id": category_id, "category_code": category.get("category_code"),
                "category_name": category.get("category_name"),
                "stored_market_score": category.get("opportunity_score"),
                "dynamic_decision_score": decision.get("dynamic_opportunity_score"),
                "v1_score": v1.get("opportunity_score"), "v1_grade": v1.get("amazon_opportunity_grade"),
                "hill_score": hill.get("opportunity_score"), "hill_grade": hill.get("amazon_opportunity_grade"),
                "monthly_sales": category.get("monthly_sales"), "monthly_revenue": category.get("monthly_revenue"),
                "growth_rate": decision.get("growth_rate") if decision.get("growth_rate") is not None else category.get("growth_rate"),
                "growth_source": decision.get("growth_source"), "effective_sample_count": category.get("effective_sample_count"),
                "score_warning": "不同评分体系口径不同，不应直接平均；score_history为空，以上均为当前快照。",
            })

        payload = {
            "metadata": {
                "exported_at": datetime.now().replace(microsecond=0).isoformat(),
                "database": str(DB_PATH),
                "api": API_URL,
                "active_category_count": len(active_ids),
                "retained_sample_rows": len(samples),
                "unique_asins": len({row["asin"] for row in samples}),
                "vehicle_count": len(vehicles),
                "platform_count": len(platforms),
                "vehicle_fitment_rows": len(vehicle_fitments),
                "platform_fitment_rows": len(platform_fitments),
                "seller_origin_rows": len(seller_origins),
                "category_trend_rows": len(category_trends),
                "category_trend_coverage": len({row["category_id"] for row in category_trends}),
                "asin_sales_trend_rows": len(asin_sales_trends),
                "asin_sales_trend_asins": len({row["asin"] for row in asin_sales_trends}),
                "bsr_monthly_trend_rows": len(bsr_monthly_trends),
                "score_history_rows": conn.execute("select count(*) from score_history").fetchone()[0],
                "v1_category_score_rows": len(v1_scores),
                "hill_category_score_rows": len(hill_scores),
                "legacy_asin_score_rows": len(legacy_scores),
            },
            "categories": categories,
            "segments": segments,
            "samples": samples,
            "brands": brands,
            "sellers": sellers,
            "price_bands": price_bands,
            "vehicles": vehicles,
            "platforms": platforms,
            "vehicle_fitments": vehicle_fitments,
            "platform_fitments": platform_fitments,
            "seller_origins": seller_origins,
            "exclusions": exclusions,
            "category_trends": category_trends,
            "asin_sales_trends": asin_sales_trends,
            "bsr_monthly_trends": bsr_monthly_trends,
            "decisions": decisions,
            "score_comparison": score_comparison,
            "v1_scores": v1_scores,
            "hill_scores": hill_scores,
            "legacy_scores": legacy_scores,
            "score_weights": score_weights,
            "score_standards": standard_rows,
            "score_standard_details": score_standard_details,
            "update_snapshots": update_snapshots,
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(payload["metadata"], ensure_ascii=False, indent=2))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
