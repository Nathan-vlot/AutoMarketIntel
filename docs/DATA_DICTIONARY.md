# AutoMarketIntel Data Dictionary

This document defines the v0.2 target SQLite schema. The database layer uses English table and column names. Chinese display names can be used in the web UI and Excel exports.

## products

Product master table. One ASIN should have one main record.

| Field | Chinese Display | Notes |
| --- | --- | --- |
| asin | ASIN | Primary product identifier |
| marketplace | 站点 | Example: amazon_us |
| product_title | 产品标题 | Amazon or manually corrected title |
| brand | 品牌 | Brand name |
| product_type | 产品类型 | Internal product type |
| category_path | 类目路径 | Amazon category path |
| modification_lane | 改装赛道 | Example: lighting, cooling, suspension |
| vehicle_fitment | 适配车型 | Human-readable fitment summary |
| fitment_years | 适配年份 | Year range |
| fitment_models | 适配车型明细 | Model, engine, chassis notes |
| oe_part_numbers | OE 替换编号 | OE or replacement part numbers |
| amazon_url | Amazon 链接 | Product URL |
| image_url | 首图链接 | Main image URL |
| status | 状态 | active, watch, archived |
| notes | 备注 | Manual notes |
| created_at | 创建时间 | ISO datetime |
| updated_at | 更新时间 | ISO datetime |

## product_metrics

Product snapshot table. New snapshots should be appended, not used to overwrite history.

| Field | Chinese Display | Notes |
| --- | --- | --- |
| id | ID | Auto increment |
| asin | ASIN | Product identifier |
| snapshot_date | 快照日期 | Data observation date |
| price | 售价 | Selling price |
| monthly_sales | 月销量 | Estimated monthly units |
| monthly_revenue | 月销售额 | Estimated monthly revenue |
| bsr_main | 大类 BSR | Main category BSR |
| bsr_sub | 小类 BSR | Subcategory BSR |
| rating_avg | 评分 | Average rating |
| review_count | 评论数 | Review count |
| seller_count | 卖家数 | Competing sellers |
| launch_date | 上架日期 | First available date |
| days_live | 上架天数 | Days live |
| source_file | 来源文件 | Original import source |
| created_at | 创建时间 | Import timestamp |

## Other Core Tables

- `sales_history`: period-based sales and revenue history.
- `bsr_history`: BSR observations over time.
- `keyword_history`: keyword volume, rank, and traffic data.
- `review_issues`: negative review and product issue opportunities.
- `suppliers`: supplier and supply-chain judgement notes.
- `score_history`: versioned scoring results.
- `source_files`: uploaded source file registry.

Detailed field mapping will be expanded during Phase 2 and Phase 3 when the new schema and migration script are created.
