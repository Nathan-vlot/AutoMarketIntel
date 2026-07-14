# Hill Amazon Opportunity Score

This skill defines the Hill scoring system for category-level Amazon opportunity scoring.

## Policy

- Keep existing Amazon Opportunity Score V1.0 and V0.1 Legacy systems.
- Hill is an additional scoring system, not a replacement.
- Scores are recalculated on demand when the user switches the scoring version.
- Missing dimensions score `0` and are reported in `score_note`; do not infer missing data.

## Source

Imported from `C:/Users/admin/Documents/判定标准.xlsx`.

The file is an Excel-named tab-separated GBK table, not a standard `.xlsx` workbook.

## Standard JSON

```json
{
  "score_system": "Amazon Opportunity Score",
  "version": "Hill",
  "status": "active_alternative",
  "purpose": "Hill category-level score for quickly judging Amazon modification category opportunity with compact weighted bands.",
  "total_points": 100,
  "scoring_method": "Each dimension uses a 5/4/3/2/1 band. Weighted points = dimension weight * band / 5.",
  "missing_data_policy": "If a dimension cannot be calculated from current category/sample data, score 0 and add a pending note.",
  "dimensions": [
    {
      "key": "hill_market_capacity_score",
      "name": "美亚月市场容量万$",
      "points": 30,
      "weight_percent": 30,
      "source_field": "category monthly_revenue / 10000",
      "bands": [
        {"level": 5, "condition": "大于40"},
        {"level": 4, "condition": "30~40"},
        {"level": 3, "condition": "20~30"},
        {"level": 2, "condition": "10~20"},
        {"level": 1, "condition": "小于10"}
      ]
    },
    {
      "key": "hill_review_count_score",
      "name": "评论评论数",
      "points": 20,
      "weight_percent": 20,
      "source_field": "median review_count / reviews / ratings of valid category samples",
      "lower_is_better": true,
      "bands": [
        {"level": 5, "condition": "小于50"},
        {"level": 4, "condition": "50~200"},
        {"level": 3, "condition": "200~500"},
        {"level": 2, "condition": "500~800"},
        {"level": 1, "condition": "大于800"}
      ]
    },
    {
      "key": "hill_fba_share_score",
      "name": "FBA占比",
      "points": 15,
      "weight_percent": 15,
      "source_field": "FBA sample count / valid sample count * 100",
      "bands": [
        {"level": 5, "condition": "大于70"},
        {"level": 4, "condition": "50~70"},
        {"level": 3, "condition": "30~50"},
        {"level": 2, "condition": "20~30"},
        {"level": 1, "condition": "小于20"}
      ]
    },
    {
      "key": "hill_china_brand_share_score",
      "name": "中国品牌数占比",
      "points": 15,
      "weight_percent": 15,
      "source_field": "China brand/seller share if available",
      "missing_data_note": "Current database has no stable China brand origin field; score 0 until this data is imported.",
      "bands": [
        {"level": 5, "condition": "30~40"},
        {"level": 4, "condition": "40~60"},
        {"level": 3, "condition": "10~30"},
        {"level": 2, "condition": "60~90"},
        {"level": 1, "condition": "大于90或小于10"}
      ]
    },
    {
      "key": "hill_cr3_score",
      "name": "CR3占比",
      "points": 10,
      "weight_percent": 10,
      "source_field": "top3 valid sample monthly_revenue / total valid sample monthly_revenue * 100",
      "bands": [
        {"level": 5, "condition": "40~50"},
        {"level": 4, "condition": "30~40"},
        {"level": 3, "condition": "50~60"},
        {"level": 2, "condition": "60~80"},
        {"level": 1, "condition": "大于80或小于30"}
      ]
    },
    {
      "key": "hill_rating_range_score",
      "name": "星级范围",
      "points": 10,
      "weight_percent": 10,
      "source_field": "median rating / rating_avg of valid category samples",
      "bands": [
        {"level": 5, "condition": "4~4.3"},
        {"level": 4, "condition": "3.8~4"},
        {"level": 3, "condition": "3~3.8"},
        {"level": 2, "condition": "4.3~4.7"},
        {"level": 1, "condition": "4.7及以上或小于3"}
      ]
    }
  ],
  "grade_rules": [
    {"range": "80-100", "grade": "A"},
    {"range": "65-79", "grade": "B"},
    {"range": "50-64", "grade": "C"},
    {"range": "<50", "grade": "D"}
  ]
}
```
